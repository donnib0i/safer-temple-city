"""Numbers for the school pages (/schools/<school>/) and the road pages (/commute/<road>/) of Safer SGV.

    ../safer-temple-city/.venv/Scripts/python.exe -X utf8 src/local_pages_data.py [schools] [roads]

In:  the crash records of 20 cities (config/cities/*.toml -> ../safer-sgv-wt, not in git), config/roads.toml,
     data/sgv/<city>.js (the rows the city maps already publish), site/schools/ (the published briefs)
Out: data/local/schools.json and data/local/roads/<slug>.json. Counts, places and the same crash rows the city maps show
     (month + hour, never a date, report number or house number). These are committed; building the site needs nothing else.

Temple City comes from another source (TIMS, on the Mac) and is never added in here:
  roads    that stretch is marked "not included yet"
  schools  the 21 whose half-mile circle touches Temple City keep the figures of their published brief, which were
           counted on the Mac from both sources. Their page names both.
"""
from __future__ import annotations

import html
import json
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path

import geopandas as gpd
import networkx as nx
import numpy as np
import pandas as pd
from shapely.geometry import Point

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts")]

import build_map as bm
import corridors as K
import risk_model as rm
import risk_report as rr
import safe_routes as sr
import sgv_city_pages as pages

OUT = ROOT / "data" / "local"
TC_STREETS = OUT / "temple-city-streets.geojson"
FT, MILE = 2229, 5280.0
ON_ROAD_FT = 250.0                    # same reach the corner counts use
BREAK_FT, BREAK_MIN_FT = 300.0, 1500.0
SEE_FT = 60.0                         # a road running along a city line belongs to the city this close to it
ARRIVE, LEAVE = (7, 8), (14, 15, 16, 17)            # weekdays 7 to 9 AM and 2 to 6 PM
AM, PM = (6, 7, 8), (15, 16, 17, 18)                # weekdays 6 to 9 AM and 3 to 7 PM
AM_BIT, PM_BIT = 128, 256             # added to the flags of the published rows
TOP_WATCH, TOP_CORNERS = 3, 8
NOT_A_CORNER = re.compile(r"FREEWAY|EXPRESSLANE|\bRAMP\b|BUSWAY")
# These streets cross twice, 1.7 miles apart, and most reports don't say which crossing. Those crashes count as location
# unknown (Dante, Dec 30 2026), so both ends run low and neither is named as a corner to watch or a top corner.
UNSURE_CORNERS = {("irwindale", frozenset({"ARROW HWY", "LIVE OAK AVE"}))}
SAME_CORNER_FT = 150.0                # an intersection on a city line is in both cities' files


def slugs() -> list[str]:
    return [s for s in rm.all_slugs() if not s.startswith("temple-city") and (rm.load_city(s).processed / "crashes.parquet").exists()]


def published_text(name: str) -> str:
    return (ROOT / "site" / name).read_text(encoding="utf-8")


