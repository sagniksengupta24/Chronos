"""Build the public guide from the README, recorded examples and static assets."""

import argparse
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGES = ROOT / "docs/pages"


def results():
    matched = json.loads((ROOT / "validation/matched.json").read_text())
    baseline = json.loads((ROOT / "validation/million/campaign.json").read_text())
    rows = []
    for label, data in [
        ("In memory · 3 attempts", dict(baseline, **{"pass": baseline["passed"], "violation": baseline["violations"]})),
        ("Durable · 3 attempts", matched["durable"]),
        ("Durable · 4 attempts", matched["durable_v2"]),
    ]:
        counts = [data["pass"], data["violation"], data["inconclusive"]]
        if sum(counts) != 1_000_000:
            raise ValueError("Expected one million matched plans")
        bars = "".join(f'<i style="width:{n / 10000}%"></i>' for n in counts)
        totals = " · ".join(f"{n:,} {name}" for n, name in zip(
            counts, ["confirmed", "duplicate", "unconfirmed"]
        ) if n)
        rows.append(f'<div class="result"><strong>{label}</strong>'
                    f'<div class="bar" aria-hidden="true">{bars}</div>{totals}</div>')
    return "".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    dest = parser.parse_args().out.resolve()
    guide = (ROOT / "README.md").read_text().split("## Make the failure a regression", 1)[1]
    commands = re.search(r"```sh\n(.*?)\n```", guide, re.S).group(1)
    page = (PAGES / "index.html").read_text()
    page = page.replace("<!-- COMMANDS -->", html.escape(commands))
    page = page.replace("<!-- RESULTS -->", results())
    traces = []
    for variant in ("bad", "fixed"):
        events = ROOT / f"validation/demo/checkout-{variant}/events.jsonl"
        rows = [json.loads(line) for line in events.read_text().splitlines()]
        traces.append([[row["input"]["ms"], row["state"]["debits"]] for row in rows])
    script = (PAGES / "site.js").read_text().replace("/* TRACE */[]", json.dumps(traces))
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "index.html").write_text(page)
    (dest / "site.js").write_text(script)
    (dest / ".nojekyll").touch()
    shutil.copyfile(ROOT / "docs/media/chronos-studio.png", dest / "chronos-studio.png")
    for asset in [PAGES / "site.css", ROOT / "Chronos-Studio.html", ROOT / "ChronosBench.html"]:
        shutil.copyfile(asset, dest / asset.name)


if __name__ == "__main__":
    main()
