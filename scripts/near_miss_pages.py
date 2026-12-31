"""Safer SGV "Report a near-miss": /report/, the button on each city page, the map layer, and the API copy.

    build_sgv_site.py calls build() last, only when the switch is on:
        config/near_miss.json {"on": true}         on for every build
        build_sgv_site.py --near-miss              on for this build only (local preview)

Off = the site is exactly what it was: no page, no button, no script, no API. On = still hidden in the browser until
/api/near-miss says storage works. Setup steps: docs/near_miss.md. Words: site_src/sgv_near_miss/copy/en.json.
City templates aren't touched: the button goes in just before one landmark on the finished page, and the build stops if
that landmark is gone.
"""
from __future__ import annotations

import html
import json
import re
import shutil
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

import sgv_city_pages as pages
import sgv_i18n

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site_src" / "sgv_near_miss"
PLACES = ROOT / "api" / "_near-miss-places.json"
EXTRA = ROOT / "data" / "near_miss"             # streets for a city with no crash map yet (none now)
MAP_PAGE = '<section class="sec toll" id="figures">'   # city page: right after the map
LIST_PAGE = "<main>"                                    # a city with no map yet: top of the page
GEO = "camera=(), microphone=(), geolocation=(self), payment=(), usb=(), interest-cohort=()"


def is_on() -> bool:
    return "--near-miss" in sys.argv or json.loads((ROOT / "config" / "near_miss.json").read_text())["on"] is True


def read(name: str) -> dict:
    return json.loads((SRC / name).read_text(encoding="utf-8"))


def data_block(d) -> Markup:
    """JSON inside <script type=application/json>: data, not code, so the CSP allows it. </script> can't end it early."""
    return Markup(json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c"))


def streets(slug: str) -> dict:
    for f in (pages.DATA / f"{slug}.js", EXTRA / f"{slug}.json"):
        if f.exists():
            d = pages.load(f)
            return {k: d[k] for k in ("major", "minor", "freeway")}
    print(f"  near-miss: no street lines for {slug}; its map shows corners only")
    return dict(major=[], minor=[], freeway=[])


def middle(c: dict) -> list[float]:
    """Where to write the city's name on the valley map: the median corner, which is always in town."""
    return [sorted(x[i] for x in c["corners"])[len(c["corners"]) // 2] for i in (1, 2)]


def report_page(out: Path, places: dict, copy: dict, contacts: dict) -> None:
    dump = lambda d: json.dumps(d, separators=(",", ":"), ensure_ascii=False)
    cities = {}
    for slug, c in places.items():
        data = pages.asset(out, "data", f"nm-{slug}", "json", dump(dict(streets(slug), corners=c["corners"])))
        k = contacts[slug]
        cities[slug] = dict(name=c["name"], data=data, map=(pages.DATA / f"{slug}.js").exists(), contact={x: k[x] for x in ("url", "phone", "phone_note", "confirmed") if x in k})
    valley = pages.asset(out, "data", "nm-valley", "json", dump({s: dict(boundary=c["boundary"], at=middle(c)) for s, c in places.items()}))
    leaflet = pages.asset(out, "assets", "leaflet", "js", re.sub(r"\n//# sourceMappingURL=.*", "", (pages.SRC / "vendor/leaflet.js").read_text(encoding="utf-8")))
    js = pages.asset(out, "assets", "report", "js", (SRC / "report.js").read_text(encoding="utf-8"))
    p = copy["page"]
    env = Environment(loader=FileSystemLoader([SRC, pages.SRC]), autoescape=select_autoescape(["j2", "html"]))
    env.globals.update(sgv_i18n.english().globals())       # the form is in English only
    page = env.get_template("report.html.j2").render(
        p=p, kinds=copy["kinds"], who=copy["who"], times=copy["times"], days=copy["days"], title=p["title"], description=p["description"],
        cities=[(s, c["name"]) for s, c in cities.items()], scripts=[leaflet, js],
        css=pages.small_css("vendor/leaflet.css", "app.css") + "\n" + css("report.css"),
        data=data_block(dict(copy=copy["js"], cities=cities, valley=valley, api="/api/near-miss",
                             **{k: p[k] for k in ("send", "sending", "thanks_saved", "back")})))
    (out / "report").mkdir()
    (out / "report" / "index.html").write_text(page, encoding="utf-8", newline="\n")


def css(name: str) -> Markup:
    s = re.sub(r"/\*.*?\*/", "", (SRC / name).read_text(encoding="utf-8"), flags=re.S)
    return Markup(re.sub(r"\n\s*", "\n", s).strip())


def add_button(page: str, slug: str, js: str, copy: dict) -> str:
    t, e = copy["city_page"], html.escape
    landmark = MAP_PAGE if MAP_PAGE in page else LIST_PAGE
    assert page.count(landmark) == 1 and page.count("</head>") == 1, f"{slug}: nowhere to put the near-miss button"
    words = {k: t[k] for k in ("layer", "layer_title", "layer_note", "layer_marker")} | {"kinds": copy["kinds"]}
    body = (f'<section id="nm-ask" class="nmask" data-city="{slug}" hidden><div class="w"><div><h2>{e(t["h"])}</h2><p>{e(t["p"])}</p></div>'
            f'<a href="/report/#{slug}">{e(t["button"])}</a></div></section>\n<script type="application/json" id="nm-copy">{data_block(words)}</script>\n')
    if landmark == LIST_PAGE:       # these pages have their own light colours and no such names
        look = ":root{--night:none;--dim:inherit;--lamp:#1b2145}" + css("city.css").split("\n.nmmark")[0].replace("#57639f", "#1b214540").replace("#2a1c05", "#fff")
        page = page.replace(landmark, landmark + "\n" + body)
    else:
        look = css("city.css")
        page = page.replace(landmark, body + landmark)
    return page.replace("</head>", f'<style>{look}</style><script defer src="{js}"></script>\n</head>')


def build(out: Path) -> None:
    places = json.loads(PLACES.read_text(encoding="utf-8"))
    copy, contacts = read("copy/en.json"), read("city_contacts.json")["cities"]
    assert set(contacts) == set(places), "a city has no contact entry"
    report_page(out, places, copy, contacts)
    js = pages.asset(out, "assets", "near-miss", "js", (SRC / "layer.js").read_text(encoding="utf-8"))
    for slug in places:
        f = out / slug / "index.html"
        f.write_text(add_button(f.read_text(encoding="utf-8"), slug, js, copy), encoding="utf-8", newline="\n")
    (out / "api").mkdir()
    for f in ("near-miss.js", PLACES.name):
        shutil.copyfile(ROOT / "api" / f, out / "api" / f)
    print(f"near-miss: /report/ + {len(places)} city buttons (hidden until /api/near-miss says storage works)")


def vercel(config: dict) -> dict:
    """The extra settings: a time limit for the API, and 'use my location' allowed on /report/ only."""
    forever = [{"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}]
    return dict(config, functions={"api/near-miss.js": {"maxDuration": 10}},
                headers=config["headers"] + [{"source": "/report/(.*)", "headers": [{"key": "Permissions-Policy", "value": GEO}]},
                                             {"source": "/data/(.*)\\.json", "headers": forever}])
