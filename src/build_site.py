"""Build the public website into site/ (deploy that folder as-is).

    site/index.html       landing page (site_src/landing/en.html.j2, numbers filled in from the data)
    site/map/index.html   the crash map (copied from outputs/, built by build_map.py)
    site/zh-hant/, zh-hans/, vi/, es/   the same two pages in each language (see src/i18n.py)
    site/404.html, favicon.svg, robots.txt
    site/vercel.json      security headers; the map's Content-Security-Policy pins each inline
                          script by SHA-256, so it is regenerated on every build

Run after build_map.py:  .venv/bin/python src/build_site.py
Nothing in site/ needs an API key: tiles and fonts are keyless public endpoints.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

import audience
import build_map as bm
import i18n
import og_image
import risk_report
import safe_routes
import sgv_hub

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "site_src"
LANDING = SRC / "landing"
SITE = ROOT / "site"
SITE_URL = "https://www.safer-temple-city.com"  # apex redirects here
INDEXNOW_KEY = "5f3c9e2a7b1d4e8fa06c2b9d7e41a3c5"  # public by design: proves to Bing/IndexNow that this site owns the pings
FLYER = ROOT / "flyer" / "Safer-Temple-City-Flyer-All-Languages-PrintShop-Bleed.pdf"
OG_LOCALE = {"en": "en_US", "zh-hant": "zh_TW", "zh-hans": "zh_CN", "vi": "vi_VN", "es": "es_US"}

FAVICON = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
           "<rect width='32' height='32' rx='7' fill='#0f6b47'/>"
           "<rect x='2.5' y='2.5' width='27' height='27' rx='5' fill='none' stroke='#fff' stroke-width='1.6'/>"
           "<g fill='#fff'><rect x='8' y='9' width='3' height='14' rx='1'/><rect x='14.5' y='9' width='3' height='14' rx='1'/>"
           "<rect x='21' y='9' width='3' height='14' rx='1' fill='#c9dc00'/></g></svg>")

FONT_CACHE = ROOT / "cache" / "fonts"
# A stalled Google Fonts request blocks rendering, so the site self-hosts the latin woff2 subsets.
GOOGLE_FONT_LINK = re.compile(r'<link rel="(?:preconnect|stylesheet)" href="https://fonts\.(?:googleapis|gstatic)\.com[^"]*"(?: crossorigin)?>\n?')
TILES = "https://server.arcgisonline.com"
SGV_PAGES = 50       # per SGV city: one-page reports for the top 50 intersections (all 20 cities' full sets = ~5,600 pages)
SGV_CORRIDORS = 10
# Vercel Web Analytics: cookieless page counts, served and posted same-origin (needs script-src/connect-src 'self').
ANALYTICS = '<script defer src="/_vercel/insights/script.js"></script>'
COMMON_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
}


def hour_chart(by_hour: list[int], lang: str = "en") -> str:
    """Weekday crashes by hour, drawn as crosswalk stripes; 3-6 PM painted school-zone yellow."""
    W, H, step, bw, top = 960, 220, 40, 28, 8
    mx = max(by_hour) or 1
    hot = set(audience.AFTER_SCHOOL_HOURS)
    t = i18n.LANDING[lang]
    aria = t["chart_aria"].format(a=by_hour[15], b=by_hour[16], c=by_hour[17], t=sum(by_hour[15:18]))
    out = [f'<svg class="chart" viewBox="0 0 {W} {H + 36}" role="img" aria-label="{aria}">']
    for h, n in enumerate(by_hour):
        bh = max(round(n / mx * (H - top)), 3)
        x = h * step + (step - bw) / 2
        cls = "bar hot" if h in hot else "bar"
        out.append(f'<rect class="{cls}" style="--i:{h}" x="{x:.0f}" y="{H - bh}" width="{bw}" height="{bh}" rx="3">'
                   f'<title>{t["bar"].format(h=i18n.hour_label(h, lang), n=n)}</title></rect>')
        if h in hot:
            out.append(f'<text class="count" x="{x + bw / 2:.0f}" y="{H - bh + 22}" text-anchor="middle">{n}</text>')
    for h, label in zip((0, 6, 12, 15, 18, 21), t["ticks"]):
        x = h * step + step / 2
        cls = ' class="hot"' if h == 15 else ""
        out.append(f'<text x="{x:.0f}" y="{H + 26}" text-anchor="middle"{cls}>{label}</text>')
    out.append("</svg>")
    return "".join(out)


def self_host_fonts(html: str) -> tuple[str, list[Path]]:
    """Swap a page's Google Fonts <link>s for inline @font-face rules pointing at /fonts/*.woff2."""
    import requests
    m = re.search(r'<link rel="stylesheet" href="(https://fonts\.googleapis\.com/css2[^"]+)">', html)
    if not m:
        return html, []
    url = m.group(1).replace("&amp;", "&")
    FONT_CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode()).hexdigest()[:12]
    css_p = FONT_CACHE / f"{key}.css"
    if not css_p.exists():
        ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
        r = requests.get(url, headers={"User-Agent": ua}, timeout=60)
        r.raise_for_status()
        css_p.write_text(r.text)
    blocks = re.findall(r"/\* (?:latin|vietnamese) \*/\s*(@font-face\s*{[^}]*})", css_p.read_text())
    assert blocks, f"no latin @font-face blocks in {url}"
    files, faces = [], []
    for b in blocks:
        src = re.search(r"url\((https://fonts\.gstatic\.com/[^)]+\.woff2)\)", b).group(1)
        fam = re.search(r"font-family: '([^']+)'", b).group(1).lower()
        name = f"{fam}-{hashlib.sha1(src.encode()).hexdigest()[:8]}.woff2"  # variable fonts: one file per family
        fp = FONT_CACHE / name
        if not fp.exists():
            r = requests.get(src, timeout=60)
            r.raise_for_status()
            fp.write_bytes(r.content)
        files.append(fp)
        faces.append(b.replace(src, f"/fonts/{name}"))
    style = "<style>" + "\n".join(dict.fromkeys(faces)) + "</style>\n"
    html = GOOGLE_FONT_LINK.sub("", html)
    return html.replace("</title>", "</title>\n" + style, 1), files


