# Chronos Local Service Adapter Quickstart

Use `integrations/adapter.py` to test externally authored local services under deterministic Chronos delivery schedules.

## Safety Rules
- Always use ephemeral loopback ports (`127.0.0.1:0`) and fresh temporary directories.
- Never connect to existing user databases or production services.
- Keep secrets out of command lines and logs (use private `0600` config/password files).

## Binary Discovery (macOS & Linux)
`integrations/live.py` lazily imports optional Linux binary wheels (`pgserver`, `redislite`) and automatically checks:
1. `CHRONOS_PG_BIN` / `CHRONOS_REDIS_BIN`
2. `pg_config --bindir` and `PATH`
3. Homebrew prefixes (`/opt/homebrew/opt/postgresql*/bin`, `/opt/homebrew/opt/redis/bin`, `/usr/local/opt/...`)
4. Optional `pgserver` / `redislite` packages

If a required database binary is missing, `live.py` exits with code `2` and reports it under `blocked`. Use `--allow-partial` only for diagnostic runs; partial runs never satisfy the full service gate.

## Contract
Subclass `LocalAdapter` and implement:
- `put(request_id: int)` — execute one logical request with an explicit ID.
- `count(request_id: Optional[int] = None) -> int` — independently observe persisted rows (total count, or count for a specific key to support wrong-key controls).

Call `adapter.run_batches(batches, mode, expected)` to replay Chronos delivery waves and verify both expected duplicates/idempotency and wrong-key isolation (`wrong_key_count == 0`).

## Example
```python
from pathlib import Path
import tempfile
from integrations.adapter import SQLiteAdapter

with tempfile.TemporaryDirectory() as d:
    batches = [list(range(1, 9)), list(range(1, 9))]
    raw = SQLiteAdapter(Path(d) / "raw.db", durable=False).run_batches(batches, "raw", expected=16)
    dur = SQLiteAdapter(Path(d) / "dur.db", durable=True).run_batches(batches, "durable", expected=8)
    assert raw.controls_ok and dur.controls_ok
```
