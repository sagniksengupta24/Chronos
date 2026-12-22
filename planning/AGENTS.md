# Implementation instructions

Start with README.md, docs/SPRINT-01.md, docs/RUNTIME.md and docs/CHECKOUT.md. If assigned the first sprint, implement C01–C09 in dependency order. Inspect existing work before editing. Do not reset the worktree or publish remotely without instruction.

Keep the core synchronous and independent of system time, actual sockets and UI. Execute model transitions from the event queue. Keep the ledger monitor separate from the deduplication decision. Preserve scripted tie order. Never infer success from termination alone.

Treat examples/expected.json as an immutable comparison input during the Rust port. Do not call Python from the Rust engine, alter tests to fit an implementation, or special-case the demo. Use the hand-derived timing window for independent verification. A changed protocol requires a documented version decision and old fixture coverage.

After each ticket run its narrow tests. End with the full available gates and report files changed, actual results, missing checks and next dependency. Defer additional services, UI rewrites, language models and unrelated refactors until their milestone.