# ---------------------------------------------------------------- shared frames
def crashes(slug: str) -> pd.DataFrame:
    """One city's crashes, each with the row its city map shows (None when there's no usable location)."""
    P = rm.load_city(slug).processed
    c = pd.read_parquet(P / "crashes.parquet")
    d = pages.load(pages.DATA / f"{slug}.js")
    plot = c[c["lat"].notna() & ~c["coord_outlier"]].copy()
    plot["sev"] = plot["collision_severity_desc"].map({s[0]: i for i, s in enumerate(bm.SEVERITY)})
    plot = plot.sort_values(["sev", "collision_datetime"], ascending=[False, True])      # city_map_data.py's order
    assert len(plot) == len(d["rows"]) and len(c) == d["figures"]["crashes"], f"{slug}: data/sgv is from another download"
    for (_, r), row in zip(plot.iterrows(), d["rows"]):
        assert row[0] == round(float(r["lat"]), 6) and row[1] == round(float(r["lon"]), 6) and row[2] == r["sev"], slug
    rows = pd.Series([r[:5] + [d["places"][r[5]], r[6], r[7], d["who"][r[8]], r[9]] for r in d["rows"]], index=plot.index)
    c["row"] = rows.reindex(c.index)
    c["city"] = slug
    pts = gpd.GeoSeries(gpd.points_from_xy(c["lon"], c["lat"]), crs=4326).to_crs(FT)
    c["x"], c["y"] = pts.x.to_numpy(), pts.y.to_numpy()
    m = rm.load_frames(rm.load_city(slug))["crashes"].set_index("CASE_ID")["intersection_id"]
    c["corner"] = c["CASE_ID"].map(m)
    v = pd.read_parquet(P / "victims.parquet", columns=["CASE_ID", "victim_age", "is_injured", "is_killed", "is_ksi"])
    v = v[v["is_injured"] | v["is_killed"]]
    c["kid"] = c["CASE_ID"].isin(v.loc[v["victim_age"].astype(float) <= sr.KID_MAX, "CASE_ID"])
    per = v.groupby("CASE_ID").agg(p_ksi=("is_ksi", "sum"), p_killed=("is_killed", "sum"))
    for k in per:
        c[k] = c["CASE_ID"].map(per[k]).fillna(0).astype(int)
    c["wb"] = c["is_pedestrian"].astype(bool) | c["is_bicycle"].astype(bool)
    c["is_weekday"] = c["is_weekday"].astype("boolean").fillna(False).astype(bool)
    return c


def corners(slug: str, c: pd.DataFrame) -> pd.DataFrame:
    """Every intersection the city's risk list scores: place, streets, and the crashes matched to it (within 250 ft)."""
    it = rm.load_frames(rm.load_city(slug))["inters"].copy()
    it = it[["intersection_id", "name", "street_names", "highest_class", "lat", "lon", "x_ft", "y_ft"]]
    g = c[c["corner"].notna()].groupby("corner")
    for k, s in dict(crashes=g.size(), wb=g["wb"].sum(), ksi=g["is_ksi"].sum(), kid=g["kid"].sum()).items():
        it[k] = it["intersection_id"].map(s).fillna(0).astype(int)
    it = it[[not any(NOT_A_CORNER.search(n) for n in names) for names in it["street_names"]]].copy()
    it = it[[(slug, frozenset(n)) not in UNSURE_CORNERS for n in it["street_names"]]].copy()
    it["city"] = slug
    it["title"] = it["name"].map(rr.title_name)       # the same wording (and web address) as the printable reports
    return it


def report_url(slug: str, title: str) -> str | None:
    s = rr.slugify(title)
    return f"/{slug}/{s}/" if (ROOT / "site" / "sgv" / slug / s / "index.html").exists() else None


def outlines() -> dict:
    out = {s: gpd.read_file(next(rm.load_city(s).processed.glob("*_boundary.geojson"))).to_crs(FT).union_all() for s in slugs()}
    from shapely.geometry import Polygon
    tc = [Polygon(list(zip(r[::2], r[1::2]))) for r in pages.temple_city_outline()]
    out["temple-city"] = gpd.GeoSeries(tc, crs=4326).to_crs(FT).union_all()
    return out


def fetch_temple_city_streets() -> None:
    """Street lines only, from OpenStreetMap, so roads and school maps don't go blank inside Temple City. Run once."""
    import intersections as ix
    ix.ox.settings.use_cache, ix.ox.settings.cache_folder = True, str(ROOT / "cache")
    b = ix.get_boundary()
    poly = b.to_crs(FT).buffer(1500).to_crs(4326).union_all()
    g = ix.build_streets(ix.get_graph(poly), b, poly)
    g["name"] = g["name"].astype(object).where(g["name"].notna(), None)
    g["osmid"] = g["osmid"].astype(str)
    g.to_crs(4326)[["u", "v", "osmid", "name", "highway", "length_ft", "geometry"]].to_file(TC_STREETS, driver="GeoJSON", COORDINATE_PRECISION=6)
    print(f"{TC_STREETS}: {len(g)} street pieces, {TC_STREETS.stat().st_size / 1e3:.0f} KB")


