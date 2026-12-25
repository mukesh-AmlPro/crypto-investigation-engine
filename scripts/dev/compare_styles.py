"""Do the stylesheets of this branch look the same as those of another one? (roadmap S12.18.04)

  python scripts/dev/compare_styles.py --base train/next12 --url http://127.0.0.1:8000 /plans /dashboard/#wallet

Each page is loaded once from a server that you started yourself; then only its stylesheets are exchanged: base, branch, base, branch. The computed
colours of every element, also ::before and ::after, and every pixel of the whole page are compared. A difference counts when both readings of the base
agree, both readings of the branch agree, and the two are not the same; a difference in pixels without one in the styles has to come back three times. What changes by itself (a clock, a list that is still loading, rounding of the
graphics) is counted apart as "unsteady", so that it is seen and not mistaken for either result. Needs Playwright, Pillow and Chrome; it is a tool for
developers and no part of CI.
"""
import argparse
import io
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
SWAP = """async side => { await Promise.all([...document.querySelectorAll('link[rel="stylesheet"]')].map(old => new Promise(done => {
  const url = new URL(old.href); url.search = '?side=' + side; const next = old.cloneNode(); next.href = url; next.onload = next.onerror = () => { old.remove(); done(); }; old.after(next); })));
  await document.fonts.ready; await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))); }"""
# until nothing in the page has changed for two seconds (at most 20); then its timers are stopped, so that all readings see the same page
QUIET = """() => new Promise(done => { const start = performance.now(); let last = start; const seen = new MutationObserver(() => { last = performance.now(); }); seen.observe(document.body, {childList: true, subtree: true, attributes: true, characterData: true});
  const look = setInterval(() => { const now = performance.now(); if (now - last < 2000 && now - start < 20000) return; seen.disconnect(); const top = setTimeout(() => {}, 0); for (let i = 0; i <= top; i++) { clearTimeout(i); clearInterval(i); } done(); }, 100); })"""
COLOURS = """() => { const props = ['color','background-color','background-image','border-top-color','border-right-color','border-bottom-color','border-left-color','outline-color','box-shadow','text-shadow','fill','stroke',
  'text-decoration-color','caret-color','column-rule-color','accent-color','filter','border-image-source','mask-image','scrollbar-color'];
  return [...document.querySelectorAll('body, body *')].flatMap(el => [null, '::before', '::after', '::placeholder'].map(part => { const s = getComputedStyle(el, part); return props.map(p => s.getPropertyValue(p)).join('|'); })); }"""


def main() -> int:
    from PIL import Image, ImageChops
    from playwright.sync_api import sync_playwright
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", required=True), parser.add_argument("--url", required=True), parser.add_argument("--chrome", default="/usr/bin/google-chrome")
    parser.add_argument("--widths", default="1280,390"), parser.add_argument("--themes", default="dark,light"), parser.add_argument("--explain", action="store_true"), parser.add_argument("pages", nargs="+")
    args = parser.parse_args()
    base = {}

    def css(side: str, name: str) -> str:
        if side == "new":
            return (ROOT / "frontend" / name).read_text(encoding="utf-8")
        if name not in base:
            base[name] = subprocess.run(["git", "show", f"{args.base}:frontend/{name}"], cwd=ROOT, capture_output=True, check=True).stdout.decode("utf-8")
        return base[name]

    def answer(route):
        parts = urlsplit(route.request.url)
        side = parts.query.removeprefix("side=")
        if side in ("old", "new", "again", "renew"):
            route.fulfill(content_type="text/css", body=css("new" if side in ("new", "renew") else "old", parts.path.removeprefix("/dashboard/")))
        else:
            route.continue_()

    def pixels(shots: list[bytes]) -> tuple[int, int, tuple | None]:
        """(pixels that differ in a steady way, pixels that change by themselves, where)"""
        images = [Image.open(io.BytesIO(x)).convert("RGB") for x in shots]
        width, height = min(i.width for i in images), min(i.height for i in images)
        old, new, again, renew = (i.crop((0, 0, width, height)) for i in images)
        mask = lambda x, y: ImageChops.difference(x, y).convert("RGB").split()  # noqa: E731

        def any_channel(x, y):
            red, green, blue = mask(x, y)
            return ImageChops.lighter(ImageChops.lighter(red, green), blue).point(lambda v: 255 if v else 0)
        moving = ImageChops.lighter(any_channel(old, again), any_channel(new, renew))
        steady = ImageChops.subtract(any_channel(old, new), moving)
        return steady.histogram()[255], moving.histogram()[255], steady.getbbox() or moving.getbbox()
    bad = elements = shots = unsteady = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome)
        for theme in args.themes.split(","):
            for width in map(int, args.widths.split(",")):
                context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme, reduced_motion="reduce")
                page = context.new_page()
                page.route("**/*.css*", answer)
                for where in args.pages:
                    page.goto("about:blank")
                    page.goto(args.url + where)
                    page.wait_for_load_state("networkidle")
                    page.evaluate(QUIET)
                    page.add_style_tag(content="*,*::before,*::after{animation:none!important;transition:none!important}canvas{visibility:hidden!important}")
                    for attempt in (1, 2, 3):        # a difference in pixels alone has to be there every time: edges of round corners are not always drawn alike
                        seen = []
                        for side in ("old", "new", "again", "renew"):
                            page.evaluate(SWAP, side)
                            seen.append((page.evaluate(COLOURS), page.screenshot(full_page=True)))
                        colours = [x[0] for x in seen]
                        if len({len(c) for c in colours}) > 1:       # elements came or went between the readings
                            break
                        rows = list(zip(*colours))
                        styles, wobbly = sum(o == a and n == r and o != n for o, n, a, r in rows), sum(o != a or n != r for o, n, a, r in rows)
                        steady, moving, place = pixels([x[1] for x in seen])
                        if styles or not steady:
                            break
                    if len({len(c) for c in colours}) > 1:
                        print(f"NOT COMPARED {theme} {width} {where}: the page was still changing ({[len(c) // 4 for c in colours]} elements)")
                        bad += 1
                        continue
                    wrong = bool(styles or steady)
                    bad, elements, shots, unsteady = bad + wrong, elements + len(rows) // 4, shots + 1, unsteady + wobbly
                    if wrong or wobbly or moving:
                        print(f"{'DIFFERENT' if wrong else 'same'} {theme} {width} {where}: {styles} styles, {steady} pixels differ; unsteady by itself: {wobbly} styles, {moving} pixels" + (f" at {place}" if place else ""))
                    if args.explain and (wrong or wobbly):
                        shown = [i for i, (o, n, a, r) in enumerate(rows) if o != a or n != r or o != n][:3]
                        for i in shown:
                            print("  ", page.evaluate("i => { const el = document.querySelectorAll('body, body *')[i]; return el.tagName + '#' + el.id + '.' + el.getAttribute('class'); }", i // 4), i % 4, [[p for p in zip(rows[i][0].split("|"), x.split("|")) if p[0] != p[1]][:3] for x in rows[i][1:]])
                context.close()
        browser.close()
    print(f"{shots} pictures and {elements} elements compared with {args.base}: {bad} differ; {unsteady} readings changed by themselves")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
