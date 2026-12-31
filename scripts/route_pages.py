"""Safer SGV /route/: fastest streets next to a lower-crash route. Method and test: docs/safer_route.md.

    config/route.json {"on": true}        on for every build
    build_sgv_site.py --route             on for this build only (local preview)

Off = no page, no link, no file: the site is exactly what it was. The street file comes from src/safer_route_export.py.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

import near_miss_pages as nm
import sgv_city_pages as pages

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site_src" / "sgv_route"
DATA = ROOT / "data" / "route"
HOME = '<div class="g3">'          # home page: "What you can do here"
CARD = ('<div><h3>Plan a drive</h3><p>See the fastest streets next to a route with fewer past crashes, and what it costs in minutes.</p>'
        '<a class="more" href="/route/">Compare two routes</a></div>')


def is_on() -> bool:
    return "--route" in sys.argv or json.loads((ROOT / "config" / "route.json").read_text())["on"] is True


def page(out: Path) -> None:
    raw = (DATA / "graph.bin").read_bytes()
    name = f"/data/streets.{hashlib.sha256(raw).hexdigest()[:10]}.bin"
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / name.lstrip("/")).write_bytes(raw)
    js = {k: pages.asset(out, "assets", f"route-{k}", "js", (SRC / f"{f}.js").read_text(encoding="utf-8")) for k, f in (("core", "core"), ("worker", "worker"), ("page", "route"))}
    leaflet = pages.asset(out, "assets", "leaflet", "js", re.sub(r"\n//# sourceMappingURL=.*", "", (pages.SRC / "vendor/leaflet.js").read_text(encoding="utf-8")))
    places = json.loads(nm.PLACES.read_text(encoding="utf-8"))
    schools = json.loads((pages.SRC / "schools.json").read_text(encoding="utf-8"))
    data = dict(core=js["core"], worker=js["worker"], file=name, names={s: c["name"] for s, c in places.items()},
                cities=[dict(name=c["name"], boundary=c["boundary"], at=nm.middle(c)) for c in places.values()],
                schools=[[s["name"], s["lat"], s["lon"], places[c]["name"]] for c, v in schools.items() for s in v])
    css = re.sub(r"\n\s*", "\n", re.sub(r"/\*.*?\*/", "", (SRC / "route.css").read_text(encoding="utf-8"), flags=re.S)).strip()
    env = Environment(loader=FileSystemLoader([SRC, pages.SRC]), autoescape=select_autoescape(["j2", "html"]))
    html = env.get_template("route.html.j2").render(
        title="Compare a lower-crash route with the fastest streets | Safer SGV", scripts=[leaflet, js["core"], js["page"]],
        description="Pick a start and an end in 21 San Gabriel Valley cities. See the fastest streets next to a route with fewer past crashes, and the extra minutes.",
        css=pages.small_css("vendor/leaflet.css", "app.css") + "\n" + nm.Markup(css), data=nm.data_block(data), t=json.loads((DATA / "tested.json").read_text()))
    (out / "route").mkdir()
    (out / "route" / "index.html").write_text(html, encoding="utf-8", newline="\n")


def build(out: Path) -> None:
    page(out)
    f = out / "index.html"
    s = f.read_text(encoding="utf-8")
    assert s.count(HOME) == 1, "home page: nowhere to put the route link"
    f.write_text(s.replace(HOME, HOME + "\n  " + CARD), encoding="utf-8", newline="\n")
    print("route: /route/ + a link on the home page")


def vercel(config: dict) -> dict:
    forever = [{"key": "Cache-Control", "value": "public, max-age=31536000, immutable"}]
    return dict(config, headers=config["headers"] + [{"source": "/data/(.*)\\.bin", "headers": forever}])