def streets() -> gpd.GeoDataFrame:
    g = [gpd.read_file(TC_STREETS).assign(city="temple-city")] + [gpd.read_file(rm.load_city(s).processed / "streets.geojson").assign(city=s) for s in slugs()]
    return pd.concat(g, ignore_index=True).to_crs(FT)


def low_text(slug: str) -> list[int]:
    f = pages.load(pages.DATA / f"{slug}.js")["figures"]
    return pages.under_counted(dict(zip(f["years"], f["by_year"])), pages.page_rows()[slug]["starred"])


# ---------------------------------------------------------------- roads
def area_finder(bounds: dict):
    """(x, y) -> the city that spot is in, 'temple-city', or 'outside' (county areas and cities we have no data for)."""
    def area(x: float, y: float) -> str:
        p = Point(x, y)
        d = {s: b.distance(p) for s, b in bounds.items()}
        s = min(d, key=d.get)
        return s if d[s] <= SEE_FT else "outside"
    return area


def trim(legs: list[dict]) -> tuple[float, float]:
    """The page starts and ends inside a city we have data for (or Temple City), not in the streets just past the line.
    A scrap at the end that's shorter than the break before it isn't the same road any more."""
    legs = list(legs)
    for end, beyond in ((0, 1), (-1, -2)):
        while legs[end]["area"] in ("outside", "break") or (
                len(legs) > 2 and legs[beyond]["area"] == "break" and size(legs[end]) < size(legs[beyond])):
            legs.pop(end)
    return legs[0]["a"], legs[-1]["b"]


def no_false_breaks(legs: list[dict]) -> list[dict]:
    """Next to a stretch we have no streets for, the line is only a straight guess, so clipping a city there says nothing.
    A short break is a missing piece on the map, not a break in the road."""
    out: list[dict] = []
    for i, r in enumerate(legs):
        a = r["area"]
        if a == "break":
            near = {legs[j]["area"] for j in (i - 1, i + 1) if 0 <= j < len(legs)}
            a = "outside" if "outside" in near else legs[i - 1]["area"] if size(r) < BREAK_MIN_FT and i else a
        if out and out[-1]["area"] == a:
            out[-1]["b"] = r["b"]
        else:
            out.append(dict(r, area=a))
    return out


def size(r: dict) -> float:
    return r["b"] - r["a"]


