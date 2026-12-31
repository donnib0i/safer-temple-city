"""Safer SGV, design A: one template + one data file per city -> /<city>/ and the home page.

    build_sgv_site.py calls build(); nothing here is run by hand.

Data in:  data/sgv/<slug>.js  (src/city_map_data.py; same records as the ranked lists)
          data/sgv/temple-city.js  (src/temple_city_public.py; another source and date range, marked "tims". It gets the
          same page minus what its published data doesn't have, and is never added to the other cities' totals)
          site_src/sgv_city/schools.json (scripts/sgv_schools.py)
Every sentence comes from site_src/sgv_i18n/ (scripts/sgv_i18n.py), so the same template makes every language.
Every number on a page is printed by n('path.in.the.data'), which leaves a data-n="path" mark in the HTML.
check_page() then reads the finished HTML back and fails the build if a marked number differs from the data, or if
there's a number in the text with no mark (a typed one). check_data() recounts the figures from the crash rows first.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import re
import sys
from pathlib import Path
from statistics import median

from jinja2 import Environment, FileSystemLoader, select_autoescape
from markupsafe import Markup

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "src")]
import sgv_i18n as I
from public_place import public_place
from sgv_city_check import low_years, page_rows

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site_src" / "sgv_city"
DATA = ROOT / "data" / "sgv"
SITE = ROOT / "site"
TOP_CORNERS, TOP_STREETS, TOP_SCHOOLS = 6, 5, 6
CELL_M = 200                       # home map: crashes are pooled into squares this wide
SMALL = 20                         # under this many, give counts, not percentages
WALKBIKE, DARK, AFTER = 3, 64, 32  # flag bits in each crash row
# numbers that are wording, not findings
FIXED = [r"\b(?:3|2) to 6 PM\b", r"\b7 PM to 6 AM\b", r"\b(?:12|6) AM\b", r"\b(?:6|11) PM\b", r"\bAge 65\+", r"\b17 or younger\b",
         r"\bwithin 250 feet\b", r"\babout \d+ feet\b"]


# ---------------------------------------------------------------- data
def load(js: Path) -> dict:
    return json.loads(js.read_text(encoding="utf-8").removeprefix("window.CITY=").rstrip().rstrip(";"))


def check_data(d: dict) -> None:
    """The page figures must follow from the crash rows the map draws (plus the crashes with no location)."""
    f, rows = d["figures"], d["rows"]
    un = f["crashes"] - f["mapped"]
    assert f["mapped"] == len(rows) and un == f["unmapped"] >= 0, "mapped"
    for c in d["corners"] + d["corridors"]:
        assert c["ksi"] <= c["crashes"] <= f["crashes"], c["name"]
    assert all(not re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\b\d{1,2}, \d{4}", r[4]) for r in rows), "exact date"
    house = [p for p in d["places"] if public_place(p) != p]
    assert not house, f"house number shown: {house[:3]} (run src/public_place.py on the data file)"
    if d.get("tims"):
        return check_tims(f, rows)
    assert sum(f["by_year"]) == f["crashes"] and len(f["by_year"]) == len(f["years"]), "by_year"
    assert sum(f["by_hour"]) <= f["crashes"], "by_hour"
    assert f["killed"] + f["serious"] == f["ksi"] <= f["hurt"] and f["wb_ksi"] <= f["wb_hurt"] <= f["hurt"], "people"
    assert f["ksi_crashes"] <= f["ksi"] and f["dark_ksi"] <= f["dark"] and f["dark_ksi"] <= f["ksi_crashes"], "severe"
    on_map = dict(killed=sum(r[6] for r in rows), ksi_crashes=sum(r[2] <= 1 for r in rows),
                  dark=sum(bool(r[3] & DARK) for r in rows), after=sum(bool(r[3] & AFTER) for r in rows),
                  dark_ksi=sum(r[2] <= 1 and bool(r[3] & DARK) for r in rows))
    for k, v in on_map.items():     # every one is on the map, or among the crashes without a location
        assert v <= f[k] and (k == "killed" or f[k] - v <= un), f"{k}: {v} on the map, {f[k]} on the page, {un} unmapped"
    for i, y in enumerate(f["years"]):
        assert 0 <= f["by_year"][i] - sum(r[9] == y for r in rows) <= un, y


def check_tims(f: dict, rows: list) -> None:
    """Temple City: everything but the published totals (crashes, killed, serious) is an exact recount of the mapped crashes."""
    severe = [r for r in rows if r[2] <= 1]
    on_map = dict(killed_mapped=sum(r[6] for r in rows), fatal_crashes=sum(r[2] == 0 for r in rows), serious_crashes=sum(r[2] == 1 for r in rows),
                  ksi_crashes=len(severe), wb=sum(bool(r[3] & WALKBIKE) for r in rows), wb_ksi_crashes=sum(bool(r[3] & WALKBIKE) for r in severe),
                  after=sum(bool(r[3] & AFTER) for r in rows), by_year=[sum(r[9] == y for r in rows) for y in f["years"]], by_hour=by_hour(rows))
    for k, v in on_map.items():
        assert f[k] == v, f"{k}: {v} on the map, {f[k]} on the page"
    assert sum(f["by_year"]) == sum(f["by_hour"]) == f["mapped"], "a crash with no year or hour"
    assert f["killed_mapped"] <= f["killed"] and f["killed"] + f["serious"] == f["ksi"] >= f["ksi_crashes"], "people"
    assert "dark" not in f and not any(r[3] & DARK for r in rows), "Temple City has no after-dark record: don't show one"


def words_known(d: dict) -> None:
    """The crash cards translate who was in a crash word by word, in the browser: every word in the data must be in the catalogue."""
    said = {re.sub(r"^\d+ ", "", w) for s in d["who"] for w in s.split(", ")}
    assert said <= I.PARTIES.keys() | I.COLLISIONS.keys(), f"{d['slug']}: no translation key for {sorted(said - I.PARTIES.keys() - I.COLLISIONS.keys())}"


def by_hour(rows: list) -> list[int]:
    """'Jan 2015 · 4 PM–5 PM' -> hour 16."""
    h = [re.search(r"· (\d+) ([AP])M", r[4]) for r in rows]
    h = [int(m[1]) % 12 + 12 * (m[2] == "P") for m in h]
    return [h.count(i) for i in range(24)]


def inside(lat: float, lon: float, rings: list) -> bool:
    hit = False
    for b in rings:
        j = len(b) - 2
        for i in range(0, len(b), 2):
            if (b[i + 1] > lat) != (b[j + 1] > lat) and lon < (b[j] - b[i]) * (lat - b[i + 1]) / (b[j + 1] - b[i + 1]) + b[i]:
                hit = not hit
            j = i
    return hit


def locate(name: str, d: dict) -> tuple[float, float] | None:
    """A ranked corner's point: where the police reports naming that corner sit. If the name fits two places (streets that
    meet twice), '(west end)' and so on picks one. No report names it: where the two streets' lines come closest."""
    end = re.search(r" \((\w+) end\)$", name)
    parts = re.sub(r" \(\w+ end\)$", "", name).split(" & ")
    spots: dict[tuple, int] = {}
    for r in d["rows"]:
        near = re.fullmatch(r"(.+), (\d+) ft \w+ of (.+)", d["places"][r[5]])
        if near and int(near[2]) > 50:
            continue
        at = [near[1], near[3]] if near else d["places"][r[5]].split(" & ")
        if sum(p in at for p in parts) >= 2 and inside(r[0], r[1], d["boundary"]):
            spots[(r[0], r[1])] = spots.get((r[0], r[1]), 0) + 1
    if spots:
        if end:
            key = {"west": lambda s: s[1], "east": lambda s: -s[1], "south": lambda s: s[0], "north": lambda s: -s[0]}[end[1]]
            edge = min(spots, key=key)
            spots = {s: n for s, n in spots.items() if metres(s, edge) < 300}
        return max(spots, key=spots.get)
    pts = [[(ln[i + 1], ln[i]) for m in d["major"] if m["n"] == p for ln in m["l"] for i in range(0, len(ln), 2)] for p in parts]
    pts = [p for p in pts if p]
    if len(pts) >= 2 and not end:
        a, b = min(((a, b) for a in pts[0] for b in pts[1]), key=lambda t: metres(*t))
        if metres(a, b) < 40:
            return a
    return None


