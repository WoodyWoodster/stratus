# Stratus

Stratus deploys apps into your own AWS or Cloudflare account. One binary, written in Blood.

**Status: experimental, pre-1.0.** Blood is pinned to 0.0.30.

**What works today**

- **Cloudflare:** a live smoke test on Jan 1, 2027 deployed a static site and a function app to Workers, served them over workers.dev, detected a content change and redeployed it, and destroyed everything it created. It also created an R2 state bucket with `state bootstrap --backend r2`. That first run found eight bugs, including `deploy` failing before any cloud call; they are fixed here. See [docs/smoke/cloudflare-2027-01-01.md](docs/smoke/cloudflare-2027-01-01.md).
- **AWS:** a live smoke test on Jan 2, 2027 deployed a static site (S3 + CloudFront) and a function app (Lambda function URL) in us-west-2, served both over HTTPS, detected content changes and redeployed them, and destroyed everything it created. That first run found many AWS bugs, including every request failing before it was sent; they are fixed here. Not covered: binary assets, which S3 uploads can corrupt. See [docs/smoke/aws-2027-01-02.md](docs/smoke/aws-2027-01-02.md).
- **Not done:** GCP and Azure, `logs`, and the MCP server (`logs` and `mcp` exit with "not implemented yet").

Stratus signs cloud requests itself. It does not shell out to OpenTofu, Terraform, Pulumi, CloudFormation, the AWS CLI, Wrangler, or gcloud.

## Build

Requires Clang 16+ and Blood 0.0.30:

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.30
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_TOOLCHAIN_AUTO=1
blood check && blood lint && blood test
blood build stratus.main -o stratus
./stratus --version
```

## Quickstart

```sh
stratus init --cloud aws
stratus plan --json
stratus deploy --cloud aws --yes
stratus deploy --cloud cloudflare --yes
stratus destroy --yes
```

`stratus init` writes `stratus.toml`, `.stratus/aws-policy.json`, and `.stratus/cloudflare-token.txt`.

`plan` and `deploy` target `app.default_cloud` from `stratus.toml` unless you pass `--cloud aws` or `--cloud cloudflare`.

## Credentials

AWS: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, optional `AWS_SESSION_TOKEN`, or a profile in `~/.aws/credentials`. SSO is out of scope for v0.

Cloudflare: `CLOUDFLARE_API_TOKEN` and the account id env named in config (default `CLOUDFLARE_ACCOUNT_ID`).

## State

Local state lives in `.stratus/state.db`. Remote state uses `[state] backend = "s3"` or `"r2"` and stores `state.json` plus a lock object created with `If-None-Match: *`.

```sh
stratus state push
stratus state pull
stratus state unlock
```

## JSON and exit codes

Every command accepts `--json`. Exit codes: 0 ok, 1 generic, 2 usage, 3 detection, 4 drift or pending changes, 5 auth, 6 cloud error, 7 locked, 8 apply failed and rolled back, 9 apply failed and rollback incomplete. `destroy` requires `--yes`, with or without `--json`.

## Security

Production builds use `crypto.awslc` and `tls.awslc`. Tests use unaudited layers and HTTP stubs. Cloudflare and AWS have each had one live smoke test. Blood is pre-alpha.

## License

MIT. See [LICENSE](LICENSE).
