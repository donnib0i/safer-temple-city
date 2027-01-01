"""Assemble the standalone Safer SGV site (site-sgv/) from the already-built pages in site/.

It lifts the ranked lists, corner reports, school briefs and Temple City's risk pages out of site/, moves them
to SGV-first paths and rebrands them. Then sgv_city_pages.py adds the crash maps (design A) from data/sgv/<city>.js.

    /                  the valley map + pick your city
    /<city>/           crash map + story for that city, Temple City included (its data is another source: src/temple_city_public.py)
    /<city>/corners/   every ranked corner                 (was safer-temple-city.com/sgv/<city>/, Temple City's was /risk/)
    /<city>/<corner>/  printable corner reports
    /compare/          the city comparison table
    /schools/          every school: past crashes nearby, corners to watch, one page to print
    /commute/          main roads followed across city lines, mile by mile
    /elmonte, ...      short links to say on camera
    /es/, /vi/, ...    the new pages again, in every language whose site_src/sgv_i18n/<lang>.json is complete

    python scripts/build_sgv_site.py        # then deploy site-sgv/ as its own Vercel project
    python scripts/build_sgv_site.py --pseudo   # adds a fake language to test the plumbing, in outputs/sgv-pseudo/ (never site-sgv/)

Temporary until saferSGV-style domain exists; then point a Vercel project's Git build at this script.
"""
import html
import json
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import local_pages
import near_miss_pages
import old_pages_skin
import sgv_city_pages
import sgv_i18n

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PSEUDO = "--pseudo" in sys.argv
OUT = ROOT / "outputs" / "sgv-pseudo" if PSEUDO else ROOT / "site-sgv"
UPLOAD_MB = 100        # Vercel Hobby: most a CLI deploy may upload (https://vercel.com/docs/limits). Over it, the deploy fails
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
    s = s.replace('<a href="/schools/">Schools</a>', '<a href="/schools/">Schools</a><a href="/commute/">Commutes</a>')   # shared nav
    s = ksi_labels(s)
    # the old crash map lives on Temple City's own site
    s = s.replace('<a href="/map/">Crash map</a>', "")       # to_corners() adds the link to the city's map here
    s = s.replace('href="/map/', f'href="{TC_SITE}/map/')
    s = s.replace('<a class="sign" href="/">Safer Temple City</a>', f'<a class="sign" href="/">{BRAND}</a>')
    s = s.replace('<a href="/">safer-temple-city.com</a>', f'<a href="/">{BRAND}</a>')
    s = s.replace('content="Safer Temple City"', f'content="{BRAND}"')
    s = s.replace(">SGV cities</a>", ">All cities</a>")
    if not temple_city:   # "Risk scores" in the shared nav means Temple City's; on other pages it misleads
        s = s.replace('<a href="/temple-city/">Risk scores</a>', "")
    return s


def to_corners(s: str, mapped: list[str], own: str | None = None) -> str:
    """/<city>/ is the crash map now, so links that meant the ranked list go to /<city>/corners/."""
    for slug in mapped:
        s = re.sub(rf'(<a (?!class="city")[^>]*href="/{slug}/)(["#])', r"\1corners/\2", s)
    if own:
        s, k = re.subn(r'(<nav aria-label="Main">)', rf'\1<a href="/{own}/">Crash map</a>', s, count=1)
        assert k == 1, own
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


def landing(hub: str, h1: str) -> str:
    s = rewrite(hub, temple_city=False)
    s = re.sub(r"<title>.*?</title>", f"<title>Compare San Gabriel Valley cities | {BRAND}</title>", s, flags=re.S)
    s = re.sub(r'<meta name="description" content="[^"]*">',
               '<meta name="description" content="Pick your San Gabriel Valley city and see its highest-risk '
               'intersections, who gets hurt, and when. Every reported injury crash in 21 cities, free, no sign-up.">', s)
    s = s.replace("</style>", GRID_CSS + "</style>", 1)
    s = s.replace('<p class="kicker">San Gabriel Valley</p>', f'<p class="kicker">{BRAND}</p>', 1)
    s = re.sub(r"<h1>.*?</h1>", f"<h1>{h1}</h1>", s, count=1, flags=re.S)
    s = re.sub(r'<p class="lede">.*?</p>',
               '<p class="lede">I mapped every reported injury crash in 21 San Gabriel Valley cities. Pick yours to see '
               'which corners have the highest risk scores, who gets hurt there, and when. Free, no sign-up.</p>'
               '\n    <nav class="pick" aria-label="Cities"><div class="cities">\n' + city_cards(s) +
               "\n    </div></nav>", s, count=1, flags=re.S)
    assert s.count('class="city"') == 21
    return s


def counts_visits(page: str) -> bool:
    """Exactly one visitor-counting script. None = the page's visits are lost, two = they count double."""
    return page.count('<script defer src="/_vercel/insights/script.js"></script>') == 1