def metres(a: tuple, b: tuple) -> float:
    return math.hypot((a[0] - b[0]) * 111_200, (a[1] - b[1]) * 111_200 * math.cos(math.radians(a[0])))


def view(d: dict) -> list[float]:
    """What the map opens on: where the crashes are, not the empty hills some cities include. [s, w, n, e]"""
    pts = [r for r in d["rows"] if inside(r[0], r[1], d["boundary"])]
    out = []
    for k in (0, 1):
        v = sorted(p[k] for p in pts)
        cut = len(v) // 200
        lo, hi = v[cut], v[-1 - cut]
        edge = [x for b in d["boundary"] for x in b[1 - k::2]]
        pad = .05 * (hi - lo) + .001
        out.append((max(lo - pad, min(edge)), min(hi + pad, max(edge))))
    return [round(x, 5) for x in (out[0][0], out[1][0], out[0][1], out[1][1])]


def under_counted(by_year: dict[int, int], starred: bool) -> list[int]:
    """low_years(), minus dips that are just chance: 8 crashes in a town that usually has 12 says nothing about the
    records. A city the comparison table already marks (*) keeps every low year, so the two pages agree."""
    full = [n for y, n in by_year.items() if 2016 <= y <= 2025 and y not in (2020, 2021)]
    mid = median(full)
    return [y for y in low_years(by_year) if starred or mid - by_year[y] > 2 * math.sqrt(mid)]


