"""Build the public Pages site from the README and allowlisted static assets."""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PAGES = "https://sagniksengupta24.github.io/Chronos/"
REPO = "https://github.com/sagniksengupta24/Chronos"


def render_markdown(markdown: str) -> str:
    return subprocess.run(
        ["gh", "api", "--method", "POST", "markdown", "--input", "-"],
        input=json.dumps({"text": markdown, "mode": "gfm", "context": "sagniksengupta24/Chronos"}),
        check=True,
        capture_output=True,
        text=True,
        timeout=45,
    ).stdout


def local_links(markup: str) -> str:
    def rewrite(match: re.Match[str]) -> str:
        link = match[1]
        if link.startswith(PAGES):
            link = "./" + link[len(PAGES):]
        elif not urlsplit(link).scheme and not link.startswith(("#", "//")):
            path = ROOT / link
            if not path.is_file():
                raise ValueError(f"README reference is missing: {link}")
            link = f"{REPO}/blob/main/{link}"
        return f'href="{link}"'

    return re.sub(r'href="([^"]+)"', rewrite, markup)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    dest = args.out.resolve()
    if dest.exists():
        parser.error("use a new output directory")

    readme = (ROOT / "README.md").read_text()
    intro, body = readme.split("\n## Try it in one minute", 1)
    lines = [line for line in intro.splitlines() if line]
    headline = lines[1].removeprefix("**").removesuffix("**")
    title = " ".join(f"<span>{html.escape(sentence)}</span>" for sentence in re.split(r"(?<=\.)\s+", headline))
    copy = html.escape(lines[2])
    content = local_links(render_markdown("## Try it in one minute" + body))
    sections = {
        "Try it in one minute": "try-it-in-one-minute",
        "Make the failure a regression": "make-the-failure-a-regression",
        "Choose a workflow": "choose-a-workflow",
        "What has been verified": "what-has-been-verified",
    }
    for heading, anchor in sections.items():
        content, count = re.subn(
            rf"<h2(?: [^>]*)?>(?:<a [^>]*></a>)?{re.escape(heading)}</h2>",
            f'<h2 id="{anchor}">{heading}</h2>', content,
        )
        if count != 1:
            raise ValueError(f"missing or repeated heading {heading}")
    links = "".join(f'<a href="#{anchor}">{heading}</a>' for heading, anchor in sections.items())

    page = f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Chronos | Deterministic testing for distributed systems</title>
<meta name="description" content="Find, shrink, and replay failures in distributed service models with Chronos.">
<link rel="stylesheet" href="./site.css">
<a class="skip" href="#guide">Skip to the guide</a>
<header>
  <nav class="shell" aria-label="Main navigation">
    <a class="brand" href="./"><span class="mark" aria-hidden="true"></span>Chronos</a>
    <div class="navlinks"><a href="./Chronos-Studio.html">Studio</a>
      <a href="./ChronosBench.html">Benchmarks</a><a href="#guide">Guide</a></div>
  </nav>
</header>
<main>
  <section class="hero" aria-labelledby="headline">
    <div class="shell">
      <div>
        <p class="release">Version 0.9.0-rc.1</p>
        <h1 id="headline">{title}</h1>
        <p>{copy}</p>
        <div class="buttons">
          <a class="button primary" href="./Chronos-Studio.html">Open Chronos Studio</a>
          <a class="button" href="./ChronosBench.html">Explore benchmarks</a>
        </div>
      </div>
      <figure>
        <a href="./Chronos-Studio.html"><img src="./chronos-studio.png" width="1440" height="850"
          alt="Chronos Studio replay shows two debits for the in-memory policy and one for the durable policy."></a>
        <figcaption>A checkout retry after a worker restart, viewed in Chronos Studio.</figcaption>
      </figure>
    </div>
  </section>
  <div class="guide shell" id="guide">
    <article aria-label="Chronos guide">{content}</article>
    <aside aria-labelledby="contents">
      <h2 id="contents">On this page</h2>
      {links}
      <p>Studio and Benchmarks run in the browser. Source and engineering documents require repository access.</p>
    </aside>
  </div>
</main>
<footer><div class="shell"><span>Chronos · 0.9.0-rc.1</span><a href="{REPO}">GitHub repository</a></div></footer>
</html>
"""
    dest.mkdir(parents=True)
    (dest / "index.html").write_text(page)
    (dest / ".nojekyll").touch()
    assets = {
        "docs/pages/site.css": "site.css",
        "docs/media/chronos-studio.png": "chronos-studio.png",
        "Chronos-Studio.html": "Chronos-Studio.html",
        "ChronosBench.html": "ChronosBench.html",
    }
    for source, target in assets.items():
        shutil.copyfile(ROOT / source, dest / target)


if __name__ == "__main__":
    main()
