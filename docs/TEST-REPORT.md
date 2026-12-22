# Test Report

This report aggregates all verified automated tests, including the baseline `mac_checks.py` run (`work/baseline-results/result.json`), live partial service check (`work/live-partial.json`), and the 5-width offline Playwright UI matrix (`work/next/ui-matrix.json`).

## Baseline Automated Suite (`work/baseline-results/result.json`)

- **Host**: Darwin `25.6.0` (`arm64`), Python `3.12.14`, Rust `1.88.0`
- **Summary**: `17 / 18` passed, `1` failed (`services`)

| Check | Status | Exit | Seconds | Notes |
|---|---|---:|---:|---|
| `qualify` | passed | `0` | `192.074` | fmt, clippy, release tests, oracle, 800-cell grid, 6 digests |
| `debug` | passed | `0` | `42.291` | `cargo test --workspace --locked` |
| `docs` | passed | `0` | `1.932` | `cargo doc --workspace --no-deps --locked` |
| `extended` | passed | `0` | `183.816` | Stateright, Turmoil, SQLite restart, differential, dynamic, mutations, acceptance |
| `services` | **failed** | `1` | `116.401` | `ModuleNotFoundError: No module named 'pgserver'` (later `work/live-partial.json` verified `axum_http_sqlite` raw=16/durable=8; PG/Redis blocked) |
| `axum-tests` | passed | `0` | `1.942` | `chronos-axum` release tests |
| `wasm` | passed | `0` | `63.044` | `tools/studio.py` |
| `studio-ui` | passed | `0` | `17.939` | `tools/browser_test.py` (1440 & 390 px) |
| `dashboard` | passed | `0` | `0.125` | `bench/report.py` |
| `dashboard-ui` | passed | `0` | `3.316` | `bench/report_test.py` (1440 & 390 px) |
| `vscode-routing` | passed | `0` | `0.129` | `node vscode/test.js` |
| `tlc` | passed | `0` | `2.488` | TLC 1.7.4 counter |
| `porcupine` | passed | `0` | `21.912` | Porcupine 1.1.0 (81 histories) |
| `pulse` | passed | `0` | `3.804` | Custom timer SDK example |
| `pressure` | passed | `0` | `2.704` | Timer microbenchmark |
| `seed-7392` | passed | `0` | `8.310` | Paired campaign |
| `seed-20261221` | passed | `0` | `6.229` | Paired campaign |
| `stress` | passed | `0` | `272.960` | 1M events + 1M campaign + matched durable controls |

## Offline Playwright UI Matrix (`work/next/ui-matrix.json`)

Executed offline using `work/venv/bin/python` on Chromium `161.0.8219.4` across all **5** CSS widths (`390`, `768`, `1024`, `1440`, `1920`).

- **Summary**: `10 / 10` passed, `0` failed, `0` console errors, `0` page errors, `0` horizontal overflow failures.
- **Accessibility & keyboard checks**: `lang="en"`, single `<h1>`, `0` unlabeled buttons, `0` unlabeled inputs, `Tab` focus movement confirmed on every page and width.

| Page | Width (px) | Cold Load (ms) | Nav `perf.now()` (ms) | Tabs Checked | Overflow | Unlabeled Controls | Focusable |
|---|---:|---:|---:|---|---|---:|---:|
| `Chronos-Studio.html` | `390` | `600.7` | `593` | `replay`, `lab`, `matrixTab` | `false` | `0` / `830` btns, `0` / `10` inputs | `42` |
| `Chronos-Studio.html` | `768` | `386.0` | `401` | `replay`, `lab`, `matrixTab` | `false` | `0` / `830` btns, `0` / `10` inputs | `42` |
| `Chronos-Studio.html` | `1024` | `433.8` | `441` | `replay`, `lab`, `matrixTab` | `false` | `0` / `830` btns, `0` / `10` inputs | `42` |
| `Chronos-Studio.html` | `1440` | `320.8` | `330` | `replay`, `lab`, `matrixTab` | `false` | `0` / `830` btns, `0` / `10` inputs | `42` |
| `Chronos-Studio.html` | `1920` | `306.8` | `334` | `replay`, `lab`, `matrixTab` | `false` | `0` / `830` btns, `0` / `10` inputs | `42` |
| `ChronosBench.html` | `390` | `165.3` | `232` | `tab0`, `tab1`, `tab2` | `false` | `0` / `4` btns, `0` / `2` inputs | `5` |
| `ChronosBench.html` | `768` | `39.3` | `81` | `tab0`, `tab1`, `tab2` | `false` | `0` / `4` btns, `0` / `2` inputs | `5` |
| `ChronosBench.html` | `1024` | `70.6` | `149` | `tab0`, `tab1`, `tab2` | `false` | `0` / `4` btns, `0` / `2` inputs | `5` |
| `ChronosBench.html` | `1440` | `114.3` | `135` | `tab0`, `tab1`, `tab2` | `false` | `0` / `4` btns, `0` / `2` inputs | `5` |
| `ChronosBench.html` | `1920` | `61.1` | `91` | `tab0`, `tab1`, `tab2` | `false` | `0` / `4` btns, `0` / `2` inputs | `5` |

## Pending / Blocked Verification Items

- **PostgreSQL & gRPC+Redis live tests**: blocked in baseline (`pgserver` missing) and `work/live-partial.json` (`postgres/initdb` and `redis-server` not found).
- **Docker runtime check**: daemon stopped at baseline inventory time (pending `@infra`).
- **VS Code Extension Host GUI test**: pending `@infra` (routing unit test `vscode/test.js` passed).
- **Independent external developer trials (10 devs)**: pending (`docs/EXTERNAL-VALIDATION-PACKET.md` ready; no external evaluations executed).
- **Multi-host fault injection**: blocked (single Mac host only).
- **Hosted Linux/macOS CI runs**: pending push to CI environment.
