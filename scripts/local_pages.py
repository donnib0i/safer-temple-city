"""Safer SGV school pages (/schools/, /schools/<school>/) and road pages (/commute/, /commute/<road>/).

    build_sgv_site.py calls build() and finish(); nothing here is run by hand.

Data in:  data/local/schools.json, data/local/roads/*.json (src/local_pages_data.py), data/sgv/<city>.js, config/sgv_site.toml
Same rule as the city pages: every number is printed by n('path.in.the.data') and read back out of the finished HTML
(sgv_city_pages.check_page). check_school() and check_road() first recount the figures from the crash rows the city maps show.
"""
from __future__ import annotations

import html
import json
import math
import re
import sys
import tomllib
from pathlib import Path

import numpy as np
import segno
from jinja2 import BytecodeCache, Environment, FileSystemLoader
from markupsafe import Markup

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "src")]
import sgv_city_pages as P
import sgv_i18n as I

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site_src" / "local"
DATA = ROOT / "data" / "local"
BASE_URL = tomllib.loads((ROOT / "config" / "sgv_site.toml").read_text(encoding="utf-8"))["base_url"].rstrip("/")
QMI_M, HMI_M = 402.336, 804.672
THIN_CRASHES = 10                      # fewer crashes than this within half a mile: keep the page out of Google...
THIN_COVER, THIN_PART = .5, 30         # ...or fewer than 30 when less than half of the circle is inside our cities
AM, PM = 128, 256                      # flag bits on the road rows (weekdays 6 to 9 AM, 3 to 7 PM)
KID = 8
# wording, not findings (on top of sgv_city_pages.FIXED)
WORDS = [r"\b7 to 9 AM\b", r"\b6 to 9 AM\b", r"\b3 to 7 PM\b", r"\b2 to 6 PM\b", r"\b6 AM to 9 PM\b", r"\b250 feet\b", r"\b15 mph\b",
         r"\bCode 22358\.4\b", r"\b[23] PM\b", r"\b9 PM\b", r"\bthe (?:10|210|60|605|710)\b"]


# ---------------------------------------------------------------- data checks
def dist_m(la: np.ndarray, lo: np.ndarray, lat: float, lon: float) -> np.ndarray:
    return np.hypot((la - lat) * 110_922, (lo - lon) * 111_320 * math.cos(math.radians(lat)))


def city_points(cities: dict[str, dict]) -> np.ndarray:
    """lat, lon, severity, flags of every crash the city maps show, minus the ones plotted well outside their own city
    (bad coordinates: the school counts drop those too)."""
    out = []
    for d in cities.values():
        rings = [np.array(b).reshape(-1, 2) for b in d["boundary"]]
        for r in d["rows"]:
            if not P.inside(r[0], r[1], d["boundary"]):
                if min(edge_m(ring, r[0], r[1]) for ring in rings) > 201:
                    continue
            out.append(r[:4])
    return np.array(out, float)


def edge_m(ring: np.ndarray, lat: float, lon: float) -> float:
    k = np.array([111_320 * math.cos(math.radians(lat)), 110_922])
    p = (ring - [lon, lat]) * k
    a, b = p[:-1], p[1:]
    ab = b - a
    t = np.clip(-(a * ab).sum(1) / np.maximum((ab ** 2).sum(1), 1e-9), 0, 1)[:, None]
    return float(np.hypot(*(a + t * ab).T).min())


def check_school(s: dict, pts: np.ndarray) -> None:
    """The school's figures must follow from the crash rows on the city maps. A crash within a couple of metres of the
    circle's edge can fall either way (the two counts use different map projections), so those give the count its room."""
    q, h, who = s["q"], s["h"], s["slug"]
    for z in (q, h):
        assert z["after_kid"] <= min(z["after"], z["kid"]) and max(z["after"], z["kid"], z["ksi"]) <= z["n"] and z["killed"] <= z["n"] + 40, who
    assert all(q[k] <= h[k] for k in q), who
    assert h["arrive"] == sum(s["hours"][1:3]) and h["after"] == sum(s["hours"][8:12]) and h["after_kid"] == sum(s["hours_kid"][8:12]), who
    assert sum(s["hours"]) <= h["n"] and all(a >= b for a, b in zip(s["hours"], s["hours_kid"])), who
    if not s["published"]:
        d = dist_m(pts[:, 0], pts[:, 1], s["lat"], s["lon"])
        for z, r in ((q, QMI_M), (h, HMI_M)):
            for key, on in (("n", pts[:, 0] > 0), ("ksi", pts[:, 2] <= 1), ("kid", (pts[:, 3].astype(int) & KID) > 0)):
                lo, hi = int((on & (d <= r - 3)).sum()), int((on & (d <= r + 3)).sum())
                assert lo - 1 <= z[key] <= hi + 1, f"{who}: {key} is {z[key]}, the city maps say {lo} to {hi}"
    for c in s["corners"]:
        assert max(c["wb"], c["ksi"], c["kid"]) <= c["crashes"], who


