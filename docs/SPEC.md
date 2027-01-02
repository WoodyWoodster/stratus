# Stratus v0 build spec

Repo: \`eredhq/stratus\` (new GitHub org \`eredhq\`; the org did not exist when this spec was written). Fresh rewrite in **Blood**. The existing \`github.com/WoodyWoodster/stratus\` is a Go stub (README, \`cmd/main.go\` with a Bubble Tea TUI, \`go.mod\`) and is not carried over except for the name and the goal: "simplifies serverless app development on AWS", now widened to multi-cloud.
License: MIT.
Audience: a coding-agent session (OpenCode / Grok Build). Paste this whole file as the task.

---

## 1. What Stratus is

Stratus is an open-source, cloud-agnostic, multi-cloud **provisioning and deploy engine**. It deploys apps, especially ones coding agents build (static sites, Node/Vite/Next.js output, Workers, Lambda functions), into the **customer's own cloud accounts**. Ered sells software, not hosting.

Stratus **is** the engine. It does not wrap OpenTofu, Terraform, Pulumi, CloudFormation, the \`aws\` CLI, \`wrangler\` or \`gcloud\`. It owns:

- a cloud-neutral app model and a resource graph,
- plan and diff,
- state (local SQLite, plus a remote backend in the customer's own bucket, with locking),
- apply with retries and rollback,
- drift detection,
- destroy,
- per-cloud provider modules that call each cloud's HTTP APIs directly.

Business model is open core: the CLI and engine are free and MIT. A paid hosted control plane (dashboard, team SSO, audit logs, deploy approvals, policy) may come later. v0 does not build it, but the state and event model must be readable by it (section 8).

Agent-friendly by design: every command supports \`--json\`, plan output is a machine-readable diff, exit codes are stable, and an MCP server mode is a stretch goal.

## 2. Why our own engine (decision record)

| Option | Why not |
|---|---|
| Wrap OpenTofu / Terraform | The product would be a thin layer over someone else's engine, plan format and state format. Terraform is BUSL-licensed since 1.6; OpenTofu is MPL-2.0 and fine to depend on, but either way Stratus would inherit their CLI, their HCL/JSON config, their state schema and an extra binary the user must install. Agent-native output would be a translation of their plan. |
| Wrap Pulumi | Same dependency problem, plus it runs a language runtime per program. |
| Wrap CloudFormation or the \`aws\` CLI | AWS-only, and still someone else's engine and state. |
| **Our own engine (chosen)** | The engine *is* the product: one static binary, our own resource graph, a plan/diff format designed for agents and a future control plane, our own state schema, and provider plug-ins we control. Cost: a much bigger build, and we own request signing, retries, rollback and drift ourselves. |

Consequence accepted: v0 is weeks of agent sessions, not a weekend. Milestones in section 15 are sized for that.

## 3. Goals and non-goals

Goals for v0:
1. \`stratus init | detect | plan | deploy | status | drift | logs | destroy | state\` working end to end.
2. Two clouds: **AWS** and **Cloudflare**, chosen per deploy with \`--cloud aws|cloudflare\` from one \`stratus.toml\`.
3. Cloud-neutral app kinds: \`static_site\` and \`function\`. \`container_service\` is modeled in the schema but not implemented in v0. \`database\` and \`queue\` are reserved names for later.
4. Own engine: graph, plan, state, locking, apply, rollback, drift, destroy.
5. Direct HTTP calls to cloud APIs, signed in-process.
6. Agent-friendly output and exit codes.
7. Tests that run offline, plus golden files.

Non-goals for v0:
- Hosted control plane, accounts, billing.
- GCP (milestone 2: Cloud Run, GCS) and Azure (after GCP).
- Containers on any cloud (ECS Fargate, Cloudflare Containers, Cloud Run containers) — after v0.
- Custom domains and certificates on AWS (ACM, Route 53). Cloudflare DNS records are in scope.
- Preview environments, rollbacks to arbitrary past releases, secrets managers.
- Windows support (Blood's Windows support is experimental).
- Importing existing infrastructure.

## 4. Language and toolchain: Blood

Facts checked in the Blood repo (\`github.com/anomalyco/blood\`, clone at commit \`a9c762b\`, Jan 1 2027) and its docs:

- **Pin \`0.0.30\`.** It is the latest GitHub release (\`v0.0.30\`). \`releases/pending/v2027.1.1.md\` describes the next release (first CalVer release) but it is not published yet. Re-pin only on purpose (section 16).
- Blood is "early pre-alpha and will change a lot, with no backward compatibility before 1.0" ([README](https://github.com/anomalyco/blood/blob/main/README.md)).
- Pin the compiler with \`toolchain: "0.0.30"\` in \`workspace.blood\` (no \`v\`). \`blood\` finds the pin by searching upward and can download the pinned version; \`BLOOD_TOOLCHAIN_AUTO=1\` skips the prompt, which matters in CI and under agents ([packages guide](https://github.com/anomalyco/blood/blob/main/docs/guide/packages.md#compiler-version)). \`blood rewrite --to X.Y.Z\` (preview) migrates code across releases.
- First-party packages are declared as \`Dep { name: "...", source: .Blood }\` and resolve at the compiler's release tag, so they move with the pin.
- Packages are capability-limited (\`caps\`: \`.Fs .Net .Process .Env .Stdio .Tty .Clock .Random .Db .Scheduler\`). Use this: provider packages get network; the planner and graph get none.

### Why Blood
- Native single binary, no runtime, fast start. Good for a CLI that agents call often.
- Effects are typed (\`needs\`, \`fails\`) and services are replaced in tests with \`provide\`. A provider's HTTP client, the clock and the filesystem can be swapped for fakes, which is exactly what an engine test suite needs ([README examples](https://github.com/anomalyco/blood/blob/main/README.md#examples)).
- Memory safety without a GC.
- Batteries included in the same repo: HTTP client, JSON, TOML, SQLite, zip, XML, CLI parsing, MCP ([README, batteries](https://github.com/anomalyco/blood/blob/main/README.md#batteries-included)).
- Andrew wants Stratus written in Blood.

### Blood packages Stratus uses (names verified in the repo; signatures marked "verify in docs" must be checked with \`blood pkg info\` / \`blood map --sig\` before use)

| Need | Package | Notes |
|---|---|---|
| HTTP client | \`http\` + \`http.client\` | \`http.Client\` service; \`http.client.Host\` in \`main\`; \`http.Client.Stub(.empty())\` with \`http.ClientStubCtrl\` in tests. TLS backend has no default: provide \`tls.awslc.Sys, tls.awslc.Live\`. ([http README](https://github.com/anomalyco/blood/blob/main/pkg/http/README.md)) |
| TLS | \`tls.awslc\` | AWS-LC backed, added in v0.0.28, replacing the OpenSSL backends ([v0.0.28 notes](https://github.com/anomalyco/blood/blob/main/releases/v0.0.28.md)). Needs \`allow_ffi: true\`. |
| Crypto (HMAC-SHA256 for SigV4, RSA for GCP JWT) | \`crypto.awslc\` | Implements \`crypto.Crypto\`, including \`hmac_sha256\`. RSA signing added in v0.0.29. |
| AWS SigV4 | \`s3.sigv4\` | Pure Blood, \`needs { crypto.Crypto }\`. \`Scope.service_name\` defaults to \`"s3"\` and is settable, so it can sign Lambda, IAM, CloudFront and STS requests too (verify non-S3 behavior against the AWS test suite). \`PathEncoding.Double\` is for most non-S3 services. Its README says it is pre-alpha and unaudited, and payload hashing uses unaudited \`std.crypto.sha256\`. Its tests already check official AWS S3 vectors. ([sigv4 README](https://github.com/anomalyco/blood/blob/main/pkg/s3/sigv4/README.md)) |
| S3 objects | \`s3\` (optional) | Object get/put/head/delete/list/multipart and presign. No bucket create/delete found in its client, so bucket lifecycle goes through Stratus's own signed REST calls. README: pre-alpha, unaudited. Prefer one internal AWS REST client for everything so signing, retries and error parsing live in one place. |
| XML (S3, IAM, CloudFront responses) | \`xml\` | Scanner and writer. |
| JSON | \`std.json\` | \`@derive(std.Json)\`, \`std.json.encode\`, \`std.json.decode\`, pretty formatting. |
| TOML config | \`toml\` | \`toml.parse\`, typed getters, comment-preserving edits. |
| Local state | \`sql\` + \`sql.sqlite\` | \`sql.sqlite\` runs on \`bsqlite\` (pure-Blood SQLite). \`sql.sqlite.Open(path, options)\` for a file, \`sql.sqlite.Memory\` in tests. Parameters are bound, never interpolated. |
| Zip Lambda bundles | \`zip\` | Deterministic writer (\`zip.Archive.put\`, \`to_bytes\`), so the same build gives the same hash. |
| Directory walking / globs | \`walk\` | Build output discovery, ignore rules. |
| CLI | \`std.cli\` | \`@derive(cli.Command)\`; subcommands are enum variants; \`cli.parse\`, \`cli.run_as\`. |
| Diff text | \`diff\` | Optional, for human plan output. |
| MCP (stretch) | \`mcp\`, \`mcp.stdio\` | Sans-I/O MCP server core plus stdio transport. |
| Processes | \`std.sys.Process\` | Only for running the user's build command (\`build = "npm run build"\`). Never for cloud CLIs. |
| Files, env | \`std.sys.Fs\`, \`std.sys.Env\` | \`std.sys.Fs.read_text\`, \`std.sys.write_text\`; \`std.sys.Env.var\`. |

## 5. Security posture

- **Credentials** come only from each cloud's standard places. Stratus never writes credentials to disk, state, logs or plan output.
  - AWS: \`AWS_ACCESS_KEY_ID\`, \`AWS_SECRET_ACCESS_KEY\`, \`AWS_SESSION_TOKEN\`, then the shared credentials/config files (\`~/.aws/credentials\`, \`~/.aws/config\`, \`AWS_PROFILE\`). v0 supports static keys and session tokens in those files. SSO and \`credential_process\` are later (open question).
  - Cloudflare: \`CLOUDFLARE_API_TOKEN\` and \`CLOUDFLARE_ACCOUNT_ID\`.
  - GCP (milestone 2): \`GOOGLE_APPLICATION_CREDENTIALS\` service-account JSON, or Application Default Credentials.
  - Hold secrets in \`std.Redacted<str>\` (used by \`s3.sigv4.Credentials\`).
- **Signing and TLS** use \`crypto.awslc\` and \`tls.awslc\`: bindings to AWS-LC, an audited library. **Blood's own bindings and its SigV4 package are unaudited**, and Blood's pure-Blood crypto (\`crypto.Unaudited\`, \`std.crypto\`) is unaudited and for tests only ([README, Cryptography and TLS](https://github.com/anomalyco/blood/blob/main/README.md#cryptography-and-tls)). Production builds must provide the \`awslc\` layers; CI fails if a release binary links \`Unaudited\` layers (check the build config / \`provide\` sites).
- **Launch gate:** an independent review of (a) the \`crypto.awslc\` / \`tls.awslc\` binding code paths Stratus uses, (b) Stratus's SigV4 usage and credential handling, and (c) state and lock handling. No public "production-ready" claim before that review. Until then the README labels Stratus experimental.
- **SigV4 golden tests** from AWS's published Signature Version 4 test suite, plus the worked examples in the AWS docs, including non-S3 services and session tokens.
- **Least privilege:** \`stratus init\` writes \`stratus/iam-policy.aws.json\` and a Cloudflare token-permissions list, scoped to the resources of the chosen app kinds. Ship docs, not auto-created admin roles.
- **Ownership tags:** every taggable resource gets \`stratus:managed-by=stratus\`, \`stratus:app=<name>\`, \`stratus:stage=<stage>\`. \`destroy\` only deletes resources recorded in state **and** carrying the matching tags (where the service supports tags). Untagged or foreign resources are refused.
- **No secrets in state.** State stores resource IDs, attributes and hashes. Environment variables marked secret are stored as references (name + source), never values. A test scans state files for known secret markers.
- **State at rest:** remote state bucket is private, encrypted, versioned. Lock uses conditional writes.

## 6. Cloud-neutral model

\`stratus.toml\` describes the app, not the cloud. Each kind maps to per-cloud resources:

| Kind | AWS (v0) | Cloudflare (v0) | GCP (milestone 2) |
|---|---|---|---|
| \`static_site\` | private S3 bucket + CloudFront distribution with Origin Access Control + bucket policy | Worker with static assets (\`workers.dev\` subdomain) + optional R2 bucket | GCS bucket (+ Cloud CDN later) |
| \`function\` | IAM execution role + Lambda function (zip) + Lambda function URL | Worker script + \`workers.dev\` subdomain | Cloud Run service |
| \`container_service\` | modeled only; ECS Fargate later | modeled only | Cloud Run later |
| \`database\`, \`queue\` | reserved | reserved (D1, Queues later) | reserved |

Cloudflare note: Cloudflare's current direction serves static assets from Workers; v0 uses Workers static assets rather than Pages. Verify the Workers static-assets upload API (manifest, upload session, completion token) against Cloudflare's API docs during milestone 4.

### Resource types v0 must implement

AWS:
- \`aws.s3.bucket\` (create, head, delete, public access block, encryption, tags, versioning)
- \`aws.s3.object\` (sync a directory: upload changed by hash, delete removed)
- \`aws.s3.bucket_policy\`
- \`aws.cloudfront.origin_access_control\`
- \`aws.cloudfront.distribution\` (create, get, update, disable then delete, invalidation)
- \`aws.iam.role\` and \`aws.iam.role_policy\` (Lambda trust policy, basic logs policy)
- \`aws.lambda.function\` (create/update code and config, wait for active)
- \`aws.lambda.function_url\` and the resource-based permission that allows public invoke
- \`aws.cloudwatch.log_group\` (for \`logs\`; read-only is enough if Lambda creates it)

Cloudflare:
- \`cloudflare.worker\` (upload script or static-assets Worker, delete)
- \`cloudflare.worker_subdomain\` (enable \`workers.dev\`)
- \`cloudflare.r2.bucket\`
- \`cloudflare.dns.record\`

Each resource type is a small module implementing the provider SDK (section 7). Adding a resource must not require changing the engine.

## 7. Engine architecture

### 7.1 Provider SDK (Blood services)

Blood \`service\` + \`layer\` is the plug-in mechanism (same pattern as \`service Users\` / \`layer Users.Live: Users\` in the README). Sketch, names are ours to define; check Blood syntax for service methods with \`needs\`/\`fails\`:

\`\`\`blood
// Shape only. Verify Blood service syntax in docs before writing.
pub struct ResourceAddr { pub provider: str, pub type_name: str, pub name: str }

pub struct Desired { pub addr: ResourceAddr, pub inputs: std.json.Value, pub depends_on: Vec<ResourceAddr> }

pub struct Observed { pub addr: ResourceAddr, pub remote_id: str, pub attrs: std.json.Value }

pub enum Change { Create, Update { fields: Vec<str> }, Replace { fields: Vec<str> }, Delete, Noop }

service Provider {
    fn name() -> str
    fn resource_types() -> Vec<str>
    fn validate(d: Desired) -> Vec<Diagnostic>
    fn read(addr: ResourceAddr, remote_id: str) -> Option<Observed> needs { http.Client } fails { ProviderError }
    fn diff(d: Desired, o: Observed) -> Change
    fn create(d: Desired) -> Observed needs { http.Client } fails { ProviderError }
    fn update(d: Desired, o: Observed) -> Observed needs { http.Client } fails { ProviderError }
    fn delete(o: Observed) -> () needs { http.Client } fails { ProviderError }
    // Fields that force replacement rather than in-place update are declared per type.
}
\`\`\`

- One layer per cloud: \`AwsProvider\`, \`CloudflareProvider\`, later \`GcpProvider\`.
- A registry maps \`provider\` name to its layer. The engine only talks to \`Provider\`.
- \`ProviderError\` classifies: \`Retryable\` (429, 5xx, timeouts, AWS throttling codes), \`Conflict\`, \`NotFound\`, \`Auth\`, \`Invalid\`, \`Fatal\`. Retry policy lives in the engine, not in each provider: exponential backoff with jitter, capped attempts, honors \`Retry-After\`.
- Async cloud operations (CloudFront deployment, Lambda \`Pending\` state) are polled by the provider's \`create\`/\`update\`/\`delete\` until stable or a timeout, reporting progress events.
- Transport: one internal HTTP helper per cloud. AWS helper builds the request, signs with \`s3.sigv4.sign\`, sends through \`http.Client\`, parses XML or JSON errors. Cloudflare helper adds \`Authorization: Bearer <token>\` and parses the \`{success, errors, result}\` envelope.

### 7.2 From app to graph

1. Load and validate \`stratus.toml\`.
2. Resolve the target cloud (\`--cloud\`, else \`default_cloud\`).
3. Run detection if \`kind\` is absent.
4. Expand the app kind into cloud resources (\`expand/aws.blood\`, \`expand/cloudflare.blood\`): produces \`Desired\` nodes with dependencies. Expansion is pure: no network, no disk except reading build output for hashes.
5. Build a DAG, topologically sort, reject cycles.

### 7.3 Plan

Inputs: desired graph, state (last applied), and optionally fresh reads from the cloud (\`--refresh\`, default on for \`drift\`, off for \`plan\` unless asked).

Output: ordered list of changes with reasons. JSON schema is versioned:

\`\`\`json
{
  "schema": "stratus.plan.v1",
  "app": "shop",
  "stage": "prod",
  "cloud": "aws",
  "changes": [
    {"addr": "aws.s3.bucket.site", "action": "create", "reason": "not in state"},
    {"addr": "aws.s3.object.site", "action": "update", "reason": "12 files changed, 1 removed", "detail": {"upload": 12, "delete": 1}},
    {"addr": "aws.cloudfront.distribution.site", "action": "noop"}
  ],
  "summary": {"create": 1, "update": 1, "replace": 0, "delete": 0, "noop": 1},
  "diagnostics": []
}
\`\`\`

\`plan --out plan.json\` saves the plan; \`deploy --plan plan.json\` applies exactly that plan and refuses if state changed since (compare state serial).

### 7.4 Apply, retries, rollback

- Apply walks the plan in dependency order. Independent nodes may run in parallel later; v0 is sequential for determinism.
- Each step is journaled in state **before** the call (\`pending\`) and after (\`done\` / \`failed\`), so a crash leaves a recoverable record. The next \`plan\` refreshes pending resources by reading the cloud.
- Retry retryable errors with backoff.
- On failure: stop, then roll back the steps this run completed, in reverse order: delete resources created in this run; restore previous configuration for updated resources when the provider stored the prior inputs in state. Rollback is best effort; anything it cannot undo is reported with the resource address and left in state as \`tainted\`. Data resources (buckets with objects) are never deleted by rollback.
- \`deploy --no-rollback\` disables it.

### 7.5 Drift

\`stratus drift\` reads every resource in state from the cloud and compares normalized attributes with state. Reports \`missing\`, \`changed\` (with fields), \`ok\`. \`plan --refresh\` folds drift into the plan as updates that restore desired state. Exit code 4 when drift is found.

### 7.6 Destroy

\`stratus destroy\` plans deletion of everything in state for this app and stage, in reverse dependency order, after the tag/ownership check. Buckets are emptied only with \`--force\` (objects are listed first and the count shown). Requires \`--yes\` in non-interactive mode or when \`--json\` is set.

## 8. State model

Local: \`.stratus/state.db\` (SQLite via \`sql.sqlite\`). Also \`.stratus/\` holds generated artifacts (Lambda zip, plan files) and is git-ignored except config.

Schema (v1):

\`\`\`sql
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);          -- schema_version, app, stage, cloud, serial, lineage
CREATE TABLE resources (
  addr TEXT PRIMARY KEY,          -- e.g. aws.s3.bucket.site
  provider TEXT NOT NULL,
  type_name TEXT NOT NULL,
  remote_id TEXT NOT NULL,
  inputs_json TEXT NOT NULL,      -- desired inputs at last apply, secrets excluded
  attrs_json TEXT NOT NULL,       -- observed attributes, secrets excluded
  status TEXT NOT NULL,           -- pending | done | failed | tainted
  updated_at TEXT NOT NULL
);
CREATE TABLE deps (addr TEXT NOT NULL, depends_on TEXT NOT NULL, PRIMARY KEY (addr, depends_on));
CREATE TABLE runs (
  id TEXT PRIMARY KEY, command TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  result TEXT, plan_json TEXT
);
CREATE TABLE events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, at TEXT NOT NULL,
  kind TEXT NOT NULL,             -- plan.created | step.started | step.retry | step.done | step.failed | rollback.started | drift.found | lock.acquired ...
  addr TEXT, data_json TEXT
);
CREATE TABLE locks (name TEXT PRIMARY KEY, holder TEXT NOT NULL, acquired_at TEXT NOT NULL, expires_at TEXT NOT NULL);
\`\`\`

- \`serial\` increments on every successful write; \`lineage\` is a random ID created once, to detect unrelated state.
- \`events\` is append-only. It is the feed a future control plane reads (deploy history, audit). Keep event kinds stable and documented.
- Migrations are numbered and applied on open.

Remote backend (customer's own storage):
- \`[state] backend = "local" | "s3" | "r2"\`.
- Remote stores one state snapshot object (SQLite file bytes, or a JSON export; pick JSON export for readability by a control plane, verify size is fine) at \`<prefix>/<app>/<stage>/state.json\`, and a lock object \`<prefix>/<app>/<stage>/lock.json\`.
- Lock: create the lock with a conditional write (\`If-None-Match: *\`), holding holder ID and expiry. Release by deleting only if the holder matches. Stale locks (past expiry) can be broken with \`stratus state unlock\`. Verify conditional-write support on R2.
- \`stratus state bootstrap --backend s3|r2\` creates the bucket (private, encrypted, versioned) if missing, using the same provider modules.
- Pull remote state at start, push after each successful write, always under the lock.

## 9. Config file: \`stratus.toml\`

One file, deployable to either cloud.

\`\`\`toml
[app]
name = "shop"
kind = "static_site"          # static_site | function ; omit to let \`stratus detect\` fill it
default_cloud = "aws"         # aws | cloudflare
stage = "prod"

[build]
command = "npm run build"     # optional; run before packaging
output = "dist"               # static_site: directory to publish
spa = true                    # serve index.html for unknown paths

[function]
entry = "src/index.ts"        # function kind only
runtime = "node"              # node (AWS Lambda node runtime, Cloudflare Worker module)
handler = "index.handler"     # AWS only

[env]
LOG_LEVEL = "info"            # plain values only; secrets are references, see below

[env.secrets]
DATABASE_URL = { from = "env", name = "DATABASE_URL" }   # read at deploy time, never stored

[cloud.aws]
region = "us-west-2"
profile = "default"           # optional

[cloud.cloudflare]
account_id_env = "CLOUDFLARE_ACCOUNT_ID"
workers_subdomain = true

[state]
backend = "local"             # local | s3 | r2
bucket = "shop-stratus-state" # remote only
prefix = "stratus"
\`\`\`

Unknown keys are errors (catch typos from agents). \`stratus init\` writes this file with detected values and comments.

## 10. Detection

\`stratus detect\` inspects the directory and prints kind, framework and output dir with reasons:
- \`wrangler.toml\` / \`wrangler.json\` with a Worker entry → \`function\` (Cloudflare-shaped).
- \`package.json\` with \`vite\` and no server framework → \`static_site\`, output \`dist\`.
- Next.js with \`output: "export"\` → \`static_site\`, output \`out\`. Next.js server output is out of scope for v0; report it as unsupported with the reason.
- Plain \`index.html\` → \`static_site\`.
- \`Dockerfile\` → \`container_service\`, reported as "modeled, not supported in v0".
- Ambiguous → exit 3 with the candidates in JSON.

## 11. CLI

\`\`\`
stratus init [--cloud aws|cloudflare]
stratus detect [--json]
stratus plan [--cloud aws|cloudflare] [--refresh] [--out plan.json] [--json]
stratus deploy [--cloud ...] [--plan plan.json] [--yes] [--no-rollback] [--dry-run] [--json]
stratus status [--json]
stratus drift [--json]
stratus logs [--since 15m] [--json]
stratus destroy [--yes] [--force] [--json]
stratus state bootstrap|pull|push|unlock
stratus mcp            # stretch
\`\`\`

Global: \`--json\`, \`--stage\`, \`--config\`, \`-v\`.

Exit codes (stable, documented):

| Code | Meaning |
|---|---|
| 0 | success, or plan with no changes |
| 1 | generic error |
| 2 | usage / config error |
| 3 | detection ambiguous or unsupported app |
| 4 | drift found (\`drift\`), or changes pending (\`plan --detailed-exitcode\`) |
| 5 | cloud auth error |
| 6 | cloud API error after retries |
| 7 | state locked |
| 8 | apply failed and rollback completed |
| 9 | apply failed and rollback incomplete |

With \`--json\`, stdout is exactly one JSON document (or newline-delimited events for long commands, documented per command); human messages go to stderr.

Example human plan:

\`\`\`
Stratus plan: shop (prod) on aws us-west-2

  + aws.s3.bucket.site                 create   not in state
  + aws.s3.bucket_policy.site          create
  + aws.cloudfront.origin_access_control.site  create
  + aws.cloudfront.distribution.site   create
  ~ aws.s3.object.site                 update   12 upload, 1 delete

Plan: 4 to create, 1 to update, 0 to replace, 0 to delete.
\`\`\`

Example deploy result:

\`\`\`
Deployed shop (prod) on aws in 3m12s
  url: https://dxxxxxxxxxxxxx.cloudfront.net
\`\`\`

## 12. Repository layout

\`\`\`
stratus/
  workspace.blood            # toolchain: "0.0.30", members
  package.blood
  src/
    main.blood               # CLI entry, provide host + tls.awslc + crypto.awslc
    cli/                     # arg parsing, output (human/json), exit codes
    config/                  # stratus.toml load + validate
    detect/
    model/                   # cloud-neutral app model
    graph/                   # DAG, topo sort
    expand/aws.blood
    expand/cloudflare.blood
    engine/                  # plan, apply, retry, rollback, drift, destroy
    state/                   # sqlite schema, migrations, remote backend, locks
    provider/sdk.blood       # Provider service, registry, ProviderError
    provider/http/           # shared request helpers, retry classification
    provider/aws/            # SigV4 signing, rest client, resources/*.blood
    provider/cloudflare/     # api client, resources/*.blood
    events/
  testdata/
    apps/{vite-static,node-function,plain-html}/
    golden/{aws,cloudflare}/
    sigv4/                   # AWS test suite files
  docs/
  .github/workflows/ci.yml
\`\`\`

Capability split: \`graph\`, \`model\`, \`expand\` and \`engine\` planning are pure (no \`.Net\`). Only provider packages and the remote state backend get network.

## 13. Test plan

1. **Unit tests** for config validation, detection, graph ordering, plan computation, retry classification, state migrations, lock logic. Use \`provide { std.sys.MemFs }\`, \`sql.sqlite.Memory\`, \`std.sys.Clock.Fixed\`.
2. **SigV4 golden tests**: AWS published test suite (get-vanilla, query order, header trimming, UTF-8 paths, and so on) plus docs examples; include \`service_name\` values other than \`s3\` (Lambda, IAM, CloudFront) and session tokens.
3. **Provider contract tests** against \`http.Client.Stub\`: each resource's create/read/update/delete sends the expected method, path, headers and body, and parses recorded responses (fixtures captured from real APIs or official docs, with account IDs scrubbed).
4. **Golden tests for expansion**: for each sample app and each cloud, \`stratus plan --json\` (with empty state, stubbed cloud) matches \`testdata/golden/<cloud>/<app>.plan.json\`. \`--update\` regenerates; review diffs.
5. **Engine tests** with an in-memory fake provider: partial failure triggers rollback; crash between pending and done is recovered on next plan; retries stop at the cap; drift detection; destroy refuses untagged resources.
6. **Secret scan test**: state and plan outputs never contain planted secret values.
7. **Dry run**: \`deploy --dry-run\` builds, expands and plans, makes no mutating calls (stub asserts zero writes).
8. **Optional real-cloud smoke test**, manual or gated on secrets in CI, in a sandbox account: deploy each sample app to AWS and Cloudflare, check the URL returns 200, run drift (expect none), destroy, confirm nothing tagged remains. Never run against production accounts.

## 14. Done criteria (machine checks)

- \`blood check && blood lint && blood test\` pass on the pinned toolchain \`0.0.30\` in CI on Linux x86-64 and macOS arm64.
- \`blood build stratus.main -o stratus\` produces a binary; \`./stratus --version\` prints the Stratus version and \`blood 0.0.30\`.
- All SigV4 golden vectors pass.
- Golden plan files match for 3 sample apps (\`vite-static\`, \`plain-html\`, \`node-function\`) on both \`aws\` and \`cloudflare\` (6 files).
- Every command accepts \`--json\` and emits valid JSON (checked with \`jq\` in CI); exit-code table covered by tests.
- Rollback, crash recovery, lock contention and drift tests pass.
- Secret scan test passes.
- No \`OpenTofu\`, \`Terraform\`, \`Pulumi\`, \`CloudFormation\` or \`aws\` CLI invocation in the code (\`rg\` check for process calls to those binaries).
- Release build provides \`crypto.awslc\` / \`tls.awslc\`, not \`Unaudited\` layers.
- Optional smoke test recorded with output logs before any launch post.

## 15. Milestones (sized for agent sessions; each is one or more sessions)

Estimates are session counts, not promises.

**M0. Bootstrap (1 session).** Create repo skeleton in \`eredhq/stratus\`, pin \`toolchain: "0.0.30"\`, add deps, CI running \`blood check/lint/test\`, MIT license, empty CLI with \`--version\` and \`--json\`.

**M1. Core model and state (3–4 sessions).** Config loader and validation, detection, neutral model, DAG, SQLite schema and migrations, events, local locking.

**M2. Engine (4–5 sessions).** Provider service and registry, fake provider, plan/diff, apply with journal, retries, rollback, crash recovery, drift, destroy with ownership checks, JSON plan schema.

**M3. AWS provider (6–8 sessions).** Credential loading (env, shared files, session tokens), SigV4 signing and golden suite, AWS REST helper with XML/JSON error parsing, then resources: S3 bucket, objects sync, bucket policy, IAM role and policy, Lambda function, function URL and permission, CloudFront OAC and distribution with waits, log reads for \`logs\`. Expansion for \`static_site\` and \`function\`.

**M4. Cloudflare provider (4–5 sessions).** Token auth, API envelope and errors, Workers script upload, Workers static assets upload (verify API), workers.dev subdomain, R2 bucket, DNS record. Expansion for both kinds.

**M5. Remote state (2–3 sessions).** S3 and R2 backends, conditional-write locks, \`state bootstrap|pull|push|unlock\`.

**M6. Hardening and docs (3–4 sessions).** Secret scan, least-privilege policy docs, README, error messages, optional smoke tests on both clouds, security review prep (launch gate).

**M7. GCP (milestone 2, 4–6 sessions).** Service-account OAuth (JWT signed with RSA via \`crypto.awslc\`), GCS bucket, Cloud Run service, expansion.

**Later.** Azure, containers, custom domains on AWS, MCP server mode, parallel apply, control plane.

## 16. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Blood pre-alpha churn, breaking changes between releases | Pin \`0.0.30\` in \`workspace.blood\` and CI; upgrade deliberately with \`blood rewrite --to\`, in its own PR, with tests. Keep Blood-specific calls behind thin internal modules (\`fs\`, \`http\`, \`sql\`, \`crypto\`) so a migration touches few files. |
| Unaudited Blood bindings for AWS-LC, and unaudited \`s3.sigv4\` | Golden vectors, production uses \`awslc\` layers only, independent review is a launch gate, README says experimental until then. |
| Building an engine is much larger than a wrapper | Small v0 resource set, sequential apply, fake-provider engine tests first, one cloud finished before the second starts. |
| Cloud APIs are fiddly (CloudFront waits, Lambda eventual consistency, Workers asset upload sessions) | Contract tests from recorded fixtures, polling with timeouts, journaled steps. |
| Partial failures leave orphans | Journal, rollback, \`tainted\` status, drift and destroy that find them by state and tags. |
| Credential handling bugs | Redacted types, no secrets in state, secret scan test. |
| Blood on Windows is experimental | Support Linux and macOS only in v0. |

## 17. README and launch notes

README outline:
1. One line: "Stratus deploys apps into your own AWS or Cloudflare account. One binary, written in Blood."
2. Status: experimental, pre-1.0, Blood pinned to 0.0.30.
3. Install (release binaries for Linux x86-64/arm64 and macOS arm64).
4. Quickstart: \`stratus init\`, \`stratus plan\`, \`stratus deploy --cloud aws\`, \`stratus deploy --cloud cloudflare\`, \`stratus destroy\`.
5. \`stratus.toml\` reference.
6. Credentials and least-privilege permissions per cloud.
7. State: local and remote, locking.
8. JSON output and exit codes for agents.
9. Security: signing and TLS via AWS-LC bindings, review status stated honestly.
10. Roadmap: GCP, Azure, containers, MCP.

Launch (Show HN), only after Andrew approves the post:
- Angle: "Show HN: Stratus – deploy agent-built apps into your own AWS or Cloudflare, a deploy engine written in Blood".
- Show real terminal output and the JSON plan. Link the repo. Say plainly that it is experimental and which resources are supported.
- No claims of audits, users or benchmarks that don't exist. Label Blood as pre-alpha.
- Andrew's standing OK covers Show HN posts from new Ered accounts; the post text still goes to him first.

## 18. Open questions

1. Is the \`eredhq\` GitHub org created? It did not resolve when this spec was written.
2. AWS SSO / IAM Identity Center and \`credential_process\`: needed for v0 users, or are static keys and session tokens enough?
3. Remote state format: SQLite bytes or JSON export? JSON is easier for a future control plane.
4. Does R2 support \`If-None-Match: *\` conditional writes for locking? Verify; fallback is a lock service or lease object with compare-and-swap via ETag.
5. Cloudflare static sites: confirm Workers static assets upload through the API without \`wrangler\`, including SPA fallback.
6. Lambda function URLs: public (\`NONE\` auth) by default, or IAM auth by default?
7. Next.js server apps: out of scope for v0; which adapter later?
8. Who does the security review of the Blood AWS-LC bindings and SigV4 usage, and when?
9. Should Stratus vendor \`s3.sigv4\` or depend on it as a first-party package that moves with the Blood pin?
