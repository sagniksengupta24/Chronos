# Verification plan

## Test matrix

| Layer | Cases | Required result |
|---|---|---|
| Ordering | Equal deadlines, nested zero-delay scheduling, later-enqueued earlier deadline | Stable increasing key order, no backwards time |
| Input | Duplicate keys, excessive payload, invalid interval, unknown kind, malformed ID | Reject before dispatch |
| Limits | Event budget, queue cap, horizon, time overflow | Explicit incomplete or error result, never false pass |
| Restart | Before receive, after commit, exactly at flush, after flush | Only the defined vulnerability window yields a duplicate |
| Network | Loss, delay, duplicate, directed cut, heal boundary | Arrival and epoch semantics match runtime rules |
| Storage | Reject invalid mixed effect batch, crash after commit | No partial commit, committed data retained |
| Checks | Wrong ID, unrelated violation, worker rejects everything | Wrong signature rejected, no vacuous pass |
| Replay | Changed line, removed tail, wrong choice, stale snapshot, extra draw | Exact mismatch or invalid evidence |
| Reduction | Irrelevant fault, different failure, budget exhaustion | Same signature or explicit partial outcome |
| Viewer | Keyboard navigation, phone layout, offline mode, long labels | Focus preserved, no external downloads or overflow |

## Pull request gates

Run formatting, clippy with warnings denied, locked workspace tests, Python fixture tests and the analytic grid. Run 100 repeats with randomized host conditions outside the kernel. Generate identical comparison artifacts on a Linux x86-64 and Mac ARM64 runner. Confirm actual architecture on each host. Compare canonical bytes and artifact digests, excluding machine metadata. If the Mac runner is unavailable record the gate as pending. Never silently skip it.

Nightly run larger grids, model property tests and benchmarks against a recorded baseline. Archive seed, input, toolchain, outputs and first divergence on failure. Pin third-party CI actions by reviewed revision and grant read-only repository access by default.

## Independent checks

Generate small event sets and compare heap output to a naive sorted-vector oracle. Test a deliberately swapped tie-breaker, missing epoch check and lost durable key. Verify that each mutation fails the intended test. Use independent ledger observations for the monitor. Avoid updating expected outputs in the same step as detecting a failure without explaining the behavioral change.
