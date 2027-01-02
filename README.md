# Stratus

Stratus deploys apps into your own AWS or Cloudflare account. One binary, written in Blood.

**Status: experimental, pre-1.0.** Blood is pinned to 0.0.30. Stratus signs cloud requests itself. It does not shell out to OpenTofu, Terraform, Pulumi, CloudFormation, the AWS CLI, Wrangler, or gcloud.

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

Every command accepts `--json`. Exit codes: 0 ok, 1 generic, 2 usage, 3 detection, 4 drift or pending changes, 5 auth, 6 locked.

## Security

Production builds use `crypto.awslc` and `tls.awslc`. Tests use unaudited layers and HTTP stubs. No real-cloud smoke test has been run. Blood is pre-alpha.

## License

MIT. See [LICENSE](LICENSE).