def check_road(r: dict, cities: dict[str, dict]) -> None:
    f, rows, who = r["figures"], r["rows"], r["slug"]
    count = dict(crashes=len(rows), ksi_crashes=sum(x[2] <= 1 for x in rows), killed=sum(x[6] for x in rows), am=sum(bool(x[3] & AM) for x in rows),
                 pm=sum(bool(x[3] & PM) for x in rows), wb=sum(bool(x[3] & 3) for x in rows))
    for k, v in count.items():
        assert f[k] == v, f"{who}: {k} says {f[k]}, its rows say {v}"
    assert sum(m["crashes"] for m in r["miles"]) == f["crashes"] == sum(c["crashes"] for c in r["by_city"]) + r["stray"], who
    assert sum(m["ksi"] for m in r["miles"]) == f["ksi_crashes"] <= f["ksi"], who
    assert sum(f["by_hour"]) <= f["weekday"] <= f["crashes"] and sum(f["by_hour"][6:9]) == f["am"] and sum(f["by_hour"][15:19]) == f["pm"], who
    assert f["cities"] == len(r["by_city"]) and [c["mile"] for c in r["corners"]] == sorted(c["mile"] for c in r["corners"]), who
    shown = {(x[0], x[1], x[2], x[4], x[6], x[7]) for d in cities.values() for x in d["rows"]}
    lost = [x for x in rows if (x[0], x[1], x[2], x[4], x[6], x[7]) not in shown]
    assert not lost, f"{who}: {len(lost)} crashes aren't on any city map (rerun src/local_pages_data.py)"
    assert all(not re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\b\d{1,2}, \d{4}", x[4]) for x in rows), "exact date"
    assert "temple-city" not in {c["slug"] for c in r["by_city"]}, who


# ---------------------------------------------------------------- maps
class Streets:
    """Every street line we have, as one table of short segments, so a map can grab what's near it."""

    def __init__(self, cities: dict[str, dict]):
        seg, kind, name, self.names = [], [], [], [""]
        ids = {"": 0}

        def add(line, k, nm):
            a = np.array(line).reshape(-1, 2)
            for p, q in zip(a[:-1], a[1:]):
                seg.append((*p, *q))
                kind.append(k)
                name.append(nm)
        for d in cities.values():
            for m in d["major"]:
                if m["n"] not in ids:
                    ids[m["n"]] = len(self.names)
                    self.names.append(m["n"])
                for ln in m["l"]:
                    add(ln, 1, ids[m["n"]])
            for k, lines in ((0, d["minor"]), (2, d["freeway"])):
                for ln in lines:
                    add(ln, k, 0)
        for f in json.loads((DATA / "temple-city-streets.geojson").read_text(encoding="utf-8"))["features"]:
            p = f["properties"]
            k = 2 if p["highway"] == "motorway" else 1 if p["highway"] in ("primary", "secondary", "tertiary") else 0
            nm = title_road(p["name"].split(" / ")[0]) if k == 1 and p["name"] else ""
            if nm not in ids:
                ids[nm] = len(self.names)
                self.names.append(nm)
            add([v for xy in f["geometry"]["coordinates"] for v in xy], k, ids[nm])
        self.seg, self.kind, self.name = np.array(seg), np.array(kind), np.array(name)


def title_road(s: str) -> str:
    return " ".join(w.capitalize() if not re.match(r"\d", w) else w.lower() for w in s.split())


SIZE, R = 800, 372          # the drawing is 800 wide; half a mile = 372


def rings_of(L: I.Lang) -> str:
    """The two distance labels on the drawing: its only words. Translated pages put them over the shared drawing."""
    c = SIZE / 2
    return "".join(f'<text x="{c:.0f}" y="{y:.0f}" class="mi">{I.esc(L.a(k))}</text>' for k, y in (("school.quarter_mile", c - R / 2 - 9), ("school.half_mile", c - R - 9)))


def school_map(s: dict, st: Streets, pts: np.ndarray, L: I.Lang) -> str:
    """The half-mile circle as one drawing: streets, a dot per spot with crashes (bigger = more), the corners to watch."""
    kx, ky = 111_320 * math.cos(math.radians(s["lat"])) * R / HMI_M, 110_922 * R / HMI_M
    c = SIZE / 2
    X, Y = lambda lo: c + (lo - s["lon"]) * kx, lambda la: c - (la - s["lat"]) * ky
    a = np.column_stack([X(st.seg[:, 0]), Y(st.seg[:, 1]), X(st.seg[:, 2]), Y(st.seg[:, 3])])
    lim = R + 12
    near = (np.maximum(a[:, 0], a[:, 2]) > c - lim) & (np.minimum(a[:, 0], a[:, 2]) < c + lim) & (np.maximum(a[:, 1], a[:, 3]) > c - lim) & (np.minimum(a[:, 1], a[:, 3]) < c + lim)
    a, kind, name = np.round(a[near]).astype(int), st.kind[near], st.name[near]
    paths = {}
    for k in (0, 1, 2):
        d, last, seen = [], None, set()
        for x1, y1, x2, y2 in a[kind == k].tolist():
            if (x1, y1) == (x2, y2) or (x1, y1, x2, y2) in seen:
                last = (x2, y2) if (x1, y1) == last else last
                continue
            seen.add((x1, y1, x2, y2))
            d.append(f"L{x2} {y2}" if last == (x1, y1) else f"M{x1} {y1}L{x2} {y2}")
            last = (x2, y2)
        paths[k] = "".join(d)
    # street names: along each main street's longest straight run inside the circle
    marks = [(X(k["lon"]), Y(k["lat"])) for k in s["corners"]] + [(c, c)]
    labels, boxes = [], []
    best: dict[int, tuple] = {}
    for (x1, y1, x2, y2), nm in zip(a[kind == 1].tolist(), name[kind == 1].tolist()):
        n = math.hypot(x2 - x1, y2 - y1)
        for f in (.5, .25, .75):
            mx, my = x1 + (x2 - x1) * f, y1 + (y2 - y1) * f
            half = len(st.names[nm]) * 6.2
            if nm and n * .95 > half and math.hypot(mx - c, my - c) + half * .8 < R and (nm not in best or n > best[nm][0]) \
                    and all(math.hypot(mx - u, my - v) > half + 26 for u, v in marks):
                best[nm] = (n, mx, my, math.degrees(math.atan2(y2 - y1, x2 - x1)), half)
                break
    for nm, (n, x, y, t, half) in sorted(best.items(), key=lambda kv: -kv[1][0]):
        if all(math.hypot(x - u, y - v) > (half + w) * .8 for u, v, w in boxes) and len(boxes) < 7:
            boxes.append((x, y, half))
            t = t - 180 if t > 90 else t + 180 if t < -90 else t
            labels.append(f'<text transform="translate({x:.0f} {y:.0f}) rotate({t:.0f})" dy="-9">{html.escape(st.names[nm])}</text>')
    near = dist_m(pts[:, 0], pts[:, 1], s["lat"], s["lon"]) <= HMI_M
    spots: dict[tuple, int] = {}
    for la, lo in pts[near, :2].tolist():
        k = (round(X(lo) / 3) * 3, round(Y(la) / 3) * 3)
        spots[k] = spots.get(k, 0) + 1
    dots = ["", "", ""]
    for (x, y), n in sorted(spots.items()):
        dots[0 if n == 1 else 1 if n < 6 else 2] += f"M{x} {y}h0"
    pins = "".join(f'<g class="pn" transform="translate({X(k["lon"]):.0f} {Y(k["lat"]):.0f})"><circle r="21"/><text dy=".36em">{i}</text></g>'
                   for i, k in reversed(list(enumerate(s["corners"], 1))))
    clip = f'<clipPath id="hc"><circle cx="{c:.0f}" cy="{c:.0f}" r="{R}"/></clipPath>'
    return (f'<symbol id="hmap" viewBox="0 0 {SIZE} {SIZE}">{clip}<circle class="ld" cx="{c:.0f}" cy="{c:.0f}" r="{R}"/><g clip-path="url(#hc)">'
            f'<path class="s2" d="{paths[2]}"/><path class="s0" d="{paths[0]}"/><path class="s1" d="{paths[1]}"/>'
            + "".join(f'<path class="d{i}" d="{d}"/>' for i, d in enumerate(dots) if d) +
            f'</g><circle class="rg" cx="{c:.0f}" cy="{c:.0f}" r="{R}"/><circle class="rg" cx="{c:.0f}" cy="{c:.0f}" r="{R / 2:.0f}"/>'
            f'<g class="lb">{"".join(labels)}{rings_of(L) if L.en else ""}</g>'
            f'{pins}<path class="sc" d="M{c:.0f} {c - 17:.0f}l17 17l-17 17l-17 -17z"/></symbol>')


# local.css colors the drawing by class name. A file of its own can't see those rules, only the page's color variables (they pass
# through <use>), so the same looks are written on the parts themselves.
MAP_LOOK = {"ld": "fill:var(--ld)", "s0": "fill:none;stroke:var(--s0);stroke-width:2", "s1": "fill:none;stroke:var(--s1);stroke-width:5", "s2": "fill:none;stroke:var(--s2);stroke-width:14",
            "d0": "fill:none;stroke:var(--d0);stroke-width:9", "d1": "fill:none;stroke:var(--d1);stroke-width:13", "d2": "fill:none;stroke:var(--d2);stroke-width:21",
            "rg": "fill:none;stroke:var(--rg);stroke-width:1.6;stroke-dasharray:2 8", "sc": "fill:var(--sc);stroke:var(--ha);stroke-width:4",
            "lb": "font:500 21px/1 var(--sans);fill:var(--tx);text-anchor:middle;paint-order:stroke;stroke:var(--ha);stroke-width:6px;stroke-linejoin:round",
            "pn": "font:700 25px/1 var(--sans);text-anchor:middle"}


def map_file(out: Path, slug: str, symbol: str) -> str:
    """The drawing as a file every translated copy of the page points at, instead of four more copies of it."""
    s = re.sub(r'class="(\w+)"', lambda m: f'style="{MAP_LOOK[m[1]]};stroke-linecap:round;stroke-linejoin:round"', symbol)
    s = s.replace('<circle r="21"/>', '<circle r="21" style="fill:var(--pin);stroke:var(--ha);stroke-width:4"/>').replace('<text dy=".36em">', '<text dy=".36em" style="fill:var(--pt)">')
    return P.asset(out, "assets/maps", slug, "svg", f'<svg xmlns="http://www.w3.org/2000/svg">{s}</svg>')


def near_line(line: list[float], lat: float, lon: float) -> float:
    return edge_m(np.array(line).reshape(-1, 2), lat, lon)


# ---------------------------------------------------------------- rendering
class Compiled(BytecodeCache):
    """Compile each template once, not once per page."""
    kept: dict[str, bytes] = {}

    def load_bytecode(self, bucket) -> None:
        if bucket.key + bucket.checksum in self.kept:
            bucket.bytecode_from_string(self.kept[bucket.key + bucket.checksum])

    def dump_bytecode(self, bucket) -> None:
        self.kept[bucket.key + bucket.checksum] = bucket.bytecode_to_string()


def env_for(ctx: dict, L: I.Lang) -> Environment:
    e = P.env_for(ctx, L)
    e.bytecode_cache = Compiled()
    e.loader = FileSystemLoader([str(SRC), str(P.SRC)])
    e.globals["base_url"] = BASE_URL
    return e


def checked(page: str, ctx: dict, where: str, L: I.Lang) -> int:
    for w in WORDS if L.en else ():
        page = re.sub(w, "", page)
    return P.check_page(page, ctx, f"{L.slug}/{where}", L)


def mi(feet: float) -> str:
    return I.Miles(feet)


def and_list(xs: list[str]) -> str:
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1] if xs else ""