def years_text(ys: list[int]) -> str:
    return I.Years(ys)


def context(d: dict, schools: dict, pages: dict) -> dict:
    """The data file + what's worked out from it. The template and the check both read this."""
    f, tims = d["figures"], bool(d.get("tims"))
    site_city = SITE / ("risk" if tims else f"sgv/{d['slug']}")
    row = pages[d["slug"]] if not tims else dict(starred=False)     # that table counts Temple City from CHP records, like every other city
    corners = [dict(c, rank=i + 1) for i, c in enumerate(d["corners"][:TOP_CORNERS])]
    table = row.get("crashes")               # the published comparison table, 2017-25
    gap = table is not None and table != sum(n for y, n in zip(f["years"], f["by_year"]) if 2017 <= y <= 2025)
    listed = (site_city / "index.html").read_text(encoding="utf-8")
    for c in corners:
        at = (c["lat"], c["lon"]) if c.get("lat") else locate(c["name"], d)     # sgv_corner_points.py, else the reports
        c["lat"], c["lon"] = at if at else (None, None)
        c["url"] = f"/{d['slug']}/{c['slug']}/" if c["slug"] and (site_city / c["slug"] / "index.html").exists() else None
        m = re.search(rf'/{re.escape(c["slug"] or "?")}/">.*?</td><td class="n">[^<]*</td><td class="n hide-s">([\d,]+)<', listed)
        gap |= bool(m) and int(m[1].replace(",", "")) != c["crashes"]
    pct = lambda a, b: round(100 * f[a] / f[b]) if f[b] else 0
    C = dict(d, corners=corners, corridors=sorted((c for c in d["corridors"] if c["crashes"]), key=lambda c: -c["crashes"])[:TOP_STREETS],
             schools=sorted(schools.get(d["slug"], []), key=lambda s: (-s["kids"], s["name"])), view=view(d),
             busiest=f["by_hour"].index(max(f["by_hour"])), low_years=under_counted(dict(zip(f["years"], f["by_year"])), row["starred"]),
             school_first=d.get("school_first", f["first"]),
             outside=sum(not inside(r[0], r[1], d["boundary"]) for r in d["rows"]),
             pct=dict(wb=pct("wb", "mapped"), wb_ksi=pct("wb_ksi_crashes", "ksi_crashes"), after=pct("after", "mapped")) if tims else
             dict(wb_hurt=pct("wb_hurt", "hurt"), wb_ksi=pct("wb_ksi", "ksi"), dark=pct("dark", "crashes"),
                      dark_ksi=pct("dark_ksi", "ksi_crashes")))
    C["low"] = years_text(C["low_years"]) if C["low_years"] else ""
    assert bool(C["low_years"]) >= row["starred"], f"{d['slug']}: the comparison table marks it under-counted, this page doesn't"
    names = [c["name"] for c in C["corridors"]]
    share = sum(any(n in d["places"][r[5]] for n in names) for r in d["rows"]) / len(d["rows"])
    p = C["pct"]
    streets_h = "city.streets_h_most" if share > .5 else "city.streets_h_some"      # catalogue keys: the headline in every language
    if tims:
        C["say"] = dict(tims=True, low=bool(C["low"]), report_gap=gap, streets_h=streets_h, dark_h="city.dark_h_when",
                        wb_more=f["ksi_crashes"] >= SMALL and p["wb_ksi"] > p["wb"])
        return C
    C["say"] = dict(
        tims=False, low=bool(C["low"]), report_gap=gap,
        wb_more=f["ksi"] >= SMALL and p["wb_ksi"] > p["wb_hurt"],
        dark_pct=f["ksi_crashes"] >= SMALL, dark_more=p["dark_ksi"] > p["dark"],
        # headlines are claims too: only say what this city's numbers show
        streets_h=streets_h,
        dark_h="city.dark_h_most" if f["ksi_crashes"] >= SMALL and p["dark_ksi"] > 50
        else "city.dark_h_harm" if f["ksi_crashes"] >= SMALL and p["dark_ksi"] >= p["dark"] + 5
        else "city.dark_h_when")
    return C


