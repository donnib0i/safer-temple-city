"""Assemble the standalone Safer SGV site (site-sgv/) from the already-built pages in site/.

No crash data needed: it lifts the SGV city pages, the school briefs and Temple City's risk pages out of
site/, moves them to SGV-first paths, rebrands them, and adds a pick-your-city front page.

    /                  pick your city (all 21) + the city comparison table
    /<city>/           that city's risk scores + corner reports   (was safer-temple-city.com/sgv/<city>/)
    /temple-city/      Temple City's risk scores + reports          (was /risk/)
    /schools/          Safe Routes to School briefs
    /elmonte, ...      short links to say on camera

    python scripts/build_sgv_site.py        # then deploy site-sgv/ as its own Vercel project

Temporary until saferSGV-style domain exists; then point a Vercel project's Git build at this script.
"""
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OUT = ROOT / "site-sgv"
TC_SITE = "https://www.safer-temple-city.com"
BRAND = "Safer SGV"


# (built wording, right wording). These numbers count crashes, but the pages in site/ word them as people.
# Fixed here, not in site_src/risk/, because safer-temple-city.com uses those templates too.
KSI_LABELS = [
    (r"(· [\d,]+) killed or seriously hurt</span>", r"\1 that killed or seriously hurt someone</span>"),          # corridor cards
    (r"(injury crashes, [\d,]+) killed or seriously injured \(", r"\1 that killed or seriously injured someone ("),  # descriptions
    (r"(<b>[\d,]+</b><span>)killed or seriously injured</span>",
     r"\1crashes that killed or seriously injured someone</span>"),                                                 # report tiles
]


def ksi_labels(s: str) -> str:
    for old, new in KSI_LABELS:
        s = re.sub(old, new, s)
    return s


def rewrite(s: str, temple_city: bool) -> str:
    s = s.replace('href="/sgv/"', 'href="/"').replace('href="/sgv/', 'href="/')
    s = s.replace('href="/risk/', 'href="/temple-city/')
    s = ksi_labels(s)
    # the crash map only exists for Temple City and lives on its own site
    s = s.replace('<a href="/map/">Crash map</a>',
                  f'<a href="{TC_SITE}/map/">Crash map</a>' if temple_city else "")
    s = s.replace('href="/map/', f'href="{TC_SITE}/map/')
    s = s.replace('<a class="sign" href="/">Safer Temple City</a>', f'<a class="sign" href="/">{BRAND}</a>')
    s = s.replace('<a href="/">safer-temple-city.com</a>', f'<a href="/">{BRAND}</a>')
    s = s.replace('content="Safer Temple City"', f'content="{BRAND}"')
    s = s.replace(">SGV cities</a>", ">All cities</a>")
    if not temple_city:   # "Risk scores" in the shared nav means Temple City's; on other pages it misleads
        s = s.replace('<a href="/temple-city/">Risk scores</a>', "")
    return s


