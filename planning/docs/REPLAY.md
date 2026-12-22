# Evidence and replay protocol

## One immutable directory per attempt

| File | Content |
|---|---|
| scenario.json | Exact validated input, including policy, limits and ordered faults |
| choices.jsonl | Ordered resolved decisions. Empty for a fully scripted run |
| events.jsonl | One canonical transition record per executed event |
| manifest.json | Written last. Versions, counts, status, digests, parent and reason |
| environment.json | Optional OS, CPU, toolchain and timings outside deterministic comparison |
| report.html | Optional derived view. Never accepted as verification input |

Write temporary files in the same filesystem, flush and sync, then publish by rename to an unused output path. Refuse overwrite. Preserve incomplete data under a diagnostic name if useful. Treat missing manifest, count mismatch and truncated records as invalid. Do not treat a partial trace as a pass.

## Canonical encoding v1

Use UTF-8 without BOM, compact JSON, LF after every object including the last, no floats, sorted object keys recursively by UTF-8 bytes, preserved array order. Escape quotation marks, backslashes and control characters per pinned serde_json output. No Unicode normalization. All wire u64 fields are decimal strings without sign or leading zeros except zero itself. Use BigInt in the viewer when needed. The Python teaching projection uses ordinary small integers and is not this wire format.

Digest each canonical file using BLAKE3 over its complete bytes. State digests cover the canonical world excluding run metadata and the trace sink. Record the manifest version, engine semantics ID, source revision, model ID and revision, scenario digest, toolchain, dependency lock digest, resolved choices digest, event digest, event count, final state digest, verdict and primary failure signature. Include the original input digest on reductions. Digests detect accidental changes against a trusted reference. They do not establish authorship.

An event contains index, id, parent or null, due_ms, actor, incarnation, kind, input, fault ID or null, outcome, ordered effects, pre/post world digests, state projection and failed checks. Parent links describe scheduling. Also record last writer IDs for state read by a decision, such as the crash that incremented an epoch. A parent chain alone cannot explain a missing acknowledgement.

## Verification modes

- Inspect validates structure and digests without running user code.
- Replay re-executes a registered trusted model. Validate semantic versions and model identity. Consume recorded choices in order, checking decision site, ordinal and range. Reject missing and extra choices. Compare each event immediately. On first divergence show index, path, expected and actual values. Require equal final verdict, count and state.
- Compare aligns related runs by logical request, attempt, event kind and occurrence. Show added or absent rows explicitly. A new model revision is a comparison, never strict replay of the original.
- Seek initially projects recorded rows. Later restore a full snapshot every 1,000 executed events and replay forward. Include world, queue, next ID, choices cursor and checks. Validate snapshot against its anchor digest, fall back to replay from origin on cache corruption.

A repeat of a recorded violation is successful verification of a failing run. Distinguish these two facts in every report. Unknown semantics versions may be inspected as metadata only. Provide an explicit migration tool if a future version must rewrite evidence.