# ---------------------------------------------------------------- rendering
def look(ctx: dict, path: str):
    v = ctx
    for k in path.split("."):
        v = v[int(k)] if isinstance(v, list) else v[k]
    return v


def env_for(ctx: dict, L: I.Lang | None = None) -> Environment:
    L = L or I.english()
    e = Environment(loader=FileSystemLoader(SRC), autoescape=select_autoescape(["j2", "html"]), trim_blocks=False)
    e.globals["n"] = lambda path, tag="span", count=0: Markup(
        f'<{tag} data-n="{path}"{" data-count" if count else ""}>{html.escape(L.show(look(ctx, path)))}</{tag}>')
    # street, school and city names. Translated pages say they're English, so a screen reader reads them right
    said = lambda s: "" if L.en or not s.isascii() else ' lang="en"'
    e.globals["name"] = lambda s: Markup(f"<span data-name{said(s)}>{html.escape(L.place(s))}</span>")
    e.globals["kind"] = lambda s: Markup(f"<span data-name>{html.escape(L.kind(s))}</span>")
    e.globals["hours_list"] = lambda hours: L.many([L.a("school.hours_item", hour=L.hour(i + 6), n=L.show(v)) for i, v in enumerate(hours)], last=False)
    e.globals.update(L.globals())
    return e


def check_page(page: str, ctx: dict, where: str, L: I.Lang | None = None) -> int:
    """Read the finished page back. Every marked number = the data; no unmarked numbers. Returns how many were checked.
    Translated pages: digits from the catalogue are stand-ins here (sgv_i18n), so whatever digit is left has no source."""
    L = L or I.english()
    marks = re.findall(r'<(\w+) data-n="([^"]+)"[^>]*>(.*?)</\1>', page, flags=re.S)
    assert len(marks) == page.count("data-n=") > 0, where
    for _, path, shown in marks:
        assert html.unescape(shown) == L.show(look(ctx, path)), f"{where}: {path} shows {shown}, data says {look(ctx, path)}"
    body = page[page.index("<body>"):]
    body = re.sub(r"<(svg|script|style)\b.*?</\1>", " ", body, flags=re.S)
    body = re.sub(r'<(\w+) data-n="[^"]+"[^>]*>.*?</\1>', " ", body, flags=re.S)
    body = re.sub(r"<span data-name[^>]*>.*?</span>|<span class=\"pin\"[^>]*>1</span>", " ", body, flags=re.S)
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", body)))
    for f in FIXED if L.en else ():
        text = re.sub(f, " ", text)
    typed = re.findall(r".{0,30}\d.{0,20}", text)
    assert not typed, f"{where}: a number with no source in the data: {typed[:3]}"
    return len(marks)


def asset(out: Path, folder: str, stem: str, ext: str, body: str) -> str:
    """Write a file with its hash in the name, so browsers can keep it forever."""
    name = f"/{folder}/{stem}.{hashlib.sha256(body.encode()).hexdigest()[:10]}.{ext}"
    (out / folder).mkdir(parents=True, exist_ok=True)
    (out / name.lstrip("/")).write_text(body, encoding="utf-8", newline="\n")
    return name


def small_css(*files: str) -> Markup:
    s = "\n".join((SRC / f).read_text(encoding="utf-8") for f in files)
    return Markup(re.sub(r"\n\s*", "\n", re.sub(r"/\*.*?\*/", "", s, flags=re.S)).strip())


def look_of(out: Path, L: I.Lang, css: str) -> dict:
    """How a page gets its styles. English alone: inside the page. More languages: one shared file for all of them. Every page
    carrying its own copy would take the site past Vercel's 100 MB upload limit."""
    if len(L.built) == 1:
        return dict(css=Markup(css))
    return dict(css_url=asset(out, "assets", "style", "css", f"{css}\n{small_css('langs.css')}"))


def strings(out: Path, L: I.Lang) -> str:
    return asset(out, "assets", f"strings-{L.slug}", "js", L.js())