def school_context(s: dict, period: dict, cities: dict[str, dict], roads: list[dict]) -> dict:
    s = dict(s, **period)
    s["corners"] = [dict(k, rank=i, far=mi(k["feet"])) for i, k in enumerate(s["corners"], 1)]
    s["cover_pct"] = round(100 * s["cover"])
    s["top_hour"] = max(s["hours"]) or 1
    here = [c for c in cities.values() if c["name"] in s["cities"] and c["figures"]["unmapped"]]
    s["missing"] = [dict(city=c["name"], none=c["figures"]["unmapped"], all=c["figures"]["crashes"]) for c in here]
    s["low_list"] = [dict(city=k, years=P.years_text(v), many=len(v) > 1) for k, v in sorted(s["low"].items())]
    s["roads"] = [dict(slug=r["slug"], title=r["title"]) for r in roads if any(near_line(g["line"], s["lat"], s["lon"]) <= HMI_M for g in r["legs"])]
    s["url"] = f"{BASE_URL}/schools/{s['slug']}/"
    s["thin"] = s["h"]["n"] < THIN_CRASHES or (s["cover"] < THIN_COVER and s["h"]["n"] < THIN_PART)
    return s


def school_pages(out: Path, data: dict, cities: dict[str, dict], roads: list[dict], js: str, langs: list[I.Lang]) -> tuple[list[dict], int]:
    pts, st = city_points(cities), Streets(cities)
    tc = temple_city_points()
    period = dict(first=data["first"], last=data["last"])
    css, total, done = P.small_css("app.css") + small("local.css"), 0, []
    titles: dict[str, int] = {}
    for raw in data["schools"]:
        titles[f"{raw['name']}, {raw['city_name']}"] = titles.get(f"{raw['name']}, {raw['city_name']}", 0) + 1
    assert max(titles.values()) == 1, [t for t, k in titles.items() if k > 1]
    for raw in data["schools"]:
        check_school(raw, pts)
        s = school_context(raw, period, cities, roads)
        h, url = s["h"], ""
        for L in langs:
            if L.en:        # the drawing is part of the page; the translations share one file of it and add their own two labels
                drawing = dict(map=Markup(school_map(s, st, np.vstack([pts, tc]), L)), map_url="", rings="")
            else:
                url = url or map_file(out, s["slug"], school_map(s, st, np.vstack([pts, tc]), L))
                drawing = dict(map="", map_url=url, rings=Markup(f'<g class="lb">{rings_of(L)}</g>'))
            town = L.city(s["city_name"])
            page = env_for(s, L).get_template("school.html.j2").render(
                s=s, **P.look_of(out, L, css), scripts=[P.strings(out, L), js], **drawing,
                qr=Markup(segno.make(f"{BASE_URL}{L.prefix}/schools/{s['slug']}/", error="m").svg_inline(scale=3, border=2, dark="#000", light="#fff")),
                title=L.a("school.title", school=s["name"], city=town),
                description=L.a("school.description_partial" if s["cover"] < 0.9 else "school.description", h["n"], n=L.show(h["n"]), school=s["name"], city=town,
                                first=L.show(s["first"]), last=L.show(s["last"])))
            total += checked(page, s, s["slug"], L)
            P.save(out, L, f"schools/{s['slug']}", page)
        done.append(s)
    return done, total


