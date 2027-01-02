# Cloudflare live smoke test, 2027-01-01

First live run of Stratus against Ered's Cloudflare account. Branch `smoke/cloudflare-live`, based on `cursor/stratus-v0-blood-41a6` at 7f96158. Blood 0.0.30, Linux. The API token is never written here.

## Setup

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.30
export PATH="$HOME/.blood/bin:$PATH" BLOOD_TOOLCHAIN_AUTO=1
blood check && blood lint && blood test
blood build stratus.main -o stratus
./stratus --version            # 0.0.0 (blood 0.0.30)
export CLOUDFLARE_API_TOKEN=$(cat <token file>)   # redacted
export CLOUDFLARE_ACCOUNT_ID=<account id>
curl -s -H "Authorization: Bearer $CLOUDFLARE_API_TOKEN" \
  https://api.cloudflare.com/client/v4/accounts/$CLOUDFLARE_ACCOUNT_ID/tokens/verify | jq .success   # true
```

Build: check, lint and 60 tests passed (about 42 s); build about 29 s.

Box note: this machine's DNS resolves public hosts to 198.18.0.0/15, and Blood's HTTP client refuses non-global addresses ("private address ... is not allowed"). Mapping `api.cloudflare.com` to its real public address in `/etc/hosts` on the box let the client connect directly. No Stratus change was made for this.

Smoke app (`stratus-smoke-full`): `kind = "static_site"`, `default_cloud = "cloudflare"`, `build.output = "public"`, one `index.html`.

## Results (fixed binary, clean state)

| Step | Command | Outcome | Time |
|---|---|---|---|
| Plan | `stratus plan --json` | 2 to create: worker, workers.dev subdomain | 8 ms |
| Deploy | `stratus deploy --cloud cloudflare --yes --json` | exit 0 | 2742 ms |
| Static asset | `GET https://stratus-smoke-full-prod.auctionhouse-web.workers.dev/` | 200, `stratus-smoke-full-v1` | 171 ms |
| Function response | `GET .../nope` | 200, `ok` from the Worker module | 166 ms |
| Plan again | `stratus plan --json` | 2 noop | 5 ms |
| Plan refresh | `stratus plan --refresh --json` | 2 noop | 433 ms |
| Drift | `stratus drift --json` | both `ok`, `drifted: false` | 373 ms |
| Change | edit `public/index.html` to v2, `stratus plan --json` | worker `update` | 5 ms |
| Redeploy | `stratus deploy --cloud cloudflare --yes --json` | exit 0, `/` serves v2 | 2981 ms |
| Plan after update | `stratus plan --json` | 2 noop | 5 ms |
| Destroy | `stratus destroy --yes --json` | exit 0 | 525 ms |
| Verify | list scripts and buckets via API | no `stratus-smoke-*` left; URL returns 404 | |

Function app (`stratus-smoke-fn`, `kind = "function"`, entry `src/index.js`): deployed, and `GET https://stratus-smoke-fn-prod.auctionhouse-web.workers.dev/` returned `stratus-smoke-fn says hello`. The uploaded module matched the entry file. Destroy removed it.

R2: `stratus state bootstrap --backend r2` with `state.bucket = "stratus-smoke-state"` created the bucket. `PUT` then `GET` of object `smoke.txt` through the Cloudflare R2 objects API both returned 200, and the GET body matched. The object was deleted through the API, then `stratus destroy --yes` deleted the bucket.

## Bugs found and fixed

1. `deploy` called `engine.apply(plan, [], ...)`, so every create failed with "missing desired" before any cloud call. Deploy now passes the expanded desired resources.
2. Cloudflare expansion never recorded ownership tags, so `destroy` refused every resource ("refusing to destroy untagged or foreign resource"). Expansion now writes `stratus:managed-by`, `stratus:app` and `stratus:stage` into the inputs stored in state.
3. Worker and subdomain reads used `GET /workers/scripts/:name`, which returns the multipart module body, so `drift` and `plan --refresh` failed with exit 6. Reads now use `/settings`, which returns the JSON envelope.
4. A live Cloudflare read cannot return the inputs Stratus applied, so even a successful read would have reported drift. For Cloudflare, `drift` now checks existence, and `plan --refresh` checks existence live and compares desired inputs with the last-applied inputs.
5. Changing a static asset or function entry did not change the plan, so redeploys were noops. Expansion now adds `content_sha256` over the output directory or entry file.
6. Function apps ignored `function.entry` and always uploaded a hardcoded `ok` module. The entry file is now uploaded.
7. Destroy deleted the workers.dev subdomain by deleting the script, then deleting the worker returned 404 and failed. A 404 on delete is now treated as already gone.
8. `state bootstrap --backend r2` printed success without creating the bucket. It now creates the R2 bucket if missing and records it in state with ownership tags so destroy removes it.

Cloudflare transport errors now include the underlying client error text, which is how the DNS issue above was found.

## Open issues

- App expansion never creates an R2 bucket for the app itself. The spec lists an optional R2 bucket for `static_site`, but `stratus.toml` has no key for it. That needs a config design decision.
- `state push|pull|lock` for R2 uses the S3 API and needs R2 S3 access keys (`could not read shared AWS credentials` here). The scoped API token cannot do this.
- `destroy --force` is parsed but ignored. A non-empty R2 bucket cannot be deleted; the smoke object was removed through the API first.
- `--cloud` on `plan` and `deploy` was parsed but ignored; the cloud came from `app.default_cloud`. Fixed after this report: `--cloud` now overrides `app.default_cloud`.
- `--json` made `destroy` skip the `--yes` requirement. Fixed after this report: `destroy` requires `--yes` either way.
- The bare `/` URL can be served from Cloudflare's cache (`cf-cache-status: HIT`) for a short time after an update; cache-busting query strings showed the new content immediately.
- Resource addresses are doubled, for example `cloudflare.cloudflare.worker.app` (matches the golden plans).