def vercel_json(slugs: list[str]) -> dict:
    src = json.loads((SITE / "vercel.json").read_text())
    common = next(h for h in src["headers"] if h["source"] == "/(.*)")
    common = json.loads(json.dumps(common))          # own copy
    caching = [h for h in src["headers"] if h["source"] in ("/(.*)\\.(svg|txt|xml|png|pdf)", "/fonts/(.*)\\.woff2")]
    forever = next(h for h in caching if h["source"].startswith("/fonts/"))["headers"]
    caching += [{"source": f"/{d}/(.*)\\.js", "headers": forever} for d in ("assets", "data")]    # hash in the name
    caching += [{"source": f"/assets/(.*)\\.{ext}", "headers": forever} for ext in ("css", "svg")]                          # only translated pages use these
    policy = next(h for h in common["headers"] if h["key"] == "Content-Security-Policy")       # translated pages share a style file from this site
    assert "style-src 'unsafe-inline';" in policy["value"]
    policy["value"] = policy["value"].replace("style-src 'unsafe-inline';", "style-src 'self' 'unsafe-inline';")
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
    OUT.mkdir(parents=True)
    langs = sgv_i18n.site_languages(PSEUDO)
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
    mapped = sorted(p.stem for p in sgv_city_pages.DATA.glob("*.js"))
    for slug in mapped:
        (OUT / slug / "corners").mkdir()
        (OUT / slug / "index.html").rename(OUT / slug / "corners" / "index.html")
    for p in OUT.rglob("*.html"):
        top = p.relative_to(OUT).parts[0]
        t = p.read_text(encoding="utf-8")
        p.write_text(to_corners(t, mapped, top if top in mapped else None), encoding="utf-8")
    hub = (SITE / "sgv" / "index.html").read_text(encoding="utf-8")
    (OUT / "compare").mkdir()
    (OUT / "compare" / "index.html").write_text(to_corners(landing(hub, "Compare San Gabriel Valley cities"), mapped), encoding="utf-8")
    (OUT / "404.html").write_text(to_corners(landing(hub, "That page isn't here. Pick your city."), mapped), encoding="utf-8")
    names = {s: s.replace("-", " ").title() for s in slugs + ["temple-city"]}
    cities = sgv_city_pages.build(OUT, names, langs=langs)
    chp = {s: c for s, c in cities.items() if not c["say"]["tims"]}     # school and road counts still leave Temple City's source out
    schools, roads = local_pages.build(OUT, chp, langs)            # replaces the copied /schools/ pages, adds /commute/
    n += len(cities) + 1 + len(roads) + 1 + (len(langs) - 1) * (len(cities) + 1 + len(schools) + 1 + len(roads) + 1)
    skinned = old_pages_skin.build(OUT, names)      # reports, ranked corners, compare and 404 in the new design
    print(f"{skinned} older pages restyled")
    near_miss = near_miss_pages.is_on()
    if near_miss:       # after the city pages exist: it adds a button to them. Before finish(), so /report/ gets its canonical link
        near_miss_pages.build(OUT)
        n += 1
    seen = local_pages.finish(OUT, cities, schools, roads, langs)   # canonical links, share images, sitemap.xml, robots.txt
    print(f"sitemap.xml: {seen['urls']} pages; {seen['noindex']} school pages marked noindex; {seen['images']} share images")
    config = vercel_json(slugs + ["temple-city"])
    (OUT / "vercel.json").write_text(json.dumps(near_miss_pages.vercel(config) if near_miss else config, indent=2) + "\n")

    if len(langs) > 1:
        print(f"languages: {', '.join(L.slug for L in langs)}; {sgv_i18n.check_alternates(OUT, local_pages.BASE_URL, langs)} pages link to each other correctly")

    if PSEUDO:
        for p in (OUT / sgv_i18n.PSEUDO).rglob("*.html"):
            missed = sgv_i18n.not_in_catalogue(p.read_text(encoding="utf-8"))
            assert not missed, f"{p}: words that aren't in the catalogue: {missed[:5]}"
        print("pseudo-language: every word on its pages comes from the catalogue")

    # every internal link must land on a page in site-sgv/
    pages = {"/" + p.parent.relative_to(OUT).as_posix().strip(".") for p in OUT.rglob("index.html")}
    pages = {x.rstrip("/") + "/" for x in pages}
    broken = set()
    for p in OUT.rglob("*.html"):
        t = p.read_text(encoding="utf-8")
        assert "safer-temple-city.com/sgv" not in t and 'href="/sgv/' not in t and 'href="/risk/' not in t, p
        assert ksi_labels(t) == t, f"{p}: a crash count is still worded as people"
        assert counts_visits(t), f"{p}: needs the visitor-counting script exactly once"
        # a report rebuilt on a computer without the schools file says this: run scripts there or restore the section
        assert "School layer not available" not in t, f"{p}: lost its list of nearby schools"
        for h in re.findall(r'(?:href|src)="(/(?!_vercel/)[^"#?]*)', t):
            if "." in h.rsplit("/", 1)[-1]:           # a file, not a page
                if not (OUT / h.lstrip("/")).is_file():
                    broken.add(h)
                continue
            if h not in pages:
                broken.add(h)
    assert not broken, f"broken internal links: {sorted(broken)[:10]}"
    size = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    files = sum(f.is_file() for f in OUT.rglob("*"))
    assert size < UPLOAD_MB * 1e6, f"{size / 1e6:.1f} MB: over Vercel's {UPLOAD_MB} MB upload limit"
    print(f"{OUT.name}/: {n + 2} pages, {files} files, {size / 1e6:.1f} MB of {UPLOAD_MB}, {len(slugs) + 1} cities, 0 broken internal links")


if __name__ == "__main__":
    main()
