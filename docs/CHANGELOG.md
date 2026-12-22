# Changelog

All notable changes to Chronos are documented in this file.

> [!NOTE]
> The internal Cargo package version remains `0.3.0` to preserve strict `chronos.bundle/2` replay compatibility with frozen `validation/demo/*` manifests.

## `0.5.0-rc.1` (In Progress — Swarm Release Candidate)

### Added (Docs & Product Verification)
- Complete 14-document suite in `docs/`: `ARCHITECTURE.md`, `INSTALLATION.md`, `QUICKSTART.md`, `API-REFERENCE.md`, `SDK-GUIDE.md`, `BENCHMARK-METHODOLOGY.md`, `FORMAL-VERIFICATION.md`, `CORRECTNESS-REPORT.md`, `PERFORMANCE-REPORT.md`, `HOLDOUT-REPORT.md`, `INCIDENT-REPRODUCTIONS.md`, `COMPETITOR-COMPARISON.md`, `TEST-REPORT.md`, `CHANGELOG.md`.
- Offline Playwright Chromium UI matrix (`work/next/ui-matrix.json`) verifying `Chronos-Studio.html` and `ChronosBench.html` across all 5 widths (`390`, `768`, `1024`, `1440`, `1920` CSS px): `10/10` passed, `0` console/page errors, `0` overflow failures, `0` unlabeled buttons/inputs, keyboard `Tab` focus movement verified.

### In Progress (Other Swarm Branches)
- `@runtime`: `chronos doctor`, `chronos explain`, and `chronos benchmark` CLI subcommands + streaming/manifest-rejection tests.
- `@formal`: `bench/holdout_v2.py` (≥1,000 deduplicated programs) and `bench/protocols_v2.py` expanded Raft/Paxos/2PC/Lease pairs.
- `@apps`: `integrations/sdk_node.js`, `integrations/reference_apps.py` (10 local reference workloads), and `bench/incident_runner.py`.
- `@infra`: Homebrew PostgreSQL 16 + Redis strict `tools/services.py`, Docker build/run + `docker-compose.yml`, and isolated VS Code Extension Host test.

## `0.4.0-rc.1` (macOS `arm64` Verified Release Candidate)

- Verified native macOS `arm64` baseline & candidate builds (`17/18` `mac_checks.py` passed; `services` blocked on missing `postgres`/`redis-server`, with `axum_http_sqlite` verified live at `raw=16` / `durable=8` in `work/live-partial.json`).
- Added runtime benchmark (`work/bench-runtime.json`): `6.6 ms` median single-scenario `check`, `38,889.9` median runs/s across 4 workers with invariant SHA-256 campaign digest.
- Added sealed 240-program holdout evaluation (`work/holdout-dpor.json`, `work/holdout-bfs.json`): TP=`120`, TN=`120`, FP=`0`, FN=`0`, inconclusive=`0`.
- Added 25-incident primary-reference catalog (`bench/incidents.json`) and external developer validation packet (`docs/EXTERNAL-VALIDATION-PACKET.md`).
- Clean-room ZIP verification passed (`250/250` `SHA256SUMS` in a path with spaces).
- Scored `74 / 100` on frozen 100-point rubric (`deliverables/SCORECARD.md`), honestly reflecting remaining external/hardware blockers.

## `0.3.0` (Frozen Reference Baseline)

- Copy-on-write checkpoints (`checkpoint/1`), `snapshot`/`resume`, streaming million-event execution, and deterministic parallel campaigns (`chronos test`).
- Dynamic partial order reduction (`--dpor`), single-register linearizability checker (`history`), temporal auditor (`audit`), and four bounded consensus protocol pairs (`examples/consensus/`).
- Offline `Chronos-Studio.html` (WASM) and `ChronosBench.html` dashboards, VS Code extension (`chronos-replay-0.3.0.vsix`), and Dockerfile.
- Matched external comparisons against Stateright `0.30.2`, TLC `1.7.4`, Porcupine `1.1.0`, and Turmoil `0.6.6`.