def road(slug: str, spec: dict, S: gpd.GeoDataFrame, C: pd.DataFrame, X: pd.DataFrame, area, names_of: dict) -> dict:
    names = set(spec["names"])
    only = {k: set(v) for k, v in spec.get("only", {}).items()}
    cities = set(spec["cities"]) if "cities" in spec else None

    def in_scope(city: str, which: set[str]) -> bool:
        return (cities is None or city in cities) and any(city in only.get(n, {city}) for n in which)

    q = S[[in_scope(c, {k for k in names if K.has_name(n, {k})}) and "CANYON" not in str(n) for n, c in zip(S["name"], S["city"])]]
    q = q.drop_duplicates(["u", "v", "osmid"])
    line = K.centerline([(r.u, r.v, r.geometry) for r in q.itertuples()], spec["axis"], spec.get("max_gap", 2) * MILE)
    street = q.union_all()

    def leg(x: float, y: float) -> str:         # inside our cities, but no street with this name here: the road breaks off
        a = area(x, y)
        return "break" if a not in ("outside", "temple-city") and street.distance(Point(x, y)) > BREAK_FT else a
    line = K.Line(line.cut(*trim(K.runs(line, leg))))
    legs = no_false_breaks(K.runs(line, leg))

    also = names | set(spec.get("also", []))
    hit = [in_scope(c, {k for k in also if K.says(p, {k}) or K.says(s, {k})})
           for p, s, c in zip(C["primary_rd_clean"], C["secondary_rd_clean"], C["city"])]
    c = C[hit].copy()
    at = [line.at(x, y) if x == x else (np.nan, np.nan) for x, y in zip(c["x"], c["y"])]
    c["ft"], c["off"] = [t[0] for t in at], [t[1] for t in at]
    # beyond the ends of the line everything projects onto the end point, so "off" also drops what's past the end
    on = c[(c["off"] <= ON_ROAD_FT) & c["row"].notna()].sort_values("ft")
    here = sorted({r["area"] for r in legs} - {"outside", "temple-city", "break"})      # the cities it runs through
    nowhere = c[c["row"].isna()]

    n_mi = int(np.ceil(line.feet / MILE - .05))
    miles = []
    for i in range(n_mi):
        a, b = i * MILE, line.feet if i == n_mi - 1 else (i + 1) * MILE
        m = on[(on["ft"] >= a) & ((on["ft"] < b) | (i == n_mi - 1))]
        parts = [dict(area=r["area"], a=round((max(a, r["a"]) - a) / (b - a), 3), b=round((min(b, r["b"]) - a) / (b - a), 3))
                 for r in legs if r["b"] > a and r["a"] < b]
        miles.append(dict(crashes=len(m), ksi=int(m["is_ksi"].sum()), parts=parts, long=round((b - a) / MILE, 1)))
    assert sum(m["crashes"] for m in miles) == len(on), slug

    # corners on this road: the road's name is one of the streets, and it sits on the line
    k = X[[any(n in names for n in s) for s in X["street_names"]]].copy()
    k["at"] = [line.at(x, y) for x, y in zip(k["x_ft"], k["y_ft"])]
    k = k[[t[1] <= ON_ROAD_FT for t in k["at"]]]
    k["ft"] = [t[0] for t in k["at"]]
    k = same_corners(k, names)
    top = sorted(sorted(k, key=lambda r: (-r["crashes"], r["title"]))[:TOP_CORNERS], key=lambda r: r["ft"])

    wk = on[on["is_weekday"]]
    hours = wk["hour"].dropna().astype(int).value_counts().reindex(range(24), fill_value=0).astype(int).tolist()
    rows, places, who = [], sorted({r[5] for r in on["row"]}), sorted({r[8] for r in on["row"]})
    for r, w, h in zip(on["row"], on["is_weekday"], on["hour"]):
        bits = r[3] + (AM_BIT if w and h in AM else 0) + (PM_BIT if w and h in PM else 0)
        rows.append(r[:3] + [bits, r[4], places.index(r[5]), r[6], r[7], who.index(r[8]), r[9]])
    f = dict(crashes=len(on), noplace=len(nowhere), ksi_crashes=int(on["is_ksi"].sum()), killed=int(on["p_killed"].sum()),
             ksi=int(on["p_ksi"].sum()), wb=int(on["wb"].sum()), weekday=len(wk), am=int(wk["hour"].isin(AM).sum()),
             pm=int(wk["hour"].isin(PM).sum()), by_hour=hours, miles=round(line.feet / MILE, 1), cities=len(here))
    geo = lambda g: [round(v, 5) for xy in gpd.GeoSeries([g.simplify(8)], crs=FT).to_crs(4326).iloc[0].coords for v in xy]
    side = lambda s: dict(sn=("south", "north"), we=("west", "east"))[spec["axis"]][s]
    return dict(
        slug=slug, title=spec["title"], names=[rr.title_road(n) for n in spec["names"]], axis=spec["axis"], start=side(0), end=side(1), figures=f,
        first="Jan 2016", last=f"{C['collision_datetime'].max():%b %Y}",
        legs=[dict(area=r["area"], miles=round((r["b"] - r["a"]) / MILE, 1), line=geo(line.cut(r["a"], r["b"])),
                   crashes=int(((on["ft"] >= r["a"]) & (on["ft"] < r["b"] + (r is legs[-1]))).sum())) for r in legs],
        stray=int((~on["city"].isin(here)).sum()),         # on the road, but filed by a city it doesn't run through
        by_city=[dict(slug=s, name=names_of[s], crashes=int((on["city"] == s).sum()), low=low_text(s)) for s in here],
        miles=miles, corners=[{k: v for k, v in r.items() if k != "ft"} | dict(mile=round(r["ft"] / MILE, 1)) for r in top],
        rows=rows, places=places, who=who)