def temple_city_points() -> np.ndarray:
    """Temple City's own published crash map (TIMS). Drawn as dots near the schools there; never added to our totals."""
    s = (P.SITE / "map" / "index.html").read_text(encoding="utf-8")
    d, _ = json.JSONDecoder().raw_decode(s[s.index('"crashes":{') + len('"crashes":'):])
    return np.array([r[:4] for r in d["rows"] if int(re.search(r"\d{4}", r[4])[0]) >= 2016], float)


def school_index(out: Path, schools: list[dict], js: str, langs: list[I.Lang]) -> int:
    by = {}
    for i, s in enumerate(schools):
        by.setdefault(s["city_name"], []).append(dict(s, i=i))
    ctx = dict(schools=[dict(near=s["h"]["n"], kid=s["h"]["after_kid"]) for s in schools], total=len(schools), n_cities=len(by),
               first=schools[0]["first"], last=schools[0]["last"], by_city={s[0]["city"]: len(s) for s in by.values()})
    total = 0
    for L in langs:
        page = env_for(ctx, L).get_template("schools.html.j2").render(
            cities=[dict(slug=v[0]["city"], name=k, schools=v) for k, v in sorted(by.items())], **P.look_of(out, L, P.small_css("app.css") + small("local.css")),
            scripts=[P.strings(out, L), js], title=L.a("schools.title"),
            description=L.a("schools.description", schools=L.show(len(schools)), cities=L.show(len(by))))
        total += checked(page, ctx, "schools", L)
        P.save(out, L, "schools", page)
    return total


