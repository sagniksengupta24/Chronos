# Contributing

Read docs/RUNTIME.md and docs/REPLAY.md before changing observable behavior. Open one change per ticket. Include a failing test, explanation, code, verification commands and remaining limits. Version incompatible changes. Never silently replace old golden runs.

Run python3 tools/test_oracle.py and python3 tools/grid.py. Once Rust exists, run the formatting, lint and locked tests in docs/SPRINT-01.md. Keep generated runs and private inputs out of Git. Report host limitations honestly. A missing dependency is an incomplete check.

For a design change include the decision, alternatives, reason, new invariant, compatibility impact and a falsifiable revisit criterion in docs/adr. Before publishing, maintainers must select an explicit license. This kit does not select one for the author.