def same_corners(k: pd.DataFrame, names: set[str]) -> list[dict]:
    """One entry per corner: a corner on a city line is in two files, each with the crashes its own police reported."""
    out: list[dict] = []
    for r in k.sort_values("crashes", ascending=False).to_dict("records"):
        cross = {n for n in r["street_names"] if n not in names}
        twin = next((o for o in out if np.hypot(o["x"] - r["x_ft"], o["y"] - r["y_ft"]) <= SAME_CORNER_FT and r["city"] not in o["cities"]
                     and cross & o["cross"]), None)
        if twin:
            for f in ("crashes", "wb", "ksi", "kid"):
                twin[f] += int(r[f])
            twin["cities"].append(r["city"])
        elif cross:
            out.append(dict(title=r["title"], cross=cross, cities=[r["city"]], x=r["x_ft"], y=r["y_ft"], ft=r["ft"], lat=round(r["lat"], 6),
                            lon=round(r["lon"], 6), url=report_url(r["city"], r["title"]), **{f: int(r[f]) for f in ("crashes", "wb", "ksi", "kid")}))
    for o in out:
        o["at"] = " & ".join(rr.title_road(n) for n in sorted(o["cross"]))
        del o["cross"], o["x"], o["y"]
    return out


def names_by_slug() -> dict:
    return {s: rm.load_city(s).name for s in slugs()} | {"temple-city": "Temple City"}


def make_roads(C: pd.DataFrame, X: pd.DataFrame, S: gpd.GeoDataFrame, bounds: dict) -> None:
    cfg = tomllib.loads((ROOT / "config" / "roads.toml").read_text(encoding="utf-8"))
    rule = cfg.pop("rule")
    area, nm = area_finder(bounds), names_by_slug()
    all_ = [road(s, spec, S, C, X, area, nm) for s, spec in cfg.items()]
    fits = lambda r: r["figures"]["miles"] >= rule["min_miles"] and r["figures"]["cities"] >= rule["min_cities"]
    all_.sort(key=lambda r: -r["figures"]["crashes"])
    keep = [r for r in all_ if fits(r)][:rule["top_n"]]
    folder = OUT / "roads"
    folder.mkdir(parents=True, exist_ok=True)
    for f in folder.glob("*.json"):
        f.unlink()
    for r in keep:
        (folder / f"{r['slug']}.json").write_text(json.dumps(r, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    table = [dict(slug=r["slug"], title=r["title"], miles=r["figures"]["miles"], cities=r["figures"]["cities"],
                  crashes=r["figures"]["crashes"], page=r in keep) for r in all_]
    (OUT / "roads_considered.json").write_text(json.dumps(dict(rule=rule, roads=table), indent=1) + "\n", encoding="utf-8", newline="\n")
    for r in all_:
        f = r["figures"]
        print(f"{'PAGE' if r in keep else '  - '} {r['title']:26} {f['miles']:5} mi  {f['cities']} cities  {f['crashes']:5} on it, {f['noplace']:3} no place, "
              f"{f['ksi_crashes']} severe, am {f['am']} pm {f['pm']}, stray {r['stray']}")
        print("       " + " > ".join(f"{x['area']} {x['miles']}" for x in r["legs"]))


# ---------------------------------------------------------------- schools
def brief(slug: str) -> dict:
    """The published one-page brief, read back: where it is and every count in its table and hour chart."""
    s = published_text(f"schools/{slug}/index.html")
    text = lambda x: re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x))).strip()
    where = re.search(r'<p class="where">(.*?)<br>(.*?)</p>', s, flags=re.S)
    table = re.search(r'<table class="t num".*?<tbody>(.*?)</tbody>', s, flags=re.S)[1]
    keys = ["n", "ksi", "after", "kid", "after_kid", "kid_wb", "wb_ksi", "killed"]
    trs = [[int(text(t).replace(",", "")) for t in re.findall(r'<td class="n">(.*?)</td>', tr)] for tr in re.findall(r"<tr.*?</tr>", table, flags=re.S)]
    assert len(trs) == len(keys), slug
    hrs = {h: (0, 0) for h in range(6, 21)}
    for h, ap, n, k in re.findall(r"<title>(\d+) (AM|PM): (\d+) crashes, (\d+) hurt a kid</title>", s):
        hrs[int(h) % 12 + (12 if ap == "PM" else 0)] = (int(n), int(k))
    cover = re.search(r"Only (\d+)% of the ½-mile circle \((\d+)%", s)
    src = re.search(r"reported in (.*?)\.\s", text(s[s.index("<b>Data.</b>"):]))[1]
    return dict(about=text(where[1]), address=text(where[2]).split(" · ")[0], q=dict(zip(keys, [t[0] for t in trs])),
                h=dict(zip(keys, [t[1] for t in trs])), hours=[hrs[h][0] for h in range(6, 21)], hours_kid=[hrs[h][1] for h in range(6, 21)],
                cover_h=int(cover[1]) / 100 if cover else None, cover_q=int(cover[2]) / 100 if cover else None, sources=src)


