# Installation

Chronos builds locally from source with no remote service, account, or telemetry dependency.

## Verified Environment

Verified baseline & candidate host (`work/BASELINE.md`, `work/baseline-results/result.json`):

- **OS / Arch**: macOS 26.6.1 (25G76), `arm64` native (Linux x86-64 also tested in original 0.3.0 release per `VALIDATION.md`)
- **Rust**: `1.88.0` (pinned via `rust-toolchain.toml`; add `wasm32-unknown-unknown` target to rebuild `Chronos-Studio.html`)
- **C Toolchain**: Apple clang 21.0.0 / Xcode Command Line Tools on macOS, or GCC/Clang on Linux
- **Python**: `3.10+` (`3.12.14` verified in isolated `work/venv`)

Optional verification toolchains:

- **Playwright + Chromium**: for offline UI checks (`tools/browser_test.py`, `bench/report_test.py`, UI matrix)
- **Go `1.27.5`**: for Porcupine linearizability comparison (`bench/porcupine`)
- **Java (OpenJDK 21 / 26.0.2) + `tla2tools.jar`**: for TLC model-checker comparison (`bench/tlc/run.py`)
- **Node.js `26.2.0`**: for VS Code extension routing tests (`vscode/test.js`)
- **PostgreSQL 16 + Redis**: for live loopback database checks (`tools/services.py`); absent in the baseline Mac snapshot (marked `blocked` in `work/live-partial.json`)
- **Docker**: optional container build (`Dockerfile`); daemon availability is required for runtime verification (pending in baseline snapshot)

## Build the Native CLI

From the `chronos/` directory:

```sh
cargo build --locked --release -p chronos-cli
./target/release/chronos --version
```

To build the full workspace and run qualification checks:

```sh
cargo build --locked --release
python3 tools/qualify.py
```

## Rebuild Offline Studio (WASM)

```sh
rustup target add wasm32-unknown-unknown
python3 tools/studio.py
```

This generates the standalone `Chronos-Studio.html` at the repository root. No web server is required to open it.

## Optional Python Virtual Environment

```sh
python3 -m venv .venv
.venv/bin/pip install playwright
.venv/bin/python -m playwright install chromium
```

For live service wrappers (where wheel/binary availability permits):

```sh
.venv/bin/pip install -r integrations/requirements.txt
```

> [!NOTE]
> On macOS `arm64`, the `pgserver` wheel failed to install/import in the baseline run (`ModuleNotFoundError: No module named 'pgserver'`). Native `postgres`/`initdb` and `redis-server` binaries can be supplied via `CHRONOS_PG_BIN` and `CHRONOS_REDIS_BIN` (see `tools/services.py`).

## VS Code Extension

The packaged extension (`chronos-replay-0.9.0.vsix`) can be installed in VS Code or run from `vscode/` via F5 (Extension Development Host). Configure `chronos.binary` to the absolute path of the built `chronos` executable.
