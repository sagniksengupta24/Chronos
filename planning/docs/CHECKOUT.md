# Reference incident • one order, two debits

All money is synthetic integer units. A client submits order-42 for 700 units. One worker owns a durable ledger. In the broken model the worker remembers processed keys in RAM. In the fixed model the key and ledger entry share one atomic durable transaction. A separate durable key written after the debit would leave the same crash window.

| Virtual ms | Event | Volatile policy | Durable policy |
|---:|---|---|---|
| 0 | submit | Request 1 and timeout scheduled | Same |
| 10 | receive | Commit 700, remember key in memory | Commit 700 and key together |
| 12 | crash | Key disappears, ledger remains | Key and ledger survive |
| 15 | flush | Old incarnation cannot send reply | Same |
| 25 | restart | Worker has no record of key in memory | Worker reads committed key |
| 40 | timeout | Retry with original request ID | Same |
| 50 | receive | Second debit. Stop immediately | Suppress duplicate and arrange reply |
| 55 | flush | Stopped | Send reply |
| 60 | ack | Stopped | Client confirms |
| 80 | timeout | Stopped | Ignore stale client timeout, drain and pass |

The crash cancels a pending local reply. An acknowledgement already sent at 15 ms would survive the crash. Move the outage to 16–25 ms to test the difference. Client retries at most twice, every 40 ms. Requests travel for 10 ms, replies for 5 ms, and local reply preparation takes 5 ms.

Check debit count independently from the worker's seen flag by reading committed ledger effects. Safety requires count per request at most one. Completion requires exactly one debit and client confirmation when the queue drains. A worker that always rejects requests cannot pass.

## Fixture format

[retry.json](../examples/retry.json) is the complete v1 teaching scenario. Require exactly the supplied keys, schema and model IDs. Policy is volatile or durable. Request and fault IDs are unique within their respective domains and match [a-zA-Z0-9_-]{1,64}. Amount is an integer 1–1,000,000,000. Horizon is 1–86,400,000 ms. Event budget is 1–1,000,000. At most 256 faults. The checkout fixture supports outage with 0 ≤ start < end ≤ horizon, or drop_ack with attempt 1–3. Reject unknown fields and duplicate JSON object keys before decoding. Do not treat booleans as integers.

The Python oracle is deliberately small. It represents one order using a counter and a flag, with no generic runtime or input hardening. Use it only for trusted examples. The Rust model must use an independent ledger monitor and validate inputs before allocating the event queue.

## Second model

Implement a queue consumer with visibility timeout. Publish one job, append its output, crash before acknowledging it, then redeliver. Broken control appends twice. Fixed control uses a durable output keyed by job ID. Require one output and final queue acknowledgement. The SDK is incomplete if this requires changing the scheduler.