def temple_city_rows() -> list[list]:
    """The crashes the Temple City map already publishes, from Jan 2016 on like everything else here."""
    s = published_text("map/index.html")
    d, _ = json.JSONDecoder().raw_decode(s[s.index('"crashes":{') + len('"crashes":'):])
    return [r for r in d["rows"] if int(re.search(r"\d{4}", r[4])[0]) >= 2016]


def temple_city_corners(rows: list[list]) -> pd.DataFrame:
    s = published_text("map/index.html")
    i = s.index('"inters":{') + len('"inters":')
    d, _ = json.JSONDecoder().raw_decode(s[i:])
    it = pd.DataFrame([dict(title=r[2], lat=r[0], lon=r[1]) for r in d["rows"]])
    g = gpd.GeoSeries(gpd.points_from_xy(it["lon"], it["lat"]), crs=4326).to_crs(FT)
    p = gpd.GeoSeries(gpd.points_from_xy([r[1] for r in rows], [r[0] for r in rows]), crs=4326).to_crs(FT)
    d = np.hypot(g.x.to_numpy()[:, None] - p.x.to_numpy()[None], g.y.to_numpy()[:, None] - p.y.to_numpy()[None]) <= ON_ROAD_FT
    wb, ksi, kid = (np.array([bool(t(r)) for r in rows]) for t in (lambda r: r[3] & 3, lambda r: r[2] <= 1, lambda r: r[3] & 8))
    it["crashes"], it["wb"], it["ksi"], it["kid"] = d.sum(1), (d & wb).sum(1), (d & ksi).sum(1), (d & kid).sum(1)
    it["x_ft"], it["y_ft"], it["city"], it["highest_class"] = g.x.to_numpy(), g.y.to_numpy(), "temple-city", ""
    it["street_names"] = it["title"].map(lambda t: [x.upper() for x in t.split(" & ")])
    it["intersection_id"] = None
    return it


def walk_graph(S: gpd.GeoDataFrame) -> nx.Graph:
    g = nx.Graph()
    for r in S[~S["highway"].isin(["motorway", "busway"])].drop_duplicates(["u", "v", "osmid"]).itertuples():
        old = g.get_edge_data(r.u, r.v)
        if old is None or r.geometry.length < old["w"]:
            g.add_edge(r.u, r.v, w=r.geometry.length)
        g.nodes[r.u]["xy"], g.nodes[r.v]["xy"] = r.geometry.coords[0], r.geometry.coords[-1]
    return g