AREA = {"temple-city": "Temple City"}


def road_context(r: dict, cities: dict[str, dict], out: Path) -> dict:
    r = dict(r)
    name = lambda a: cities[a]["name"] if a in cities else AREA.get(a, a)
    f = r["figures"]
    ours = [g for g in r["legs"] if g["area"] in cities]
    r["from"], r["to"] = name(ours[0]["area"]), name(ours[-1]["area"])
    ends = [r["legs"][0]["area"], r["legs"][-1]["area"]]
    r["reach"] = [name(a) for a in ends]
    r["corners"] = [dict(k, rank=i, name=k["title"], score=None, city=and_list([cities[c]["name"] for c in k["cities"]]), towns=[cities[c]["name"] for c in k["cities"]],
                         url=k["url"] if k["url"] and (out / k["url"].strip("/") / "index.html").exists() else None) for i, k in enumerate(r["corners"], 1)]
    r["low"] = [dict(city=c["name"], years=P.years_text(c["low"]), many=len(c["low"]) > 1) for c in r["by_city"] if c["low"]]
    # how much of the road we have crash data for
    r["blank"] = [g for g in r["legs"] if g["area"] not in cities]
    r["tc_miles"] = round(sum(g["miles"] for g in r["blank"] if g["area"] == "temple-city"), 1)
    r["out_miles"] = round(sum(g["miles"] for g in r["blank"] if g["area"] == "outside"), 1)
    r["break_miles"] = round(sum(g["miles"] for g in r["blank"] if g["area"] == "break"), 1)
    r["have"] = round(sum(g["miles"] for g in ours), 1)
    top, strip, prev = max(m["crashes"] for m in r["miles"]), [], None
    for i, m in enumerate(r["miles"], 1):
        lines = []
        for p in m["parts"]:
            if p["area"] != prev:
                lines.append(p["area"])
                prev = p["area"]
        # a road weaving along a border names each city once, unless there's a stretch without records in between
        lines = [a for j, a in enumerate(lines) if a not in lines[j + 1:] or any(b not in cities for b in lines[j + 1:len(lines) - lines[::-1].index(a)])]
        off = sum(p["b"] - p["a"] for p in m["parts"] if p["area"] not in cities)
        stops = ", ".join(f"var(--{'on' if p['area'] in cities else 'off'}) {100 * p['a']:.0f}% {100 * p['b']:.0f}%" for p in m["parts"])
        strip.append(dict(mile=i, i=i - 1, crashes=m["crashes"], ksi=m["ksi"], w=round(100 * m["crashes"] / top, 1), long=m["long"], stops=stops, off=off,
                          enter=[dict(area=a, name=name(a), known=a in cities) for a in lines]))
    r["strip"] = strip
    r["busiest"] = max(range(len(r["miles"])), key=lambda i: r["miles"][i]["crashes"])
    r["busy"] = dict(mile=r["busiest"] + 1, crashes=top)
    r["pct"] = dict(am=round(100 * f["am"] / f["weekday"]), pm=round(100 * f["pm"] / f["weekday"]))
    r["peak"] = f["by_hour"].index(max(f["by_hour"]))
    r["url"] = f"{BASE_URL}/commute/{r['slug']}/"
    return r