def script_hashes(html: str) -> list[str]:
    bodies = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, flags=re.S)
    return sorted({"'sha256-" + base64.b64encode(hashlib.sha256(b.encode()).digest()).decode() + "'" for b in bodies})


def csp(scripts: list[str] | None, tiles: bool, same_origin_io: bool = False) -> str:
    """same_origin_io: the landing page loads approved reviews from /api/reviews and posts its review form there.
    Every page loads ANALYTICS from 'self' and beacons page views back to it."""
    return "; ".join([
        "default-src 'none'",
        "script-src 'self' " + " ".join(scripts or []),
        "style-src 'unsafe-inline'",
        "font-src 'self'",
        "img-src 'self' data:" + (f" {TILES}" if tiles else ""),
        "connect-src 'self'", "base-uri 'none'",
        "form-action " + ("'self'" if same_origin_io else "'none'"), "frame-ancestors 'none'",
    ])


VAR = re.compile(r"{{\s*(.+?)\s*}}")


def check_templates():
    """Every translation must show the same numbers as the English original."""
    for folder in (LANDING, bm.PANEL_DIR):
        en = set(VAR.findall((folder / "en.html.j2").read_text()))
        for lang in i18n.LANGS:
            tr = set(VAR.findall((folder / f"{lang}.html.j2").read_text()))
            missing = {e for e in en - tr if " if " not in e and e != "..."}  # plural endings aren't numbers
            assert not missing, f"{folder.name}/{lang}.html.j2 is missing {sorted(missing)} (added to en.html.j2?)"