def cell_text(c: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()


def city_cards(hub: str) -> str:
    cards = []
    for tr in re.findall(r"<tr>(.*?)</tr>", hub, flags=re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)
        if len(tds) < 9:
            continue
        name = cell_text(re.search(r"<b>(.*?)</b>", tds[1]).group(1)).rstrip(" *§").strip()
        city_link = re.search(r'href="(/[a-z-]+/)"', tds[8]).group(1)   # already rewritten
        corner = cell_text(re.search(r"<a [^>]*>(.*?)</a>", tds[7]).group(1))
        rank, rate = cell_text(tds[0]), cell_text(tds[2])
        rate_line = f"{rate} killed or seriously hurt per 10k / yr" if rank.isdigit() else "rate not ranked"
        cards.append((name, f'<a class="city" href="{city_link}"><b>{html.escape(name)}</b>'
                            f'<span>#1 corner: {html.escape(corner)}</span><span class="r">{rate_line}</span></a>'))
    assert len(cards) == 21, f"expected 21 cities on the hub, found {len(cards)}"
    return "\n".join(c for _, c in sorted(cards))


GRID_CSS = """
.pick{padding:0 0 clamp(28px,5vw,48px)}
.cities{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px;margin:16px 0 0}
a.city{display:block;background:var(--paint);border-radius:10px;padding:14px 16px 12px;text-decoration:none;color:var(--ink);
  border:1px solid var(--concrete-2);transition:border-color .15s ease,transform .15s ease}
a.city:hover{border-color:var(--ink);transform:translateY(-1px);color:var(--ink)}
a.city b{display:block;font:800 1.1rem/1.2 var(--sans);letter-spacing:-.01em}
a.city span{display:block;font-size:13.5px;color:var(--muted);margin-top:4px;line-height:1.35}
a.city span.r{color:var(--ink);font-variant-numeric:tabular-nums}
@media (prefers-reduced-motion:reduce){a.city{transition:none}a.city:hover{transform:none}}
"""


def landing(hub: str) -> str:
    s = rewrite(hub, temple_city=False)
    s = re.sub(r"<title>.*?</title>", f"<title>{BRAND}: crash risk for every San Gabriel Valley city</title>", s, flags=re.S)
    s = re.sub(r'<meta name="description" content="[^"]*">',
               '<meta name="description" content="Pick your San Gabriel Valley city and see its highest-risk '
               'intersections, who gets hurt, and when. Every reported injury crash in 21 cities, free, no sign-up.">', s)
    s = s.replace("</style>", GRID_CSS + "</style>", 1)
    s = s.replace('<p class="kicker">San Gabriel Valley</p>', f'<p class="kicker">{BRAND}</p>', 1)
    s = re.sub(r"<h1>.*?</h1>", "<h1>Pick your city.</h1>", s, count=1, flags=re.S)
    s = re.sub(r'<p class="lede">.*?</p>',
               '<p class="lede">I mapped every reported injury crash in 21 San Gabriel Valley cities. Pick yours to see '
               'which corners need fixing first, who gets hurt there, and when. Free, no sign-up.</p>'
               '\n    <nav class="pick" aria-label="Cities"><div class="cities">\n' + city_cards(s) +
               "\n    </div></nav>", s, count=1, flags=re.S)
    assert s.count('class="city"') == 21
    return s


def vercel_json(slugs: list[str]) -> dict:
    src = json.loads((SITE / "vercel.json").read_text())
    common = next(h for h in src["headers"] if h["source"] == "/(.*)")
    caching = [h for h in src["headers"] if h["source"] in ("/(.*)\\.(svg|txt|xml|png|pdf)", "/fonts/(.*)\\.woff2")]
    redirects = []
    for slug in sorted(slugs):
        for name in sorted({slug, slug.replace("-", "")} - {slug}):     # /elmonte -> /el-monte/
            redirects += [{"source": f"/{name}", "destination": f"/{slug}/", "permanent": False},
                          {"source": f"/{name}/", "destination": f"/{slug}/", "permanent": False}]
    # old-style links. The ending slash matters: trailingSlash adds it first, and "/sgv/:path*" alone then never matches
    redirects += [{"source": "/sgv/:path*/", "destination": "/:path*/", "permanent": False},
                  {"source": "/risk/:path*/", "destination": "/temple-city/:path*/", "permanent": False}]
    return {"cleanUrls": True, "trailingSlash": True, "redirects": redirects, "headers": [common, *caching]}


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    slugs = sorted(p.name for p in (SITE / "sgv").iterdir() if (p / "index.html").exists())
    copies = [(SITE / "sgv" / s, OUT / s) for s in slugs] + [(SITE / "risk", OUT / "temple-city"),
                                                             (SITE / "schools", OUT / "schools"),
                                                             (SITE / "fonts", OUT / "fonts")]
    for a, b in copies:
        shutil.copytree(a, b)
    shutil.copyfile(SITE / "favicon.svg", OUT / "favicon.svg")
    n = 0
    for p in OUT.rglob("*.html"):
        tc = p.is_relative_to(OUT / "temple-city")
        p.write_text(rewrite(p.read_text(encoding="utf-8"), tc), encoding="utf-8")
        n += 1
    (OUT / "index.html").write_text(landing((SITE / "sgv" / "index.html").read_text(encoding="utf-8")), encoding="utf-8")
    notfound = landing((SITE / "sgv" / "index.html").read_text(encoding="utf-8"))
    notfound = re.sub(r"<h1>.*?</h1>", "<h1>That page isn't here. Pick your city.</h1>", notfound, count=1, flags=re.S)
    (OUT / "404.html").write_text(notfound, encoding="utf-8")
    (OUT / "robots.txt").write_text("User-agent: *\nAllow: /\n")
    (OUT / "vercel.json").write_text(json.dumps(vercel_json(slugs + ["temple-city"]), indent=2) + "\n")

    # every internal link must land on a page in site-sgv/
    pages = {"/" + p.parent.relative_to(OUT).as_posix().strip(".") for p in OUT.rglob("index.html")}
    pages = {x.rstrip("/") + "/" for x in pages}
    broken = set()
    for p in OUT.rglob("*.html"):
        t = p.read_text(encoding="utf-8")
        assert "safer-temple-city.com/sgv" not in t and 'href="/sgv/' not in t and 'href="/risk/' not in t, p
        assert ksi_labels(t) == t, f"{p}: a crash count is still worded as people"
        for h in re.findall(r'href="(/[^"#?]*)', t):
            if h.startswith(("/fonts/", "/favicon")) or "." in h.rsplit("/", 1)[-1]:
                continue
            if h not in pages:
                broken.add(h)
    assert not broken, f"broken internal links: {sorted(broken)[:10]}"
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print(f"site-sgv/: {n + 2} pages, {size / 1e6:.1f} MB, {len(slugs) + 1} cities, 0 broken internal links")


if __name__ == "__main__":
    main()