def road_js(r: dict, cities: dict[str, dict]) -> dict:
    """What crashmap.js draws: the same shape as a city's data file. The road is the lit street; other main streets nearby
    give it context."""
    lines = [np.array(g["line"]).reshape(-1, 2) for g in r["legs"]]
    allp = np.vstack(lines)
    lo0, la0, lo1, la1 = *(allp.min(0) - .006), *(allp.max(0) + .006)
    touch = [c for c in cities if any(g["area"] == c for g in r["legs"])]
    major, own = [], {n for n in r["names"]}
    seen = set()
    for c in cities.values():
        for m in c["major"]:
            keep = []
            for ln in m["l"]:
                a = np.array(ln).reshape(-1, 2)
                if m["n"] in own or tuple(ln) in seen or m["c"] == "tertiary":
                    continue
                if ((a[:, 0] > lo0) & (a[:, 0] < lo1) & (a[:, 1] > la0) & (a[:, 1] < la1)).any():
                    seen.add(tuple(ln))
                    keep.append(ln)
            if keep:
                major.append(dict(n=m["n"], c="tertiary" if m["c"] == "secondary" else "secondary", l=keep))
    major.append(dict(n=r["title"], c="primary", l=[g["line"] for g in r["legs"] if g["area"] in cities]))
    for a, label in (("temple-city", "Temple City: not included yet"), ("outside", "No data here"), ("break", "No street by this name")):
        for g in r["legs"]:
            if g["area"] == a and g["miles"] >= .3:
                major.append(dict(n=label, c="gap", l=[g["line"]]))
    return dict(name=r["title"], slug=r["slug"], hot=r["title"], rows=r["rows"], who=r["who"], places=r["places"],
                boundary=[b for c in touch for b in cities[c]["boundary"]], major=major, minor=[], freeway=[],
                corners=[{k: c[k] for k in ("name", "rank", "city", "crashes", "ksi", "wb", "url", "lat", "lon")} for c in r["corners"]],
                corridors=[], schools=[], view=[round(float(v), 5) for v in (la0 + .003, lo0 + .003, la1 - .003, lo1 - .003)])


def road_pages(out: Path, roads: list[dict], cities: dict[str, dict], schools: list[dict], libs: list[str], js: str, langs: list[I.Lang]) -> tuple[list[dict], int]:
    total, done = 0, []
    for raw in roads:
        check_road(raw, cities)
        r = road_context(raw, cities, out)
        f = r["figures"]
        r["schools"] = sorted((dict(slug=s["slug"], name=s["name"], city=s["city_name"], near=s["h"]["n"]) for s in schools
                               if not s["thin"] and any(near_line(g["line"], s["lat"], s["lon"]) <= QMI_M for g in r["legs"] if g["area"] in cities)),
                              key=lambda s: s["name"])
        data = P.asset(out, "data", f"road-{r['slug']}", "js", "window.CITY=" + json.dumps(road_js(r, cities), separators=(",", ":"), ensure_ascii=False) + ";\n")
        P.words_known(r)
        for L in langs:
            page = env_for(r, L).get_template("road.html.j2").render(
                r=r, F=f, **P.look_of(out, L, P.small_css("vendor/leaflet.css", "app.css") + small("local.css")), scripts=[P.strings(out, L), libs[0], data, libs[1], js],
                title=L.a("road.title", road=r["title"], **{"from": L.city(r["from"]), "to": L.city(r["to"])}),
                description=L.a("road.description", crashes=L.show(f["crashes"]), road=r["title"], first=L.show(r["first"]), last=L.show(r["last"]), cities=L.show(f["cities"])))
            total += checked(page, r, r["slug"], L)
            P.save(out, L, f"commute/{r['slug']}", page)
        done.append(r)
    ctx = dict(roads=[dict(crashes=r["figures"]["crashes"], miles=r["figures"]["miles"], cities=r["figures"]["cities"], am=r["figures"]["am"], pm=r["figures"]["pm"])
                      for r in done], total=len(done), first=done[0]["first"], last=done[0]["last"])
    for L in langs:
        page = env_for(ctx, L).get_template("commute.html.j2").render(
            roads=done, svg=Markup(roads_map(done, cities, L)), **P.look_of(out, L, P.small_css("app.css") + small("local.css")), scripts=[P.strings(out, L), js],
            title=L.a("commute.title"), description=L.a("commute.description", n=L.show(len(done)), **dict(zip("abc", (r["title"] for r in done)))))
        total += checked(page, ctx, "commute", L)
        P.save(out, L, "commute", page)
    return done, total