def save(out: Path, L: I.Lang, path: str, page: str) -> None:
    """path = the page's address without its language, no slashes around it."""
    f = out / L.prefix.strip("/") / path / "index.html"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(L.finish_page(page), encoding="utf-8", newline="\n")


def city_page(out: Path, C: dict, libs: list[str], L: I.Lang | None = None) -> int:
    f, L = C["figures"], L or I.english()
    keep = ("name", "slug", *(["who_label"] if "who_label" in C else []), "rows", "who", "places", "boundary", "major", "minor", "freeway", "corners", "corridors", "schools", "view")
    js = asset(out, "data", C["slug"], "js", "window.CITY=" + json.dumps({k: C[k] for k in keep}, separators=(",", ":"), ensure_ascii=False) + ";\n")
    page = env_for(C, L).get_template("city.html.j2").render(
        C=C, F=f, S=C["say"], **look_of(out, L, small_css("vendor/leaflet.css", "app.css")), top_schools=TOP_SCHOOLS, scripts=[strings(out, L), libs[0], js, libs[1]],
        title=L.a("city.title", city=L.city(C["name"])),
        description=L.a("city.description", crashes=L.show(f["crashes"]), city=L.city(C["name"]), first=L.show(f["first"]), last=L.show(f["last"])))
    checked = check_page(page, C, f"{L.slug}/{C['slug']}", L)
    save(out, L, C["slug"], page)
    return checked


