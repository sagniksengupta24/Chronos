# Security and data boundaries

CHRONOS 0.1 is a local tool for trusted, compiled test models and synthetic data. Rust model code has the host process permissions. The runtime is not an isolation boundary. Do not execute contributed models automatically from imported traces. Inspect data separately from replay. Exclude production accounts, payment credentials and personal records from examples.

For the reader, start with 1 MiB for scenario input, 1 MiB per event line, 256 MiB per trace and 64 levels of JSON nesting. Enforce limits while reading. Reject duplicate fields and unexpected versions. Restrict file reads to known regular files under the chosen run directory. Reject symlinks, path traversal and unexpected overwrites. Prefer a directory over archive import.

For the writer, abort on short writes and disk exhaustion. Never publish a completed manifest on failure. Use a fresh output directory. Preserve original artifacts when redacting. Derived reports should expose only allowlisted fields and have a separate digest.

For Studio, use text nodes, a restrictive content policy and no remote resources. Escape embedded JSON for HTML script context. Never interpret trace data as code. Include an offline test and a hostile-label rendering test before allowing imports.

Before public release set a private disclosure channel and define supported versions. Treat the lack of an isolation mechanism as an explicit scope limitation. External adapters require a separate threat review.