def roads_map(roads: list[dict], cities: dict[str, dict], L: I.Lang) -> str:
    """All the roads over the city shapes. Each road is a link."""
    rings = [b for c in cities.values() for b in c["boundary"]] + P.temple_city_outline()
    pts = np.vstack([np.array(g["line"]).reshape(-1, 2) for r in roads for g in r["legs"]])
    lo0, la0, lo1, la1 = *(pts.min(0) - .012), *(pts.max(0) + .012)
    k = math.cos(math.radians(34.1))
    sc = 1000 / ((lo1 - lo0) * k)
    xy = lambda a: [(round((x - lo0) * k * sc), round((la1 - y) * sc)) for x, y in np.array(a).reshape(-1, 2).tolist()]
    H = round((la1 - la0) * sc)

    def path(a, close=False):
        p = [q for i, q in enumerate(xy(a)) if i == 0 or q != xy(a[:2 * i])[-1]] if len(a) < 40 else xy(a)[:: 2 if close else 1]
        return "M" + "L".join(f"{x} {y}" for x, y in p) + ("Z" if close else "")
    land = "".join(f'<path d="{path(b, True)}"/>' for b in rings)
    out = []
    for r in roads:
        on = "".join(path(g["line"]) for g in r["legs"] if g["area"] in cities)
        off = "".join(path(g["line"]) for g in r["legs"] if g["area"] not in cities)
        href = L.u(f"/commute/{r['slug']}/")
        out.append(f'<a href="{href}" tabindex="-1" data-road="{r["slug"]}"><path class="hit" d="{on}"/><path class="off" d="{off or "M0 0"}"/><path class="on" d="{on}"/></a>')
    return f'<svg viewBox="0 0 1000 {H}" aria-hidden="true" focusable="false"><g class="rl">{land}</g><g class="rr">{"".join(out)}</g></svg>'


def small(name: str) -> Markup:
    s = (SRC / name).read_text(encoding="utf-8")
    return Markup("\n" + re.sub(r"\n\s*", "\n", re.sub(r"/\*.*?\*/", "", s, flags=re.S)).strip())


