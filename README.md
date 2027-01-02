# Stratus

Stratus deploys apps into your own AWS or Cloudflare account. One binary, written in Blood.

**Status: experimental, pre-1.0.** Blood is pinned to 0.0.30. This is a rewrite of the earlier Go stub; the engine, providers, and CLI are in progress. See [docs/SPEC.md](docs/SPEC.md).

## Build

Requires Clang 16+ and Blood 0.0.30:

```sh
curl -fsSL https://blood-lang.org/install.sh | sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_TOOLCHAIN_AUTO=1
blood check && blood lint && blood test
blood build stratus.main -o stratus
./stratus --version
```

## License

MIT. See [LICENSE](LICENSE).
