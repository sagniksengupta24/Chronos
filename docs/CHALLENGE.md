# Candidate-bound independent challenge procedure

This is a commit/reveal protocol, not a claim of an independently executed evaluation. It binds the exact source tree, candidate binary, generator contract and requested number of cases. The evaluator must be independent and must record/share the public commitment before revealing its private seed and nonce. The candidate digest must be public before new data is generated. Local timestamps are not trusted attestations.

1. Candidate owner builds in a clean tree and runs:

       python3 tools/sealed_eval.py pin ../candidate.json --each 1000

2. Independent evaluator keeps the private reveal outside the candidate worktree. On the evaluator's workstation using the same protocol script:

       python3 tools/sealed_eval.py commit ../candidate.json ../commitment.json ../private-reveal.json

   Publish the commitment to the independent evaluator's trusted channel; retain the private reveal until ready. Do not generate multiple seeds then select a favorable result.

3. Evaluate exactly the pinned binary and unchanged tree:

       python3 tools/sealed_eval.py evaluate ../candidate.json ../commitment.json ../private-reveal.json ../challenge-results

4. Verify raw cases, generated corpus, oracle labels, original and renamed witnesses, BFS cross-checks and artifact identity:

       python3 tools/sealed_eval.py verify ../challenge-results

The evaluator should publish the original commitment timestamp from their trusted channel, candidate digest, revealed data and results, including failures. The script deliberately never sets independent_evaluator_verified=true; independent provenance is a human/organizational gate. The source tree must match the candidate pin including generated HTML and SHA256SUMS; rebuilding on another platform may result in a different candidate binary and requires a separate pin. The self-executed gate uses a fresh random seed, tests commitment tampering and verifies actual results; it does not earn independent-evaluator credit.
