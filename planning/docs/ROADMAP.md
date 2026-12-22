# Delivery roadmap

Planning assumption is one developer spending 15–20 focused hours per week on a Mac. Allow 16 weeks plus 2–4 weeks contingency for the first public beta. A developer new to Rust should budget additional learning time. Milestones depend on evidence, not dates.

| Weeks | Milestone | Exit criterion |
|---|---|---|
| 1–2 | M1 • Rust checkout slice | Four projections, seven equivalent tests, grid matches |
| 3–4 | M2 • General runtime | Epoch, storage, message and fault semantics pass boundary tests |
| 5–6 | M3 • Evidence | Inspect and strict replay detect changed, absent and extra records |
| 7–8 | M4 • Search and shrinking | Reproducible candidate generation, bounded reduction and same-signature controls |
| 9–10 | M5 • Second service | Queue worker model with no scheduler edits, adapter experiment and design decision |
| 11–12 | M6 • Studio | Real traces, timeline, causal details, fix comparison, keyboard and offline tests |
| 13–14 | M7 • Qualification | Two-platform parity, performance data and independent model review |
| 15–16 | M8 • Public beta | Clean checkout demo, versioned artifacts, five user trials, limitations and release notes |

## Resources and cuts

Use a laptop and local files. The first two milestones need no paid service. Later CI runner time depends on account limits. Keep fixture data in Git and generated runs outside Git. Set a local evidence retention budget before large sweeps. Do not delete user runs automatically.

If behind, remove random fault generation before deterministic enumeration, then optional snapshot acceleration and the React port. Protect checks, regression controls, replay integrity, one second model and the documented operating boundary. If cross-platform equality fails, narrow the release claim to measured hosts and name the failing configuration.

## Release demonstration

- 0–15 s • show the single request and the rule.
- 15–35 s • crash between debit and reply. Highlight the second debit at 50 ms.
- 35–55 s • remove the irrelevant fault, verify the smaller witness.
- 55–75 s • switch to the durable design. Observe one confirmed debit.
- 75–90 s • show the automated regression, the 800-run matrix and its limits.

## Beyond beta

First investigate richer adapters and selective checkpoints. Next consider systematic exploration of alternative tie orders under a distinct semantics version. Add optional local language explanations only after each statement can link to recorded evidence. Remote multi-user hosting, physical machine replay and distributed workers require separate designs.