# ---------------------------------------------------------------- the whole site: canonical links, share images, sitemap
def finish(out: Path, cities: dict[str, dict], schools: list[dict], roads: list[dict], langs: list[I.Lang] | None = None) -> dict:
    """Runs last, over every page: its canonical address, its share image, the same page in other languages, and which pages Google
    should skip. Translated pages use the English share image: no second set of pictures (upload limit), and no Chinese font needed."""
    langs = langs or [I.english()]
    locale = {L.slug: L.locale for L in langs}
    import share_cards as cards
    img: dict[str, str] = {}

    def card(key: str, *a) -> str:
        name = f"og/{key}.png"
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(cards.card(*a))
        return f"{BASE_URL}/{name}"
    n = lambda v: f"{v:,}"
    span = f"{schools[0]['first']} to {schools[0]['last']}"
    for s in schools:
        h = s["h"]["n"]
        img[f"schools/{s['slug']}"] = card(f"schools/{s['slug']}", n(h), f"{'crash' if h == 1 else 'crashes'} that hurt someone within half a mile of", s["name"],
                                       f"{s['city_name']}, {span}{', partial records' if s['cover'] < 0.9 else ''}")
    for r in roads:
        img[f"commute/{r['slug']}"] = card(f"commute/{r['slug']}", n(r["figures"]["crashes"]), "crashes that hurt someone on", r["title"], f"{r['from']} to {r['to']}, {span}")
    for slug, c in cities.items():
        f = c["figures"]            # its own months: Temple City starts a year before the others
        img[slug] = card(f"city/{slug}", n(f["crashes"]), "crashes that hurt someone on city streets in", c["name"], f"{f['first']} to {f['last']}")
    chp = [c for c in cities.values() if not c["say"]["tims"]]       # the home total leaves Temple City's source out
    img["schools"] = card("schools", n(len(schools)), "San Gabriel Valley schools:", "Crashes near your school", span)
    img["commute"] = card("commute", n(len(roads)), "San Gabriel Valley roads:", "Crashes on your commute", span)
    img[""] = card("home", n(sum(c["figures"]["crashes"] for c in chp)), "crashes that hurt someone in", "San Gabriel Valley", f"{len(chp)} cities, {span}")
    thin = {f"schools/{s['slug']}" for s in schools if s["thin"]}
    both = {"", "schools", "commute", *cities, *(f"schools/{s['slug']}" for s in schools), *(f"commute/{r['slug']}" for r in roads)}      # pages in every language
    urls, titles = [], {}
    for p in sorted(out.rglob("*.html")):
        path = p.parent.relative_to(out).as_posix().strip(".") if p.name == "index.html" else None
        t = p.read_text(encoding="utf-8")
        t = re.sub(r'\n?<meta property="og:(?:image|url)[^>]*>|\n?<link rel="canonical"[^>]*>|\n?<meta name="robots"[^>]*>', "", t)
        if path is None:            # 404
            tags = '<meta name="robots" content="noindex">'
        else:
            url = f"{BASE_URL}/{path + '/' if path else ''}"
            lang, page = I.split(path)
            pic = img.get(page) or img.get(page.split("/")[0]) or img[""]
            tags = (f'<link rel="canonical" href="{url}"><meta property="og:url" content="{url}"><meta property="og:image" content="{pic}">'
                    '<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">')
            if page in both:
                tags += I.alternates(BASE_URL, page, langs) + (f'<meta property="og:locale" content="{locale[lang]}">' if lang != "en" else "")
            if page in thin:
                tags += '<meta name="robots" content="noindex">'
            else:
                urls.append(url)
            titles.setdefault(re.search(r"<title>(.*?)</title>", t, flags=re.S)[1], []).append((lang, page))
            t = t.replace('<meta name="twitter:card" content="summary">', '<meta name="twitter:card" content="summary_large_image">')
        assert t.count("</head>") == 1, p
        p.write_text(t.replace("</head>", tags + "</head>"), encoding="utf-8", newline="\n")
    new = [v for v in titles.values() if len({x for x, _ in v}) < len(v) and any(x.startswith(("schools", "commute")) for _, x in v)]
    assert not new, f"two pages with one title: {new[:3]}"
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                                     + "".join(f"<url><loc>{u}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8", newline="\n")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {BASE_URL}/sitemap.xml\n", newline="\n")
    return dict(urls=len(urls), noindex=len(thin) * len(langs), images=len(img))


def build(out: Path, cities: dict[str, dict], langs: list[I.Lang] | None = None) -> tuple[list[dict], list[dict]]:
    """cities: what sgv_city_pages.build() returned (their pages are written already), minus Temple City: these counts leave it out."""
    assert not any(c["say"]["tims"] for c in cities.values()), "Temple City's source doesn't mix with these counts"
    langs = langs or [I.english()]
    data = json.loads((DATA / "schools.json").read_text(encoding="utf-8"))
    roads = sorted((json.loads(f.read_text(encoding="utf-8")) for f in (DATA / "roads").glob("*.json")), key=lambda r: -r["figures"]["crashes"])
    js = P.asset(out, "assets", "local", "js", (SRC / "local.js").read_text(encoding="utf-8"))
    libs = ["/" + f.relative_to(out).as_posix() for k in ("leaflet", "crashmap") for f in (out / "assets").glob(f"{k}.*.js")]
    listed = json.loads((P.SRC / "schools.json").read_text(encoding="utf-8"))
    kids = {s["slug"]: s["kids"] for v in listed.values() for s in v}
    assert kids == {s["slug"]: s["h"]["after_kid"] for s in data["schools"]}, "the city pages and the school pages disagree"
    old = {p.name for p in (P.SITE / "schools").iterdir() if p.is_dir()}
    assert old == set(kids), "a school page would disappear"
    schools, a = school_pages(out, data, cities, roads, js, langs)
    b = school_index(out, schools, js, langs)
    roads, c = road_pages(out, roads, cities, schools, libs, js, langs)
    print(f"local pages: {len(schools)} schools ({sum(s['thin'] for s in schools)} noindex), {len(roads)} roads, in {len(langs)} language(s), {a + b + c} numbers on them match the data")
    return schools, roads
