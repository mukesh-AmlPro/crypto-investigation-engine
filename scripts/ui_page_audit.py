"""Dashboard page audit (S12.6): visits every page at desktop and mobile width and reports page errors,
console errors and horizontal overflow. Run against a LOCAL development server with a local test account:

    AMLPRO_AUDIT_EMAIL=... AMLPRO_AUDIT_PASSWORD=... python scripts/ui_page_audit.py [base_url]

Needs Playwright (pip install playwright && playwright install chromium). Never point it at production with real credentials.
"""
import os
import sys
import asyncio
import json
from playwright.async_api import async_playwright
BASE = (sys.argv[1] if len(sys.argv) > 1 else 'http://127.0.0.1:8811').rstrip('/')
EMAIL = os.environ['AMLPRO_AUDIT_EMAIL']
PASSWORD = os.environ['AMLPRO_AUDIT_PASSWORD']


async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch()
        results = {}
        for label, vp in (("desktop", {"width":1366,"height":900}), ("mobile", {"width":390,"height":844})):
            pg = await b.new_page(viewport=vp)
            errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
            pg.on("console", lambda m: errs.append("console:"+m.text[:150]) if m.type=="error" else None)
            await pg.goto(BASE+"/dashboard/")
            await pg.evaluate("""async([email, password])=>{await fetch('/api/v1/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({email, password})})}""", [EMAIL, PASSWORD])
            await pg.goto(BASE+"/dashboard/?r=9#overview"); await pg.wait_for_timeout(2500)
            pages = await pg.evaluate("[...document.querySelectorAll('section.page')].map(s=>s.dataset.page)")
            for name in pages:
                errs.clear()
                await pg.evaluate(f"location.hash='#{name}'"); await pg.wait_for_timeout(900)
                info = await pg.evaluate("""()=>{const sec=document.querySelector('section.page[data-page="'+location.hash.slice(1)+'"]');
                  const vw=document.documentElement.clientWidth; const wide=[];
                  if(sec&&sec.offsetParent!==null){ for(const el of sec.querySelectorAll('*')){const r=el.getBoundingClientRect(); if(r.width>0&&r.right>vw+2&&!el.closest('.tablewrap')&&getComputedStyle(el).position!=='fixed'){wide.push((el.tagName+'.'+(el.className||'')+'#'+(el.id||'')).slice(0,60)); if(wide.length>3)break;}}}
                  return {visible: !!sec && sec.offsetParent!==null, docOverflow: document.documentElement.scrollWidth>vw+2, wide, h: sec?sec.innerText.slice(0,40):''}}""")
                results.setdefault(name, {})[label] = {**info, "errors": list(errs)}
            await pg.close()
        await b.close()
        bad = {k:v for k,v in results.items() if any(x["errors"] or x["docOverflow"] or x["wide"] or not x["visible"] for x in v.values())}
        print(len(results), "pages;", len(bad), "with issues")
        print(json.dumps(bad, indent=1)[:6000])
asyncio.run(main())
