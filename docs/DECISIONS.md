# Decisions and API findings

Record of Blood API checks, spec "verify" items, and open-question defaults.

## Toolchain

- Blood **0.0.30** is the latest published GitHub release (`v0.0.30`, commit `c28f09053cb2fdabfd3bd6ee6aa8222ad3614309`). The spec mentioned a clone at `a9c762b`; that SHA is not the v0.0.30 tag. The pin is the release, as the spec requires.
- `workspace.blood` uses `toolchain: "0.0.30"` (no `v`) and `members: ["."]`.
- CI sets `BLOOD_TOOLCHAIN_AUTO=1`.

## Blood APIs that differed from the spec sketch

Checked against Blood 0.0.30 (`blood map --sig`, `blood show`, package READMEs):

| Spec sketch | Actual 0.0.30 API |
|---|---|
| `std.cli` as a package | CLI lives in **std**: `@derive(cli.Command)`, `cli.parse`, `cli.run_as`. No `blood pkg add cli`. |
| `std.sys.Fs.read_text` | Confirmed: `std.sys.Fs.read_text(path) -> str fails { IoError, Malformed }`. |
| `std.sys.write_text` | Confirmed helper: `std.sys.write_text(path, text)`. |
| `std.sys.Env.var` | Service method: `std.sys.Env.var(name) -> Option<str>`. |
| `http.client.Host` | Current README uses `http.Client.Host` and `http.Client.Stub(.empty())` with `http.ClientStubCtrl`. |
| `s3` package for objects | `blood pkg search s3` finds **`s3.sigv4` only**. There is no first-party `s3` object client in 0.0.30. Stratus will use its own signed REST calls. |
| `sql.sqlite.Open(path, options)` | Confirmed in the sql.sqlite README. Tests use `sql.sqlite.Memory`. |
| Clock | `std.sys.Clock.now() -> u64` (monotonic ns) and `wall() -> Timestamp`. There is no `now_ns` on Clock (`std.perf.now_ns` exists separately). |
| cwd | `std.sys.cwd()` needs `std.sys.FsSys`, not `std.sys.Fs`. Prefer relative paths and `std.sys.Fs.resolve`. |
| `--version` | `cli.run_as(name, version, body)` prints the `version` string as given. Stratus passes `"0.0.0 (blood 0.0.30)"`. |
| Provider service methods with `needs { http.Client }` | Blood 0.0.30 refuses `needs` on a service operation (`not_built_yet` / `unsupported_type`). `needs` belongs on the `layer`. The engine talks to `Provider`; AWS/Cloudflare layers declare `needs { http.Client }`. |
| `region` as a field name | `region` is a Blood keyword. Config uses `r#region` for the AWS region field. |
| Grant per target | Workspace grants are keyed by the last name in `via`. One grant per transitive package. `git.config` has `caps: []` and needs no grant. |
| `let mut` | Removed in this Blood vintage. Locals are mutable until borrowed. |
| `sql.Error` | Enum, not a struct. Catch names variants or binds the value. |

## Open questions (smallest defaults)

1. **eredhq org:** not created / not used. This rewrite lands on `WoodyWoodster/stratus`.
2. **AWS SSO / credential_process:** v0 supports static keys and session tokens from env and shared files only.
3. **Remote state format:** JSON export at `<prefix>/<app>/<stage>/state.json`.
4. **R2 `If-None-Match: *`:** not verified yet (needs M5). Fallback remains ETag compare-and-swap.
5. **Cloudflare Workers static assets upload API:** not verified yet (needs M4).
6. **Lambda function URLs:** public (`NONE` auth) by default so a function deploy yields a URL, matching static sites.
7. **Next.js server apps:** out of scope; detection reports unsupported.
8. **Security review owner/timing:** launch gate remains; no reviewer assigned in this rewrite.
9. **Vendor `s3.sigv4`?** Depend on the first-party package that moves with the Blood pin. Do not vendor.

## SigV4

- Official AWS zip `https://docs.aws.amazon.com/general/latest/gr/samples/aws-sig-v4-test-suite.zip` returns 404 as of this run. Fixtures under `testdata/sigv4/` are the published suite cases mirrored by AWS SDK tests.
- `s3.sigv4.sign` always adds `x-amz-content-sha256`, so it cannot match classic suite `Authorization` values (those omit that header). Production AWS calls use `s3.sigv4`. Golden suite vectors (`get-vanilla`, query order, header trim) use Stratus's suite signer.
- `s3.sigv4` accepts `service_name` other than `s3` (verified with `lambda` and `iam`) and session tokens.
- `crypto.awslc` layers can only be provided from `main` or a test, and the provide must sit in `main` itself. Nested `provide` inside `cli.run_as` is refused.

## Remote state and hardening

- Remote snapshots are JSON (`stratus.state.v1`), not the SQLite file.
- R2 uses the S3 API at `<account>.r2.cloudflarestorage.com` with signing region `auto`. Conditional writes are tested with stubs; a live R2 check was not possible without credentials.
- `stratus init` writes least-privilege policy files and does not overwrite an existing `stratus.toml`.
- Golden plans are produced by expansion plus `engine.plan` with empty state.

## Cloudflare provider

- Auth is `CLOUDFLARE_API_TOKEN` plus the account id env named in config (default `CLOUDFLARE_ACCOUNT_ID`).
- Static assets follow Cloudflare's direct-upload API: manifest session, multipart upload, completion JWT on the script.
- Blood 0.0.30 has no BLAKE3. Asset hashes are the first 32 hex characters of SHA-256, which Cloudflare accepts, and they do not dedupe against Wrangler.
- The CLI provides `Provider.Clouds`, which dispatches on `addr.provider`.

## AWS provider

- Credentials: env keys first, then `~/.aws/credentials` for the chosen profile. SSO and `credential_process` stay out of v0.
- REST calls are signed with `s3.sigv4` and sent through `http.Client`. Tests use `http.Client.Stub`.
- Lambda function URLs default to public `NONE` auth.
- `http.Client.Host` already provides `std.sys.Host`, so `main` does not provide Host a second time.

## M2 provider wiring

Until M3/M4 land real AWS and Cloudflare layers, the CLI provides `Provider.Memory`, an in-process fake backed by the local SQLite file. Engine tests use the same layer with `sql.sqlite.Memory`. Layer `let` bindings in Blood 0.0.30 are immutable, so the fake cannot keep a mutable `Map` in layer state.

## Capability split

- Root package currently holds all caps so M0 can boot. Later milestones will split planner/graph into members with `caps: []` if the single-package layout cannot express that.
- Production `main` will `provide` `crypto.awslc` and `tls.awslc`. Tests may use `crypto.Unaudited`.

## License

Kept the existing MIT `LICENSE`.