def home_map(cities: dict[str, dict], outlines: dict[str, list]) -> dict:
    """The valley as one SVG: city shapes + crashes pooled into squares. No crash rows, no exact spots."""
    rings = {s: c["boundary"] for s, c in cities.items()} | {s: b for s, b in outlines.items() if s not in cities}
    lon = [x for b in rings.values() for r in b for x in r[::2]]
    # keep the frame on the streets: the hills north of the last crash are empty
    top = max([c["view"][2] for c in cities.values()] + [max(r[1::2]) for s in rings if s not in cities for r in rings[s]])
    lat0 = min(x for b in rings.values() for r in b for x in r[1::2])
    k = math.cos(math.radians(34.1))
    W = 1000
    sc = W / ((max(lon) - min(lon)) * k)
    xy = lambda la, lo: ((lo - min(lon)) * k * sc, (top + .004 - la) * sc)
    H = round((top + .004 - lat0) * sc)
    cell = CELL_M / 111_200
    pool: dict[tuple, list] = {}
    for c in cities.values():
        for r in c["rows"]:
            if inside(r[0], r[1], c["boundary"]):
                key = (math.floor(r[0] / cell), math.floor(r[1] * k / cell))
                p = pool.setdefault(key, [0, 0, 0])
                p[0] += 1; p[1] += r[0]; p[2] += r[1]
    lights = ["", "", "", ""]
    for _, (num, la, lo) in sorted(pool.items()):
        x, y = xy(la / num, lo / num)              # the middle of that square's crashes, so streets read as streets
        lights[0 if num < 4 else 1 if num < 12 else 2 if num < 30 else 3] += f"M{x:.0f} {y:.0f}h0"
    shapes = []
    for slug, b in sorted(rings.items()):
        d, big = "", max(b, key=len)
        for ring in b:
            pts = [xy(ring[i + 1], ring[i]) for i in range(0, len(ring), 2)]
            thin = [p for i, p in enumerate(pts) if i == 0 or i == len(pts) - 1 or math.dist(p, pts[i - 1]) > .8]
            d += "M" + "L".join(f"{x:.0f} {max(y, -40):.0f}" for x, y in thin) + "Z"
        src = [r for r in cities[slug]["rows"] if inside(r[0], r[1], b)] if slug in cities else None
        la = sorted(r[0] for r in src)[len(src) // 2] if src else (min(big[1::2]) + max(big[1::2])) / 2
        lo = sorted(r[1] for r in src)[len(src) // 2] if src else (min(big[::2]) + max(big[::2])) / 2
        x, y = xy(la, lo)
        nm = slug.replace("-", " ").title()
        words = nm.rsplit(" ", 1) if len(nm) > 9 and " " in nm else [nm]
        shapes.append(dict(slug=slug, d=d, x=round(x), y=round(y), lines=words, crashes=slug in cities))
    return dict(w=W, h=H, cities=shapes, lights=lights)


def home_page(out: Path, cities: dict[str, dict], names: dict[str, str], outlines: dict[str, list], langs: list[I.Lang] | None = None) -> int:
    soon = [names[s] for s in sorted(names) if s not in cities]
    apart = {s: c for s, c in cities.items() if c["say"]["tims"]}       # another source, another start: its own line, never in the total
    assert set(apart) <= {"temple-city"}, "only Temple City comes from another source"
    fig = [c["figures"] for s, c in cities.items() if s not in apart]
    assert len({(f["first"], f["last"]) for f in fig}) == 1, "cities cover different months: say so per city, not once"
    ctx = dict(total=dict(crashes=sum(f["crashes"] for f in fig), unmapped=sum(f["unmapped"] for f in fig), cities=len(fig),
                          first=fig[0]["first"], last=fig[0]["last"]),
               cities=[dict(name=names[s], slug=s, crashes=cities[s]["figures"]["crashes"], ksi=cities[s]["figures"]["ksi"],
                            low=cities[s]["say"]["low"], first=cities[s]["figures"]["first"], apart=s in apart) if s in cities else dict(name=names[s], slug=s) for s in sorted(names)])
    if apart:
        t = apart["temple-city"]["figures"]
        ctx["temple"] = dict(crashes=t["crashes"], unmapped=t["unmapped"], first=t["first"], last=t["last"])
    H = home_map(cities, outlines)
    js = asset(out, "assets", "home", "js", (SRC / "home.js").read_text(encoding="utf-8"))
    t = ctx["total"]
    checked = 0
    for L in langs or [I.english()]:
        here = dict(H, soon=[L.city(s) for s in soon], cities=[dict(c, lines=[L.city(names[c["slug"]])]) if c["slug"] in names and L.city(names[c["slug"]]) != names[c["slug"]] else c
                                                               for c in H["cities"]])
        page = env_for(ctx, L).get_template("home.html.j2").render(
            H=here, cities=ctx["cities"], temple=ctx.get("temple"), **look_of(out, L, small_css("app.css")), scripts=[strings(out, L), js], cell_ft=round(CELL_M * 3.281 / 50) * 50,
            title=L.a("home.title"),
            description=L.a("home.description", crashes=L.show(t["crashes"]), cities=L.show(t["cities"]), first=L.show(t["first"]), last=L.show(t["last"])))
        checked += check_page(page, ctx, f"{L.slug}/home", L)
        save(out, L, "", page)
    return checked


def temple_city_outline() -> list:
    """The city line only, from the published Temple City map (for maps that leave its crashes out: another source, TIMS)."""
    s = (SITE / "map" / "index.html").read_text(encoding="utf-8")
    g, _ = json.JSONDecoder().raw_decode(s[re.search(r'"boundary": ?', s).end():])
    out = []
    for ft in g["features"]:
        polys = [ft["geometry"]["coordinates"]] if ft["geometry"]["type"] == "Polygon" else ft["geometry"]["coordinates"]
        out += [[v for pt in p[0] for v in pt[:2]] for p in polys]
    return out


def build(out: Path, names: dict[str, str], data: Path = DATA, langs: list[I.Lang] | None = None) -> dict[str, dict]:
    """Write /<city>/ for every city with a data file, then /, in every language of langs. Old ranked lists must already be at /<city>/corners/."""
    schools = json.loads((SRC / "schools.json").read_text(encoding="utf-8"))
    pages = page_rows()
    for f in (SRC / "fonts").glob("*.woff2"):
        (out / "fonts" / f.name).write_bytes(f.read_bytes())
    libs = [asset(out, "assets", "leaflet", "js", re.sub(r"\n//# sourceMappingURL=.*", "", (SRC / "vendor/leaflet.js").read_text(encoding="utf-8"))),
            asset(out, "assets", "crashmap", "js", (SRC / "crashmap.js").read_text(encoding="utf-8"))]
    langs = langs or [I.english()]
    cities, checked = {}, 0
    for js in sorted(data.glob("*.js")):
        d = load(js)
        assert d["slug"] == js.stem and js.stem in names, js
        check_data(d)
        cities[js.stem] = C = context(d, schools, pages)
        words_known(d)
        checked += sum(city_page(out, C, libs, L) for L in langs)
        off = [c["name"] for c in C["corners"] if not c["lat"]] + [f"{c['name']} (no report page)" for c in C["corners"] if not c["url"]]
        if off:
            print(f"  {C['name']}: not placed or no report: {', '.join(off)}")
    checked += home_page(out, cities, names, {"temple-city": temple_city_outline()}, langs)
    print(f"design A: {len(cities)} city pages + home in {len(langs)} language(s), {checked} numbers on them match the data")
    return cities
