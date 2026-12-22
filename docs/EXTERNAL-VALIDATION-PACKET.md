# External Developer Validation Packet (10 Independent Evaluations)

> [!NOTE]
> This packet is a template for collecting real, consented feedback from 10 independent developers. No external evaluations have been fabricated or executed as part of this local build.

## 5-Minute Onboarding Task

1. Open `Chronos-Studio.html` in a local browser (offline, no server required).
2. Press **Home**, click **Run branch**, verify the outcome changes from `violation → pass`, then click **Save regression** to download `chronos-branch.json`.
3. From an extracted Chronos directory with the built CLI (`./target/release/chronos`):
   ```sh
   ./target/release/chronos regress /path/to/chronos-branch.json
   ./target/release/chronos init /tmp/my-chronos.json
   ./target/release/chronos run /tmp/my-chronos.json --out /tmp/my-run || test $? -eq 1
   ./target/release/chronos minimize /tmp/my-run --out /tmp/my-min
   ./target/release/chronos replay /tmp/my-min --verify
   ```
4. Record whether each command succeeded on the first attempt and any confusing output or friction.

## Blind Reproduction Task
Provide only `examples/partition.json` and the CLI path. Ask the evaluator to:
1. Identify the minimal subset of faults causing the `at_most_once` violation.
2. Verify that switching to `durable` eliminates the violation.
3. Produce a portable regression bundle and verify it with `replay --verify`.

## Success Criteria
- >= 90% complete the onboarding task within 5 minutes without author assistance.
- >= 90% correctly identify the minimal 2-fault witness (`drop_ack` + `outage` / `partition` + `outage`).
- 0 unexplained replay divergences.

## Feedback Form (copy per evaluator)
- **Evaluator ID** (anonymized): `DEV-XX`
- **OS / Architecture / Browser**:
- **Onboarding time (minutes)**:
- **Completed without help?**: Yes / No
- **Most confusing error or UI label**:
- **Would you adopt Chronos for local model/retry testing?**: Yes / Maybe / No
- **Highest-value missing feature**:
- **Consent to include anonymized summary in release notes?**: Yes / No

## Release Ownership & Licensing Decisions (Unresolved)
- **Public license**: Not yet selected by the repository owner (no license file added automatically).
- **Security disclosure contact**: To be designated before public distribution.
- **Code signing / Apple notarization**: Local build is unsigned (`ad-hoc` or linker default); notarization requires an Apple Developer ID certificate.

## Compare replay on two machines

Use the same source archive on each machine. Build with
`cargo build --locked --release -p chronos-cli` and run
`python3 tools/replay_matrix.py record --label HOST --out HOST.json`.
Use a different label on each machine. Pass `--bin` if the build uses a
separate target directory. Bring both JSON receipts to either matching
source checkout and run `python3 tools/replay_matrix.py compare HOST-A.json HOST-B.json`.

The comparison requires six verified frozen replays, the branch control,
and two seeded campaigns with matching results at one, two, and four workers.
The GitHub Actions workflow runs the same comparison across its Linux and
macOS runners. Receipts include binary hashes and environment labels for
reproduction. They are self-reported records. Use them to assess replay
parity, and use the pilot above to assess independent adoption.