def walks(g: nx.Graph, near: gpd.GeoDataFrame, x: float, y: float) -> dict:
    """Feet along the streets from a school's map point to every corner nearby. Starts at the closest street."""
    p = Point(x, y)
    r = near.iloc[near.distance(p).to_numpy().argmin()]
    off, along = r.geometry.distance(p), r.geometry.project(p)
    best: dict = {}
    for n, d0 in ((r.u, along), (r.v, r.geometry.length - along)):
        for m, d in nx.single_source_dijkstra_path_length(g, n, cutoff=1.5 * MILE, weight="w").items():
            best[m] = min(best.get(m, 1e9), d + d0 + off)
    return best


def shed(c: pd.DataFrame, m: np.ndarray) -> dict:
    s = sr.shed(c, m)
    w = c[m & c["is_weekday"].astype(bool).to_numpy()]
    arrive = w["hour"].isin(ARRIVE)
    return s | dict(arrive=int(arrive.sum()), arrive_kid=int((arrive & w["kid"]).sum()))


def make_schools(C: pd.DataFrame, X: pd.DataFrame, S: gpd.GeoDataFrame, bounds: dict) -> None:
    P, _, _ = sr.load_crashes()          # the briefs' own rules: Jan 2016 on, bad coordinates dropped
    P["is_weekday"] = P["is_weekday"].astype("boolean").fillna(False).astype(bool)
    listed = json.loads((ROOT / "site_src/sgv_city/schools.json").read_text(encoding="utf-8"))
    nm = names_by_slug()
    tc_rows = temple_city_rows()
    TX = temple_city_corners(tc_rows)
    X = pd.concat([X, TX], ignore_index=True)
    ours = gpd.GeoSeries([b for s, b in bounds.items() if s != "temple-city"], crs=FT).union_all()
    G = walk_graph(S)
    roads = S[~S["highway"].isin(["motorway", "busway"])]
    px, py, hr = P["x"].to_numpy(), P["y"].to_numpy(), P["hour"].astype(float).to_numpy()
    wk, kid, pc = P["is_weekday"].to_numpy(bool), P["kid"].to_numpy(bool), P["city"].to_numpy()
    xx, xy = X["x_ft"].to_numpy(), X["y_ft"].to_numpy()
    low = {s: low_text(s) for s in slugs()}
    out, diffs = [], Counter()
    for city, rows in listed.items():
        pts = gpd.GeoSeries(gpd.points_from_xy([r["lon"] for r in rows], [r["lat"] for r in rows]), crs=4326).to_crs(FT)
        for r, p in zip(rows, pts):
            b = brief(r["slug"])
            d = np.hypot(px - p.x, py - p.y)
            q, h = d <= sr.QMI, d <= sr.HMI
            circ = p.buffer(sr.HMI, 64)
            touches = bounds["temple-city"].distance(p) < sr.HMI
            rec = dict(slug=r["slug"], name=r["name"], kind=r["kind"], about=b["about"], address=b["address"], city=city, city_name=nm[city],
                       lat=r["lat"], lon=r["lon"], published=touches)
            near = [s for s in bounds if s != "temple-city" and bounds[s].distance(p) < sr.HMI]
            if touches:
                rec |= dict(q=b["q"], h=b["h"] | dict(arrive=sum(b["hours"][x - 6] for x in ARRIVE), arrive_kid=sum(b["hours_kid"][x - 6] for x in ARRIVE)),
                            hours=b["hours"], hours_kid=b["hours_kid"], cover=b["cover_h"] or 1.0)
            else:
                rec |= dict(q=shed(P, q), h=shed(P, h), cover=round(circ.intersection(ours).area / circ.area, 3),
                            hours=[int(((hr == k) & wk & h).sum()) for k in range(6, 21)],
                            hours_kid=[int(((hr == k) & wk & h & kid).sum()) for k in range(6, 21)])
                for k in b["h"]:
                    for z in "qh":
                        diffs[rec[z][k] - b[z][k]] += 1
                    if abs(rec["h"][k] - b["h"][k]) > 3:
                        print(f"  {r['slug']}: {k} {b['h'][k]} in the brief, {rec['h'][k]} now")
            rec["cities"] = sorted((nm[s] for s in (set(pc[h]) if not touches else near)), key=str) + (["Temple City"] if touches else [])
            rec["low"] = {nm[s]: low[s] for s in near if low[s]}
            m = np.hypot(xx - p.x, xy - p.y)
            k = X[m <= sr.HMI].assign(straight=m[m <= sr.HMI])
            ways = walks(G, roads[roads.distance(p) < 2000], p.x, p.y)
            rec["corners"] = watch(k, ways, G, nm)
            rec["n_corners"] = int((k["crashes"] > 0).sum())
            out.append(rec)
    n = sum(diffs.values())
    print(f"schools: {len(out)}, {sum(r['published'] for r in out)} touch Temple City and keep the published figures")
    print(f"recounted vs published brief: {n} figures, difference -> how many: {dict(sorted(diffs.items()))}")
    out.sort(key=lambda r: (r["city"], r["name"]))
    end = P["d"].max()
    (OUT / "schools.json").write_text(json.dumps(dict(first="Jan 2016", last=f"{end:%b %Y}", schools=out), indent=0, ensure_ascii=False) + "\n",
                                      encoding="utf-8", newline="\n")
    # the city pages list the same count per school: keep the two in step
    now = {r["slug"]: r["h"]["after_kid"] for r in out}
    for rows in listed.values():
        for r in rows:
            r["kids"] = now[r["slug"]]
    (ROOT / "site_src/sgv_city/schools.json").write_text(json.dumps(listed, indent=0, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def watch(k: pd.DataFrame, ways: dict, G: nx.Graph, nm: dict) -> list[dict]:
    """The corners to watch: within half a mile, most crashes that hit someone walking or biking, then most crashes.
    One crash isn't a pattern, so a corner needs at least two."""
    out = []
    k = k[k["crashes"] >= 2].sort_values(["wb", "crashes", "straight"], ascending=[False, False, True])
    for r in k.to_dict("records"):
        if any(np.hypot(o["x"] - r["x_ft"], o["y"] - r["y_ft"]) <= SAME_CORNER_FT for o in out):
            continue
        node = r.get("node")
        feet = ways.get(node) if node is not None else None
        good = feet is not None and feet <= 4 * r["straight"] + 1000
        slug = None if r["city"] == "temple-city" else report_url(r["city"], r["title"])
        if r["city"] == "temple-city" and (ROOT / "site/risk" / rr.slugify(r["title"]) / "index.html").exists():
            slug = f"/temple-city/{rr.slugify(r['title'])}/"
        out.append(dict(title=r["title"], city=nm[r["city"]], x=r["x_ft"], y=r["y_ft"], lat=round(r["lat"], 6), lon=round(r["lon"], 6),
                        feet=int(round(feet if good else r["straight"], -1)), walk=good, url=slug,
                        **{f: int(r[f]) for f in ("crashes", "wb", "ksi", "kid")}))
        if len(out) == TOP_WATCH:
            break
    for o in out:
        del o["x"], o["y"]
    return out


def main() -> None:
    what = sys.argv[1:] or ["schools", "roads"]
    OUT.mkdir(parents=True, exist_ok=True)
    if not TC_STREETS.exists():
        fetch_temple_city_streets()
    per = [crashes(s) for s in slugs()]
    C = pd.concat(per, ignore_index=True)
    X = pd.concat([corners(c["city"].iloc[0], c) for c in per], ignore_index=True)
    S, bounds = streets(), outlines()
    if "roads" in what:
        make_roads(C, X, S, bounds)
    if "schools" in what:
        ids = set(S["u"]) | set(S["v"])
        nodes = pd.concat([pd.read_parquet(rm.load_city(s).processed / "intersections.parquet", columns=["intersection_id", "osm_node_ids"])
                           for s in slugs()]).set_index("intersection_id")["osm_node_ids"]
        X["node"] = [next((n for n in nodes.get(i, []) if n in ids), None) for i in X["intersection_id"]]
        make_schools(C, X, S, bounds)


if __name__ == "__main__":
    main()
