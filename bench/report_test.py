from playwright.sync_api import sync_playwright
from pathlib import Path
import os
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    for width in (360,390,768,1024,1280,1440,1920):
        p=b.new_page(viewport={'width':width,'height':960},offline=True)
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.goto((Path(__file__).resolve().parents[1]/'ChronosBench.html').as_uri())
        assert '495,306' in p.locator('#bars').inner_text()
        p.locator('#seek').press('End')
        assert '1041' in p.locator('#seed').inner_text()
        p.locator('#all').click()
        for i in range(3):
            p.locator('#tab'+str(i)).click()
            if i==1:
                p.locator('#case').select_option('paxos-slot-bad')
                assert p.locator('#steps li').count()>2
            assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
        assert '81 matched' in p.locator('#comparison').inner_text()
        assert not errors,errors
        print('ChronosBench offline',width,'OK')
        p.close()
    b.close()
