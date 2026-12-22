# ChronosBench reproduction

Run from the repository root. Build the CLI and run the base and extended gates first. Use Python without optimization so assertion checks execute.

```sh
python3 tools/qualify.py
python3 tools/extended.py
python3 tools/stress.py
python3 bench/report.py
python3 bench/report_test.py
```

The browser tests use Playwright with Chromium. Install them as described in the root README. Set CHROMIUM to a compatible local executable if needed. The stress script checks the million-event chain, the ordered volatile batch digests and both matched control campaigns. CHRONOS_JOBS sets parallelism between 1 and 16 for this test.

### Independent comparisons

The extended gate includes Stateright and Turmoil. For TLC, download [tla2tools.jar v1.7.4](https://github.com/tlaplus/tlaplus/releases/download/v1.7.4/tla2tools.jar) separately. The Python comparison checks the archive digest before starting Java. The release run used Java 21. The second command requires the Go programming language toolchain and its module cache or network access.

```sh
python3 bench/tlc/run.py /path/to/tla2tools.jar
(cd bench/porcupine && go run . ../../target/release/chronos)
```

Use your actual target directory if CARGO_TARGET_DIR is set. The comparison results are in validation/tlc.json and validation/porcupine.json. The code under bench/protocols.py regenerates the eight consensus examples. Each model has a specific assertion and explicit bounds. No claim extends to a production implementation of the protocol.

The mutation generator omits actions, swaps neighboring steps, removes entries and changes integer constants. It labels every emitted program using the independent Python interpreter before comparing with the Rust result. Some changes are equivalent for the property. The larger Paxos example is excluded from exhaustive Python enumeration. Keep these examples separate from any external holdout evaluation.