def short_links(sgv_slugs: list[str]) -> list[dict]:
    """/elmonte, /el-monte (with or without a trailing slash) -> /sgv/el-monte/. Temporary (307) redirects,
    so a city can move later without browsers caching the old target forever."""
    targets = dict({s: f"/sgv/{s}/" for s in sgv_slugs}, **{"temple-city": "/risk/"})
    out = []
    for slug, dest in sorted(targets.items()):
        for name in sorted({slug, slug.replace("-", "")}):
            for src in (f"/{name}", f"/{name}/"):   # both spellings, so it works with trailingSlash on or off
                out.append({"source": src, "destination": dest, "permanent": False})
    return out


def sitemap(lastmod, extra: list[str] = ()) -> str:
    """Every landing page and map, each listing its four translations (so Google shows the right language)."""
    alts = lambda sub: "".join(
        f'\n    <xhtml:link rel="alternate" hreflang="{c["code"]}" href="{SITE_URL}/{c["prefix"]}{sub}"/>'
        for c in i18n.LANGS.values())
    urls = "".join(
        f"\n  <url>\n    <loc>{SITE_URL}/{cfg['prefix']}{sub}</loc>\n    <lastmod>{lastmod:%Y-%m-%d}</lastmod>{alts(sub)}\n  </url>"
        for sub in ("", "map/") for cfg in i18n.LANGS.values())
    urls += "".join(f"\n  <url>\n    <loc>{SITE_URL}/{u}</loc>\n    <lastmod>{lastmod:%Y-%m-%d}</lastmod>\n  </url>" for u in extra)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            f'xmlns:xhtml="http://www.w3.org/1999/xhtml">{urls}\n</urlset>\n')


