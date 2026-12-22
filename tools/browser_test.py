"""Optional. Install Playwright and Chromium or pass CHROMIUM=/path/to/chromium."""

from pathlib import Path
from playwright.sync_api import sync_playwright
import os, json, subprocess

url = (Path(__file__).resolve().parents[1] / "Chronos-Studio.html").as_uri()
with sync_playwright() as pw:
    b = pw.chromium.launch(
        executable_path=os.getenv("CHROMIUM"), args=["--disable-dev-shm-usage"]
    )
    for width in [360,390,768,1024,1280,1440,1920]:
        p = b.new_page(viewport={"width": width, "height": 1000}, offline=True)
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.set_default_timeout(3000)
        p.goto(url, timeout=30000)
        print(
            width,
            "navigation ms",
            p.evaluate("Math.round(performance.now())"),
            flush=True,
        )
        txt = lambda s: p.locator("#" + s).inner_text()
        click = lambda s: p.locator("#" + s).click()
        assert txt("mode").upper() == "LOCAL ENGINE", txt("mode")
        assert "1,400" in txt("bad") and "700" in txt("good")
        if os.getenv("CAPTURE"):
            p.screenshot(path="/tmp/view%d.png" % width)
        p.keyboard.press("Home")
        click("fork")
        assert "violation → pass" in txt("branches"), txt("branches")
        with p.expect_download() as saved:
            p.get_by_text("Save regression", exact=True).click()
        artifact = saved.value.path()
        assert json.loads(artifact.read_text()) == json.loads(
            Path("validation/branch.json").read_text()
        )
        exe = (
            Path(os.getenv("CARGO_TARGET_DIR", "target")).resolve()
            / "release"
            / "chronos"
        )
        if exe.exists():
            subprocess.run([exe, "regress", artifact], check=True)
        assert p.locator("#network button").count() == 2
        p.locator("#causality summary").click()
        assert "client 1" in txt("clockVector")
        p.get_by_text("Pin branch", exact=True).click()
        p.locator("#shelf button").first.click()
        assert "violation → pass" in txt("branches")
        p.locator("#shelf button").last.click()
        assert p.locator("#shelf button").count() == 0
        click("jump")
        assert "total" in txt("differences")
        for tab in ("replay", "lab", "matrixTab"):
            click(tab)
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth"), tab
        assert p.locator(".fail").count() == 50
        p.locator(".fail").first.click()
        assert "VIOLATION" in txt("bad")
        click("right")
        p.keyboard.press("End")
        assert "PASS" in txt("good")
        click("reset")
        click("loss")
        p.locator("#params button.dark").click()
        click("shrink")
        assert "2 → 1" in txt("msg")
        click("reset")
        p.locator("#duration").fill("0")
        p.locator("#params button.dark").click()
        assert "PASS" in txt("bad")
        p.locator("#model").select_option("1")
        assert txt("clock") == "38 ms"
        click("left")
        click("prev")
        click("next")
        click("jump")
        assert "2 outputs" in txt("bad")
        assert not errors, errors
        print(width, "offline replay, controls, sweep and simulation OK")
        if width == 1440:
            print("Checking event parity for all embedded schedules")
            assert p.evaluate("""() => {
            for(let j=0;j<2;j++){
              const a=api.simulate(j,12,13,j?1:700,0,0,0);
              const obj=JSON.parse(new TextDecoder().decode(new Uint8Array(api.memory.buffer,a,api.output_size())));
              if(JSON.stringify(obj)!==JSON.stringify(dataset.pairs[j]))return false;
            }
            return dataset.grid[0].rows.every((r,k)=>{
              const a=api.simulate(0,r.start,r.duration,700,0,0,0);
              const obj=JSON.parse(new TextDecoder().decode(new Uint8Array(api.memory.buffer,a,api.output_size())));
              return [obj.left,obj.right].every((t,j)=>t.status===dataset.grid[j].rows[k].status&&t.reason===dataset.grid[j].rows[k].reason&&t.events.length===dataset.grid[j].rows[k].events&&t.events.at(-1).input.ms===dataset.grid[j].rows[k].last);
            })}""")
        p.close()
    b.close()