def main():
    c, counts, v, _streets, _boundary = bm.load()
    h = bm.headline(c, counts, v)
    a = audience.audience_stats(c, v, counts)
    sr = a["seniors"]
    assert sr["walk_bike_after_school"] * 4 < sr["walk_bike_timed"], "landing copy says the after-school rush isn't the 65+ pattern"
    assert sr["walk_bike_ksi"] / sr["walk_bike"] > a["all_walk_bike_ksi_pct"], "landing headline says older adults were more often KSI"
    a["hotspots"] = [dict(x, name=bm.title_name(x["name"])) for x in a.get("hotspots", [])]
    last_dt = h["date_max"]
    pct = audience.pct
    untimed = int((~v.loc[v["is_injured"] | v["is_killed"], "CASE_ID"].isin(c["CASE_ID"])).sum())
    check_templates()

    env = Environment(loader=FileSystemLoader(LANDING), autoescape=select_autoescape(["html", "j2"]))
    pages = {}
    for lang in i18n.LANGS:
        t = i18n.LANDING[lang]
        period_short = i18n.period_short(h["date_min"], last_dt, lang)
        pages[lang] = env.get_template(f"{lang}.html.j2").render(
            L=i18n.LANGS[lang], langs=i18n.switcher(lang), title=t["title"],
            a=a, h=dict(h, n_s=i18n.num(h["n"], lang), lt_pct=i18n.pct(h["lt"], h["n"], lang)),
            chart=Markup(hour_chart(a["weekday_by_hour"], lang)),
            weekday_total=i18n.num(sum(a["weekday_by_hour"]), lang),
            period_short=period_short, period_long=i18n.period_long(h["date_min"], last_dt, lang),
            last_year=int(c["year"].max()), last_month=i18n.month_name(last_dt, lang),
            kid_peak=i18n.hour_label(a["kid_peak_hour"], lang),
            a_pct_crashes=pct(a["after_school"], a["n"]), a_pct_hours=pct(a["week_hours"], 168),
            sr_pct=pct(a["seniors"]["walk_bike_ksi"], a["seniors"]["walk_bike"]),
            kid_pct=pct(a["kids"]["walk_bike_ksi"], a["kids"]["walk_bike"]),
            all_pct=f"{100 * a['all_walk_bike_ksi_pct']:.0f}%",
            next_label=i18n.window_label(a["next_window"][0], lang),
            untimed=untimed,
            description=t["desc"].format(n=a["after_school"], period=period_short),
            S=i18n.SHARE[lang],
            share=dict(
                url=f"{SITE_URL}/{i18n.LANGS[lang]['prefix']}", locale=OG_LOCALE[lang],
                alts=[(cfg["code"], f"{SITE_URL}/{cfg['prefix']}") for cfg in i18n.LANGS.values()],
                image=f"{SITE_URL}/og-{lang}.png",
                image_alt=re.sub(r"<[^>]+>", "", og_image.T[lang]["stat"].format(n=a["after_school"])).replace("&nbsp;", " "),
            ),
        )

    if SITE.exists():
        shutil.rmtree(SITE)
    (SITE / "fonts").mkdir(parents=True)
    fonts, map_pages, landing_pages = set(), {}, {}
    for lang, cfg in i18n.LANGS.items():
        out = SITE / cfg["prefix"]
        (out / "map").mkdir(parents=True, exist_ok=True)
        page, f1 = self_host_fonts(pages[lang].replace("</head>", ANALYTICS + "\n</head>", 1))
        map_page, f2 = self_host_fonts(bm.map_path(lang).read_text().replace("</head>", ANALYTICS + "\n</head>", 1))
        fonts.update(f1 + f2)
        (out / "index.html").write_text(page)
        landing_pages[lang] = page
        (out / "map" / "index.html").write_text(map_page)
        map_pages[lang] = map_page
    # Intersection Risk Score + one-page safety reports (English only for now; no scripts, so no CSP change)
    risk = risk_report.build("temple-city", SITE / "risk", "/risk", risk_report.load_validation(), keep_table=True)
    assert risk["pages"] > 0 and (SITE / "risk" / "index.html").exists()
    # SGV hub: every other city with publish = true gets /sgv/<slug>/ (top SGV_PAGES intersection reports, to keep
    # the static deploy small), then Safe Routes to School (/schools/) across all of them, then the /sgv/ index.
    tables, hub = {"temple-city": risk.pop("table")}, {}
    hub["temple-city"] = dict(url="/risk/", intersections=risk["intersections"], pages=risk["pages"])
    for slug in risk_report.rm.all_slugs():
        cfg = risk_report.rm.load_city(slug)
        if slug == "temple-city" or not cfg.publish or not (cfg.processed / "crashes.parquet").exists():
            continue
        r = risk_report.build(slug, SITE / "sgv" / slug, f"/sgv/{slug}", risk_report.load_validation(slug),
                              max_pages=SGV_PAGES, max_corridors=SGV_CORRIDORS, keep_table=True)
        tables[slug] = r.pop("table")
        hub[slug] = dict(url=f"/sgv/{slug}/", intersections=r["intersections"], pages=r["pages"])
    for slug, t in tables.items():
        x = t.sort_values("rank").iloc[0]
        hub[slug]["top"] = dict(title=x["title"], url=x["url"], score=int(x["score"]), eb=float(x["eb_per_yr"]))
    sr = safe_routes.build(SITE / "schools", tables, {k: v["url"] for k, v in hub.items()})
    sgv = sgv_hub.build(SITE / "sgv", hub, sr["data"]["by_city"])
    risk_pages = sorted(p for d in ("risk", "sgv", "schools") for p in (SITE / d).rglob("index.html"))
    for p in risk_pages:
        html_, f3 = self_host_fonts(p.read_text().replace("</head>", ANALYTICS + "\n</head>", 1))
        fonts.update(f3)
        p.write_text(html_)
    for f in fonts:
        shutil.copyfile(f, SITE / "fonts" / f.name)
    shutil.copytree(ROOT / "api", SITE / "api", ignore=shutil.ignore_patterns("*near-miss*"))  # near-miss is Safer SGV only. Serverless function for reviews (runs on Vercel, not in the browser)
    if shutil.which("node"):
        subprocess.run(["node", "--check", str(SITE / "api" / "reviews.js")], check=True)  # a syntax error would 500 every post
    landing_hashes = {tuple(script_hashes(pg)) for pg in landing_pages.values()}
    assert len(landing_hashes) == 1, "landing pages should share one inline script"
    landing_hashes = list(landing_hashes.pop())
    (SITE / "404.html").write_text((SRC / "404.html").read_text().replace("</head>", ANALYTICS + "\n</head>", 1))
    (SITE / "favicon.svg").write_text(FAVICON)
    (SITE / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {SITE_URL}/sitemap.xml\n")
    og_image.build(SITE, a["weekday_by_hour"], a["after_school"], landing_pages["en"], SITE / "fonts")
    (SITE / "sitemap.xml").write_text(sitemap(last_dt, [p.parent.relative_to(SITE).as_posix() + "/" for p in risk_pages]))
    assert FLYER.exists(), "run `make flyer` first (site links to the printable flyer)"
    shutil.copyfile(FLYER, SITE / "safer-temple-city-flyer.pdf")
    (SITE / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY)

    for map_html in map_pages.values():
        assert "Report #" not in map_html, "police report numbers leaked into the public map"
    case_ids = set(c["CASE_ID"].astype(str))
    for slug in tables:   # every city's police case numbers, not just Temple City's
        case_ids |= set(pd.read_parquet(risk_report.rm.load_city(slug).processed / "crashes.parquet", columns=["CASE_ID"])["CASE_ID"].astype(str))
    for p in risk_pages:
        found = set(re.findall(r"\b\d{7,9}\b", p.read_text())) & case_ids
        assert not found, f"{p}: police case numbers leaked into a public page"
    for p in SITE.rglob("*.html"):
        t = p.read_text()
        assert re.findall(r"<script[^>]*\bsrc=[^>]*>", t) == [ANALYTICS[:-len("</script>")]], f"{p}: missing analytics or loads another script"
        assert not re.search(r"\son[a-z]+=\"", t), f"{p}: inline event handler (blocked by CSP)"
        assert "fonts.googleapis" not in t and "fonts.gstatic" not in t, f"{p}: still loads Google Fonts"

    hdr = lambda d: [{"key": k, "value": val} for k, val in d.items()]
    vercel = {
        "cleanUrls": True,
        # short links you can say on camera: /elmonte and /el-monte -> /sgv/el-monte/ (also /templecity -> /risk/)
        "redirects": short_links([p.name for p in (SITE / "sgv").iterdir() if (p / "index.html").exists()]),
        "functions": {"api/reviews.js": {"maxDuration": 10}},  # a slow or stalled request can't hold it open
        "trailingSlash": True,
        "headers": [
            {"source": "/(.*)", "headers": hdr(dict(COMMON_HEADERS, **{"Content-Security-Policy": csp(landing_hashes, False, True)}))},
            *({"source": f"/{cfg['prefix']}map/(.*)", "headers": hdr({"Content-Security-Policy": csp(script_hashes(map_pages[lang]), True)})}
              for lang, cfg in i18n.LANGS.items()),
            {"source": "/(.*)\\.(svg|txt|xml|png|pdf)", "headers": hdr({"Cache-Control": "public, max-age=86400"})},
            {"source": "/fonts/(.*)\\.woff2", "headers": hdr({"Cache-Control": "public, max-age=31536000, immutable"})},
        ],
    }
    (SITE / "vercel.json").write_text(json.dumps(vercel, indent=2) + "\n")
    total = sum(p.stat().st_size for p in SITE.rglob("*") if p.is_file())
    print(f"wrote site/ ({total / 1e6:.2f} MB): " + ", ".join(str(p.relative_to(SITE)) for p in sorted(SITE.rglob("*")) if p.is_file()))


if __name__ == "__main__":
    main()
