"""Build the public crash map + Las Tunas fact sheet (Safer Temple City).

Inputs  (data/processed/): crashes.parquet, crashes_matched.parquet, intersection_crash_counts.parquet,
                           victims.parquet, streets.geojson, temple_city_boundary.geojson
                           optional: schools.parquet, bus_stops.parquet (toggleable, off by default)
Outputs (outputs/)       : temple_city_crash_map.html   (one file: Leaflet, data and CSS inlined. Only map
                                                         tiles and the Inter webfont load online; offline it
                                                         falls back to the system font)
                           las_tunas_summary.md

Run:  .venv/bin/python src/build_map.py

Every number shown on the map or in the fact sheet is computed here from the processed data.
The only constants are external reference values (TIMS's own intersection counts, used as a
check) and display choices (colors, sizes).

Las Tunas corridor definition (used in both outputs): a crash is on the corridor when the
officer-reported PRIMARY or SECONDARY road is Las Tunas Dr (after the name cleaning in
load_data.py, plus the one record typed "LAS TUNAS OLIVE", which sits 18 ft from
Las Tunas & Temple City Blvd). A spatial cross-check (within 250 ft of the OSM Las Tunas
centerline) is printed when the script runs.

Basemap: the brief asked for CARTO Positron, but CARTO's keyless tile endpoint now serves
"API KEY REQUIRED" placeholder tiles. The map uses Esri World Light Gray Canvas (keyless,
works from file://), which is the closest light, neutral equivalent.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

import folium
import geopandas as gpd
import networkx as nx
import pandas as pd
from branca.element import Element, MacroElement
from jinja2 import Environment, FileSystemLoader, Template

import audience
import i18n

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
OUT = ROOT / "outputs"
VENDOR = ROOT / "cache" / "vendor"

MAP_HTML = OUT / "temple_city_crash_map.html"  # English; other languages: map_path(lang)
PANEL_DIR = ROOT / "site_src" / "map_panel"     # side-panel text, one template per language
SUMMARY_MD = OUT / "las_tunas_summary.md"

LAS_TUNAS = "LAS TUNAS DR"
LAS_TUNAS_ALIASES = {"LAS TUNAS DR", "LAS TUNAS OLIVE"}
MATCH_RADIUS_FT = 250
SPATIAL_CHECK_FT = 250
BOUNDARY_BUFFER_FT = 300
P1 = (2015, 2021)  # "before" period used in the counts table
# TIMS's published counts for its top 3 intersections (external reference, used as a check).
TIMS_REFERENCE = {
    "LAS TUNAS DR & ENCINITA AVE": 39,
    "LAS TUNAS DR & TEMPLE CITY BLVD": 37,
    "LAS TUNAS DR & ROSEMEAD BLVD": 33,
}

VENDOR_FILES = {
    "leaflet.js": "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js",
    "leaflet.css": "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css",
    "leaflet-heat.js": "https://cdn.jsdelivr.net/npm/leaflet.heat@0.2.0/dist/leaflet-heat.js",
}

# Severity, most severe first. Colorblind-safe sequence (dark red -> orange -> light orange -> gray-blue);
# used for dots, legend, popups and panel alike.
SEVERITY = [
    # (TIMS collision_severity_desc, label, fill, radius px, text color on fill)
    ("Fatal", "Fatal", "#7a0019", 8.0, "#ffffff"),
    ("Severe injury", "Severe injury", "#e66101", 6.2, "#ffffff"),
    ("Other visible injury", "Visible injury", "#fdb863", 4.2, "#3a2a00"),
    ("Complaint of pain", "Complaint of pain", "#9fb3c8", 3.5, "#1d2b3a"),
]
PED_RING = "#111827"
BIKE_RING = "#1f5fbf"
LT_COLOR = "#1f5fbf"
ACCENT = "#4b2991"
KSI_COLORS = ["#dcd9ec", "#a59cd0", "#6a51a3", "#3f007d"]  # 0 / 1 / 2-3 / 4+ KSI crashes
KSI_LABELS = ["0", "1", "2–3", "4+"]

FAVICON = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
           "<rect width='32' height='32' rx='8' fill='#4b2991'/>"
           "<circle cx='16' cy='16' r='9.5' fill='none' stroke='#fff' stroke-width='2' opacity='.55'/>"
           "<circle cx='16' cy='16' r='5.5' fill='#fdb863'/></svg>")
LAYERS_ICON = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='#1d2329' "
               "stroke-width='1.8' stroke-linejoin='round'><path d='M12 3 2.5 8 12 13l9.5-5z'/>"
               "<path d='m2.5 12.5 9.5 5 9.5-5' opacity='.55'/><path d='m2.5 16.5 9.5 5 9.5-5' opacity='.3'/></svg>")


# ----------------------------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------------------------
def map_path(lang: str) -> Path:
    return MAP_HTML if lang == "en" else OUT / f"temple_city_crash_map.{lang}.html"


def vendor(name: str) -> str:
    """Return a vendored asset, downloading it once into cache/vendor/ if missing."""
    p = VENDOR / name
    if not p.exists():
        VENDOR.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(VENDOR_FILES[name], timeout=30) as r:
            p.write_bytes(r.read())
    return p.read_text()


def svg_uri(svg: str) -> str:
    return "data:image/svg+xml," + urllib.parse.quote(svg)


def fmt(n) -> str:
    return f"{int(n):,}"


def pct(a, b, d=1) -> str:
    return f"{100 * a / b:.{d}f}%" if b else "n/a"


def title_road(s) -> str:
    if s is None or s is pd.NA or (isinstance(s, float) and pd.isna(s)):
        return ""
    return " ".join(w if w == "&" else w.capitalize() for w in str(s).split())


def title_name(name: str) -> str:
    return " & ".join(title_road(p) for p in str(name).split(" & "))


def round_coords(obj, nd=6):
    if isinstance(obj, (list, tuple)):
        if obj and isinstance(obj[0], (int, float)):
            return [round(float(x), nd) for x in obj]
        return [round_coords(o, nd) for o in obj]
    return obj


def gdf_to_geojson(gdf: gpd.GeoDataFrame) -> dict:
    feats = []
    for geom in gdf.geometry:
        g = geom.__geo_interface__
        feats.append({"type": "Feature", "properties": {},
                      "geometry": {"type": g["type"], "coordinates": round_coords(g["coordinates"])}})
    return {"type": "FeatureCollection", "features": feats}


def md_table(df: pd.DataFrame, left: int = 1) -> str:
    """Markdown table; the first `left` columns are left-aligned, the rest right-aligned."""
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |",
             "|" + "|".join(":---" if i < left else "---:" for i in range(len(cols))) + "|"]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join(fmt(r[c]) if isinstance(r[c], int) and r[c] >= 1000 else str(r[c])
                                       for c in cols) + " |")
    return "\n".join(lines)


# ----------------------------------------------------------------------------------------------
# data
# ----------------------------------------------------------------------------------------------
def load():
    c = pd.read_parquet(PROC / "crashes.parquet")
    m = pd.read_parquet(PROC / "crashes_matched.parquet")[["CASE_ID", "intersection_id", "dist_ft", "match_method"]]
    c = c.merge(m, on="CASE_ID", how="left", validate="1:1")
    counts = pd.read_parquet(PROC / "intersection_crash_counts.parquet")
    v = pd.read_parquet(PROC / "victims.parquet")
    streets = gpd.read_file(PROC / "streets.geojson")
    boundary = gpd.read_file(PROC / "temple_city_boundary.geojson")
    c["on_las_tunas"] = c["primary_rd_clean"].isin(LAS_TUNAS_ALIASES) | c["secondary_rd_clean"].isin(LAS_TUNAS_ALIASES)
    c["pm_peak"] = c["is_weekday"].fillna(False).astype(bool) & c["hour"].between(15, 17).fillna(False).astype(bool)
    c["coord_outlier"] = c["coord_outlier"].fillna(False).astype(bool)
    # distance from the city line, for the "outside the city" caption
    pts = gpd.GeoSeries(gpd.points_from_xy(c["lon"], c["lat"]), crs=4326).to_crs(2229)
    c["dist_city_ft"] = pts.distance(boundary.to_crs(2229).union_all()).values
    return c, counts, v, streets, boundary


def las_tunas_main(streets: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """Las Tunas Dr segments in the largest connected piece (drops a stray fragment in Arcadia)."""
    lt = streets[streets["name"] == LAS_TUNAS]
    G = nx.Graph()
    G.add_edges_from(zip(lt["u"], lt["v"], [{"len": x} for x in lt["length_ft"]]))
    best = max(nx.connected_components(G),
               key=lambda comp: lt.loc[lt["u"].isin(comp), "length_ft"].sum())
    return lt[lt["u"].isin(best) & lt["v"].isin(best)]


def headline(c, counts, v) -> dict:
    serious = int(v["VICTIM_DEGREE_OF_INJURY"].astype(str).isin(["2", "5"]).sum())
    assert serious == int(v["is_serious_injury"].sum()), "serious-injury definition drifted"
    top = counts.sort_values(["crashes_total", "crashes_ksi"], ascending=False).head(3)
    outl = c[c["coord_outlier"]]
    plotted = c[~c["coord_outlier"]]
    tims_check = {}
    for name, ref in TIMS_REFERENCE.items():
        row = counts.loc[counts["name"] == name, "crashes_total"]
        tims_check[name] = (ref, int(row.iloc[0]) if len(row) else None)
    return dict(
        n=len(c), date_min=c["collision_datetime"].min(), date_max=c["collision_datetime"].max(),
        killed=int(v["is_killed"].sum()), killed_crashfile=int(c["number_killed"].sum()),
        killed_missing_cases=int(v.loc[v["is_killed"] & ~v["CASE_ID"].isin(c["CASE_ID"]), "CASE_ID"].nunique()),
        fatal_crashes=int(c["is_fatal"].sum()),
        serious=serious, ksi_crashes=int(c["is_ksi"].sum()),
        ped=int(c["is_pedestrian"].sum()), bike=int(c["is_bicycle"].sum()),
        top3=[(r["name"], int(r["crashes_total"]), int(r["crashes_ksi"])) for _, r in top.iterrows()],
        pm=int(c["pm_peak"].sum()),
        lt=int(c["on_las_tunas"].sum()), lt_ksi=int((c["on_las_tunas"] & c["is_ksi"]).sum()),
        lt_ped=int((c["on_las_tunas"] & c["is_pedestrian"]).sum()),
        matched=int(c["intersection_id"].notna().sum()),
        tims_check=tims_check,
        victims_extra_cases=int(v.loc[~v["CASE_ID"].isin(c["CASE_ID"]), "CASE_ID"].nunique()),
        hidden=len(outl), hidden_mi=(outl["dist_city_ft"].min() / 5280, outl["dist_city_ft"].max() / 5280),
        outside_drawn=int((plotted["dist_city_ft"] > 0).sum()),
        outside_drawn_far=int((plotted["dist_city_ft"] > BOUNDARY_BUFFER_FT).sum()),
    )


# ----------------------------------------------------------------------------------------------
# map payload
# ----------------------------------------------------------------------------------------------
def crash_payload(c: pd.DataFrame, v: pd.DataFrame, lang: str = "en"):
    sev_index = {s[0]: i for i, s in enumerate(SEVERITY)}
    causes = sorted(c["pcf_viol_category_desc"].fillna("Not stated").unique())
    ctypes = sorted(c["type_of_collision_desc"].fillna("Not stated").unique())
    cause_ix = {k: i for i, k in enumerate(causes)}
    type_ix = {k: i for i, k in enumerate(ctypes)}
    plot = c[c["lat"].notna() & ~c["coord_outlier"]].copy()
    plot["sev"] = plot["collision_severity_desc"].map(sev_index)
    assert plot["sev"].notna().all(), plot.loc[plot["sev"].isna(), "collision_severity_desc"].unique()
    plot = plot.sort_values(["sev", "collision_datetime"], ascending=[False, True])  # fatal drawn last = on top
    ages = audience.crash_age_flags(c, v)
    after = audience.after_school_mask(plot)
    rows = []
    for _, r in plot.iterrows():
        dt = r["collision_datetime"]
        loc, sec = title_road(r["primary_rd_clean"]), title_road(r["secondary_rd_clean"])
        dist = pd.to_numeric(r["DISTANCE"], errors="coerce")
        if sec:
            if pd.notna(dist) and dist > 0:
                d = str(r["DIRECTION"]).strip() if pd.notna(r["DIRECTION"]) else ""
                loc = i18n.offset_location(loc, int(round(dist)), d, sec, lang)
            else:
                loc = f"{loc} & {sec}"
        cause = r["pcf_viol_category_desc"] if pd.notna(r["pcf_viol_category_desc"]) else "Not stated"
        ctype = r["type_of_collision_desc"] if pd.notna(r["type_of_collision_desc"]) else "Not stated"
        rows.append([
            round(float(r["lat"]), 6), round(float(r["lon"]), 6), int(r["sev"]),
            # bits: 1 ped, 2 bike, 4 motorcycle, 8 hurt a kid (<=17), 16 hurt someone 65+, 32 weekday 3-6 PM
            int(bool(r["is_pedestrian"])) + 2 * int(bool(r["is_bicycle"])) + 4 * int(bool(r["is_motorcycle"]))
            + 8 * int(ages.at[r["CASE_ID"], "kid"]) + 16 * int(ages.at[r["CASE_ID"], "senior"]) + 32 * int(after.loc[_]),
            # Public page: month + hour only, and no police report number, so a crash can't be tied to a person.
            f"{i18n.month_year(dt, lang)} · {i18n.hour_range(dt.hour, lang)}",
            cause_ix[cause], type_ix[ctype], loc,
            int(r["number_killed"]), int(r["number_injured"]),
        ])
    return {"rows": rows, "causes": [i18n.tr(i18n.CAUSES, k, lang) for k in causes],
            "types": [i18n.tr(i18n.COLLISION_TYPES, k, lang) for k in ctypes]}


def intersection_payload(c, counts):
    years = list(range(int(c["year"].min()), int(c["year"].max()) + 1))
    by_year = (c[c["intersection_id"].notna()].groupby(["intersection_id", "year"]).size()
               .unstack(fill_value=0).reindex(columns=years, fill_value=0))
    k = counts[counts["crashes_total"] > 0].sort_values("crashes_total")  # big circles drawn last
    chk = by_year.sum(axis=1).reindex(k["intersection_id"]).fillna(0).astype(int).values
    assert (chk == k["crashes_total"].values).all(), "year breakdown != crashes_total"
    rows = []
    for _, r in k.iterrows():
        rows.append([
            round(float(r["lat"]), 6), round(float(r["lon"]), 6), title_name(r["name"]),
            int(r["crashes_total"]), int(r["crashes_ksi"]), int(r["crashes_fatal"]), int(r["crashes_ped"]),
            int(r["crashes_bike"]), int(r["victims_injured"]), int(r["victims_killed"]),
            int(r["crashes_2015_2021"]), int(r["crashes_2022_2026"]), int(r["crashes_wkday_3_6pm"]),
            int(bool(r["signalized"])), by_year.loc[r["intersection_id"]].astype(int).tolist(),
        ])
    return {"rows": rows, "years": years}


def optional_layers(lang: str = "en"):
    out = {}
    p = PROC / "schools.parquet"
    if p.exists():
        s = pd.read_parquet(p)
        s = s[s["lat"].notna()]
        rows = []
        for _, r in s.iterrows():
            bits = []
            if pd.notna(r.get("school_type")):
                bits.append(i18n.tr(i18n.SCHOOL_TYPES, str(r["school_type"]), lang))
            if pd.notna(r.get("grade_low")) and pd.notna(r.get("grade_high")):
                bits.append(i18n.grades(r["grade_low"], r["grade_high"], lang))
            rows.append([round(float(r["lat"]), 6), round(float(r["lon"]), 6),
                         str(r["name"]) if pd.notna(r["name"]) else i18n.MAP[lang]["school_unnamed"],
                         " · ".join(bits), int(r["enrollment"]) if pd.notna(r.get("enrollment")) else None])
        out["schools"] = rows
    p = PROC / "bus_stops.parquet"
    if p.exists():
        b = pd.read_parquet(p)
        b = b[b["lat"].notna()]
        out["bus"] = [[round(float(r["lat"]), 6), round(float(r["lon"]), 6),
                       str(r["stop_name"]) if pd.notna(r["stop_name"]) and str(r["stop_name"]).strip().lower() != "nan" else "",
                       (i18n.MAP[lang]["agency_unknown"] if str(r["agency"]) == "unknown (OSM)" else str(r["agency"]))
                       if pd.notna(r.get("agency")) else "",
                       str(r["routes"]) if pd.notna(r.get("routes")) else ""] for _, r in b.iterrows()]
    return out


# ----------------------------------------------------------------------------------------------
# small server-rendered SVGs for the panel
# ----------------------------------------------------------------------------------------------
def hour_chart(c: pd.DataFrame, lang: str = "en") -> str:
    wk = c[c["is_weekday"].fillna(False).astype(bool)]
    hrs = wk.groupby("hour").size().reindex(range(24), fill_value=0)
    W, H, bw = 312, 56, 13
    mx = max(int(hrs.max()), 1)
    t = i18n.MAP[lang]
    aria = t["hours_aria"].format(n=int(hrs.max()), h=i18n.hour_label(int(hrs.idxmax()), lang))
    parts = [f'<svg class="hours" viewBox="0 0 {W} {H + 16}" role="img" aria-label="{aria}">']
    for h_, n in hrs.items():
        bh = max(round(n / mx * H), 1 if n else 0)
        hot = 15 <= h_ <= 17
        parts.append(f'<rect x="{h_ * bw + 0.5:.1f}" y="{H - bh}" width="{bw - 2}" height="{bh}" rx="2" '
                     f'fill="{ACCENT if hot else "#cdd2d8"}"><title>{t["hours_title"].format(h=i18n.hour_range(h_, lang), n=int(n))}</title></rect>')
    for h_, lbl in zip((0, 6, 12, 15, 18, 23), t["hours_ticks"]):
        anchor, x = {0: ("start", 0), 23: ("end", W)}.get(h_, ("middle", h_ * bw + (bw - 2) / 2))  # keep end labels inside
        parts.append(f'<text x="{x:.1f}" y="{H + 12}" text-anchor="{anchor}" '
                     f'class="{"hot" if h_ == 15 else ""}">{lbl}</text>')
    parts.append("</svg>")
    return "".join(parts)


def legend_html(max_total: int, lang: str = "en") -> str:
    t = i18n.MAP[lang]
    sev = "".join(
        f'<div class="lg-row"><span class="dot" style="--d:{round(s[3] * 2)}px;background:{s[2]}'
        f'{";box-shadow:0 0 0 2px #fff,0 0 0 3.5px " + s[2] if i == 0 else ""}"></span>{i18n.tr(i18n.SEVERITY, s[1], lang)}</div>'
        for i, s in enumerate(SEVERITY))
    ksi = "".join(f'<span class="ramp" style="background:{col}"></span>' for col in KSI_COLORS)
    ksi_lbl = "".join(f"<span>{lbl}</span>" for lbl in KSI_LABELS)
    sizes = sorted({5, 15, max_total})
    size_svg = "".join(
        f'<span class="sz"><span style="--d:{2 * (4 + 3.3 * n ** 0.5):.0f}px"></span><em>{n}</em></span>' for n in sizes)
    return f"""
      <div class="lg-group"><div class="lg-title">{t["lg_severity"]}</div>{sev}
        <div class="lg-row"><span class="dot ring" style="--d:12px;border-color:{PED_RING}"></span>{t["lg_ped"]}</div>
        <div class="lg-row"><span class="dot ring" style="--d:12px;border-color:{BIKE_RING}"></span>{t["lg_bike"]}</div></div>
      <div class="lg-group lg-after"><div class="lg-title">{t["lg_inters"]}</div>
        <div class="lg-sub">{t["lg_after"]}</div></div>
      <div class="lg-group lg-int"><div class="lg-title">{t["lg_inters"]}</div>
        <div class="lg-sub">{t["lg_size"]}</div><div class="sizes">{size_svg}</div>
        <div class="lg-sub">{t["lg_color"]}</div><div class="ramp-row">{ksi}</div><div class="ramp-lbl">{ksi_lbl}</div></div>
      <div class="lg-row lt"><span class="line"></span>{t["lg_lt"]}</div>
      <div class="lg-row"><span class="school-ic" style="flex:none;margin:0 2px"></span>{t["lg_school"]}</div>"""


# ----------------------------------------------------------------------------------------------
# HTML pieces
# ----------------------------------------------------------------------------------------------
CSS = """
:root{--ink:#111827;--ink2:#374151;--muted:#5b616b;--faint:#6b7280;--line:#e7e9ee;--soft:#f5f6f8;--panel:#ffffff;
  --accent:#4b2991;--lt:#1f5fbf;--lt-soft:#eef4fd;--lt-line:#cfdff6;--fatal:#7a0019;
  --r-lg:16px;--r-md:12px;--r-sm:8px;
  --shadow:0 1px 2px rgba(16,24,40,.06),0 8px 24px -6px rgba(16,24,40,.16);
  --shadow-lg:0 2px 6px rgba(16,24,40,.08),0 18px 40px -12px rgba(16,24,40,.28);
  --ease:cubic-bezier(.22,.8,.24,1);
  --font:"Inter",-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif}
html,body{margin:0;padding:0;height:100%;background:#eceef1;font-family:var(--font);color:var(--ink);
  -webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}
.leaflet-container{font-family:var(--font);background:#e9ebee}
.num{font-variant-numeric:tabular-nums;font-feature-settings:"tnum" 1,"cv11" 1}

/* ---------- panel ---------- */
#stc-panel{position:absolute;z-index:1000;top:16px;left:16px;width:360px;max-height:calc(100% - 32px);display:flex;flex-direction:column;
  background:var(--panel);border-radius:var(--r-lg);box-shadow:var(--shadow-lg);overflow:hidden;
  animation:stcPanelIn .6s var(--ease) both}
@keyframes stcPanelIn{from{opacity:0;transform:translateY(8px)}}
#stc-head{display:flex;align-items:flex-start;gap:12px;padding:16px 16px 12px 20px;cursor:pointer;user-select:none;flex:none}
#stc-head .eyebrow{font-size:11px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}
#stc-head h1{font-size:20px;line-height:1.2;margin:4px 0 0;font-weight:700;letter-spacing:-.02em}
#stc-head .sub{font-size:13px;color:var(--muted);margin:4px 0 0}
#stc-head .peek{display:none}
.grab{display:none}
#stc-toggle{margin-left:auto;flex:none;width:32px;height:32px;border-radius:50%;border:1px solid var(--line);background:#fff;color:var(--ink2);
  display:grid;place-items:center;cursor:pointer;transition:background .2s,transform .35s var(--ease)}
#stc-toggle:hover{background:var(--soft)}
#stc-toggle svg{width:16px;height:16px;transition:transform .35s var(--ease)}
#stc-panel.collapsed #stc-toggle svg{transform:rotate(180deg)}
#stc-wrap{display:grid;grid-template-rows:1fr;transition:grid-template-rows .4s var(--ease);flex:1 1 auto;min-height:0}
#stc-panel.collapsed #stc-wrap{grid-template-rows:0fr}
#stc-body{min-height:0;overflow-y:auto;overscroll-behavior:contain;padding:4px 20px 20px;font-size:13px;line-height:1.5;color:var(--ink2);
  transition:opacity .3s var(--ease),padding .4s var(--ease);scrollbar-width:thin}
#stc-panel.collapsed #stc-body{opacity:0;padding-top:0;padding-bottom:0}
.sec{padding:16px 0;border-top:1px solid var(--line)}
.sec:first-child{border-top:0;padding-top:4px}
.label{font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);margin:0 0 8px}
.stats{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.stat{background:var(--soft);border-radius:var(--r-md);padding:12px}
.stat b{display:block;font-size:28px;line-height:1;font-weight:700;letter-spacing:-.02em;color:var(--ink)}
.stat span{display:block;margin-top:8px;font-size:11px;font-weight:600;letter-spacing:.06em;text-transform:uppercase;color:var(--muted);line-height:1.3}
.stat.k b{color:var(--fatal)}
.stat sup{font-size:10px;color:var(--muted);margin-left:1px}
.lt-card{background:var(--lt-soft);border:1px solid var(--lt-line);border-radius:var(--r-md);padding:16px}
.lt-card .label{color:var(--lt)}
.hero{margin-bottom:8px}
.hero b{display:block;font-size:32px;line-height:1;font-weight:700;letter-spacing:-.03em;color:var(--lt)}
.hero span{display:block;margin-top:4px;font-size:13px;color:var(--ink2)}
.lt-card p{margin:0 0 8px}
.def{font-size:12px;color:var(--muted);line-height:1.45}
.btns{display:flex;gap:8px;margin-top:12px}
.btn{appearance:none;border:0;border-radius:999px;padding:8px 16px;font:600 13px/1.2 var(--font);cursor:pointer;
  display:inline-flex;align-items:center;justify-content:center;gap:8px;white-space:nowrap;transition:transform .15s var(--ease),box-shadow .2s,background .2s}
.btn.primary{flex:1}
.btn svg{width:15px;height:15px}
.btn.primary{background:var(--lt);color:#fff;box-shadow:0 1px 2px rgba(31,95,191,.3),0 4px 12px -4px rgba(31,95,191,.5)}
.btn.primary:hover{background:#1a52a6;transform:translateY(-1px)}
.btn.ghost{background:#fff;color:var(--lt);box-shadow:inset 0 0 0 1px var(--lt-line)}
.btn.ghost:hover{background:#f8fbff}
a.btn{text-decoration:none;text-align:center;display:inline-flex;align-items:center;justify-content:center}
.note-ask p{margin:4px 0 0}
#stc-nudge{position:absolute;z-index:1001;top:16px;left:50%;transform:translateX(-50%);width:min(400px,calc(100% - 32px));background:#fff;border-radius:var(--r-lg);box-shadow:var(--shadow-lg);padding:14px 44px 14px 16px;font:500 14px/1.4 var(--font);color:var(--ink);animation:stc-nudge-in .35s var(--ease)}
#stc-nudge p{margin:0 0 10px}
#stc-nudge .x{position:absolute;top:6px;right:6px;width:32px;height:32px;border:0;background:none;border-radius:50%;font-size:20px;line-height:1;color:var(--muted);cursor:pointer}
#stc-nudge .x:hover{background:var(--soft)}
@keyframes stc-nudge-in{from{opacity:0;transform:translate(-50%,-8px)}to{opacity:1;transform:translate(-50%,0)}}
@media (min-width:641px) and (min-height:501px){ #stc-nudge{left:calc(50% + 196px)} }
@media (max-width:640px), (max-height:500px){ #stc-nudge{position:fixed;left:12px;right:12px;top:12px;width:auto;transform:none;animation-name:stc-nudge-in-m} }
@keyframes stc-nudge-in-m{from{opacity:0;transform:translateY(-8px)}to{opacity:1;transform:none}}
@media (prefers-reduced-motion: reduce){ #stc-nudge{animation:none} }
.btn:active{transform:translateY(0) scale(.98)}
.btn:focus-visible,#stc-toggle:focus-visible,.stc-ctl button:focus-visible{outline:2px solid var(--lt);outline-offset:2px}
ol.top{list-style:none;margin:0;padding:0;display:grid;gap:12px}
ol.top li{display:grid;grid-template-columns:20px 1fr auto;column-gap:8px;align-items:baseline}
ol.top .rk{font-size:12px;font-weight:600;color:var(--faint)}
ol.top .nm{color:var(--ink);font-weight:500}
ol.top .ct{font-weight:700;color:var(--ink)}
ol.top .bar{grid-column:2/4;height:4px;border-radius:2px;background:var(--soft);margin-top:4px;overflow:hidden}
ol.top .bar i{display:block;height:100%;border-radius:2px;background:var(--accent);transform-origin:left;animation:stcBar .9s .35s var(--ease) both}
ol.top .meta{grid-column:2/4;font-size:11.5px;color:var(--muted)}
@keyframes stcBar{from{transform:scaleX(0)}}
.when .hero b{color:var(--accent)}
svg.hours{width:100%;height:auto;display:block;margin-top:8px}
svg.hours text{font-size:9px;fill:var(--faint);font-family:var(--font)}
svg.hours text.hot{fill:var(--accent);font-weight:600}
details{margin-top:0}
details summary{cursor:pointer;list-style:none;font-weight:600;color:var(--ink);font-size:13px;display:flex;align-items:center;gap:8px}
details summary::-webkit-details-marker{display:none}
details summary::before{content:"";width:6px;height:6px;border-right:1.6px solid var(--muted);border-bottom:1.6px solid var(--muted);transform:rotate(-45deg);transition:transform .25s var(--ease)}
details[open] summary::before{transform:rotate(45deg)}
details p{margin:8px 0 0;font-size:12px;color:var(--muted);line-height:1.55}
details[open] p{animation:stcFadeUp .35s var(--ease) both}
@keyframes stcFadeUp{from{opacity:0;transform:translateY(-4px)}}
.foot{font-size:11.5px;color:var(--muted);line-height:1.5}
.mobile-only{display:none}
.leaflet-bottom.leaflet-left{left:392px;transition:left .4s var(--ease)}
body.stc-collapsed .leaflet-bottom.leaflet-left{left:0}

/* ---------- views ---------- */
#stc-head .eyebrow a.home{display:inline-flex;align-items:center;gap:5px;margin:-6px 0 -6px -8px;padding:6px 10px 6px 6px;border-radius:999px;
  color:inherit;text-decoration:none;transition:background .2s var(--ease)}
#stc-head .eyebrow a.home svg{width:12px;height:12px;flex:none;transition:transform .2s var(--ease)}
#stc-head .eyebrow a.home:hover{background:var(--soft)}
#stc-head .eyebrow a.home:hover svg{transform:translateX(-2px)}
#stc-head .eyebrow a.home:focus-visible{outline:2px solid var(--lt);outline-offset:1px}
.seg{display:grid;grid-template-columns:repeat(4,auto);gap:2px;padding:3px;background:var(--soft);border-radius:999px}
.seg button{appearance:none;border:0;background:none;border-radius:999px;padding:11px 6px;font:600 12px/1.2 var(--font);color:var(--ink2);cursor:pointer;
  white-space:nowrap;transition:background .2s var(--ease),color .2s,box-shadow .2s}
.seg button:hover{color:var(--ink)}
.seg button[aria-checked="true"]{background:#fff;color:var(--accent);box-shadow:0 1px 2px rgba(16,24,40,.12),0 2px 8px -2px rgba(16,24,40,.12)}
.seg button:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
#stc-view-note{margin:8px 0 0;min-height:1.45em}
.kid-note{margin:12px 0 0;color:var(--ink2)}
.int-link{appearance:none;border:0;background:none;padding:2px 0;margin:-2px 0;font:inherit;text-align:left;cursor:pointer;color:var(--ink);font-weight:500;
  text-decoration:underline;text-decoration-color:var(--line);text-underline-offset:3px;transition:text-decoration-color .2s}
.int-link:hover{text-decoration-color:var(--accent)}
.int-link:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:3px}
.sub-label{margin-top:16px}
.seniors .hero b{color:var(--fatal)}
.seniors p{margin:0}

/* ---------- legend ---------- */
.lg-after{display:none}
body.stc-after .lg-after{display:block}
body.stc-after .lg-int{display:none}
.legend{font-size:12.5px;color:var(--ink2)}
#stc-legend{position:absolute;z-index:999;right:16px;bottom:32px;width:208px;background:#fff;border-radius:var(--r-lg);box-shadow:var(--shadow);padding:16px;
  animation:stcPanelIn .6s .1s var(--ease) both}
.lg-group{margin-bottom:12px}
.lg-title{font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);margin-bottom:8px}
.lg-sub{font-size:11.5px;color:var(--muted);margin:4px 0}
.lg-row{display:flex;align-items:center;gap:8px;margin:4px 0;line-height:1.3}
.dot{width:var(--d);height:var(--d);flex:none;border-radius:50%;box-sizing:border-box;margin:0 calc((18px - var(--d))/2)}
.dot.ring{background:#fdb863;border:2.5px solid}
.sizes{display:flex;align-items:flex-end;gap:12px;margin:4px 0 8px}
.sz{display:flex;flex-direction:column;align-items:center;gap:4px}
.sz span{width:var(--d);height:var(--d);border-radius:50%;background:#a59cd0;opacity:.75;border:1px solid #fff;box-shadow:0 0 0 1px #d6d2e8}
.sz em{font-style:normal;font-size:11px;color:var(--muted);font-variant-numeric:tabular-nums}
.ramp-row{display:flex;gap:2px}.ramp{flex:1;height:8px;border-radius:2px}
.ramp-row .ramp:first-child{border-radius:4px 2px 2px 4px}.ramp-row .ramp:last-child{border-radius:2px 4px 4px 2px}
.ramp-lbl{display:flex;font-size:11px;color:var(--muted);margin-top:4px}.ramp-lbl span{flex:1;text-align:center}
.lg-row.lt{margin:0}.lg-row .line{width:24px;height:6px;border-radius:3px;background:var(--lt);opacity:.5;margin:0 -3px}

/* ---------- map controls ---------- */
.leaflet-touch .leaflet-bar,.leaflet-touch .leaflet-control-layers{border:0}
.leaflet-bar{border:0!important;border-radius:var(--r-md)!important;box-shadow:var(--shadow)!important;overflow:hidden}
.leaflet-bar a,.leaflet-touch .leaflet-bar a{width:36px;height:36px;line-height:36px;color:var(--ink2);font:500 18px/36px var(--font);border-bottom-color:var(--line)}
.leaflet-bar a:hover{background:var(--soft);color:var(--ink)}
.leaflet-control-layers{border-radius:var(--r-md)!important;box-shadow:var(--shadow)!important;border:0!important;background:#fff}
.leaflet-control-layers-toggle{width:40px!important;height:40px!important;background-size:20px 20px!important}
.leaflet-control-layers-expanded{padding:12px 16px 12px 12px;min-width:216px;animation:stcPop .22s var(--ease) both;transform-origin:top right}
.leaflet-control-layers-list::before{content:attr(data-title);display:block;font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--muted);margin:0 0 8px 4px}
.leaflet-control-layers-overlays label{display:block;padding:4px;border-radius:var(--r-sm);cursor:pointer;transition:background .15s}
.leaflet-control-layers-overlays label:hover{background:var(--soft)}
.leaflet-control-layers-overlays label>span{display:flex;align-items:center;gap:8px;font-size:13px;color:var(--ink)}
.leaflet-control-layers-selector{accent-color:var(--accent);width:15px;height:15px;margin:0!important;top:0!important}
.leaflet-control-layers-overlays label>span>span{display:inline-flex;align-items:center;gap:8px}
.lc-sw{display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;flex:none}
.lc-sw>span,.lc-sw>svg{display:block}
.stc-ctl{display:flex;flex-direction:column;gap:8px;background:none;border:0}
.stc-ctl button{appearance:none;border:0;border-radius:999px;padding:8px 14px;font:600 13px/1.2 var(--font);cursor:pointer;display:inline-flex;align-items:center;gap:8px;
  box-shadow:var(--shadow);transition:transform .15s var(--ease),background .2s;justify-content:flex-start}
.stc-ctl button svg{width:15px;height:15px;flex:none}
.stc-ctl .go{background:var(--lt);color:#fff}.stc-ctl .go:hover{background:#1a52a6;transform:translateY(-1px)}
.stc-ctl .city{background:#fff;color:var(--ink2)}.stc-ctl .city:hover{background:var(--soft)}
.leaflet-control-attribution{font:11px/1.5 var(--font)!important;color:var(--muted);background:rgba(255,255,255,.85)!important;border-radius:var(--r-sm) 0 0 0;padding:2px 8px!important;backdrop-filter:blur(4px)}
.leaflet-control-attribution a{color:var(--ink2)}
.leaflet-control-scale-line{border-color:var(--faint);color:var(--muted);font:10.5px var(--font);background:rgba(255,255,255,.7)}

/* ---------- markers ---------- */
.stc-dot,.stc-int,.stc-halo{transform-box:fill-box;transform-origin:center}
.stc-dot{animation:stcPop .55s var(--ease) backwards}
.stc-halo{animation:stcPop .7s var(--ease) backwards;pointer-events:none}
.stc-int{animation:stcFade .8s var(--ease) backwards;transition:transform .2s var(--ease),stroke .2s,stroke-width .2s,fill-opacity .2s}
.stc-int:hover{transform:scale(1.12);stroke:#111827;stroke-width:2.5px;fill-opacity:.85}
.stc-dot:hover{stroke-width:2.5px}
@keyframes stcPop{from{opacity:0;transform:scale(.3)}}
@keyframes stcFade{from{opacity:0;transform:scale(.6)}}
.stc-lt-pulse{animation:stcPulse 1.8s var(--ease)}
@keyframes stcPulse{0%{stroke-opacity:.42}35%{stroke-opacity:.85;stroke-width:16px}100%{stroke-opacity:.42}}
.school-ic{width:10px;height:10px;border-radius:3px;background:#1b7837;border:2px solid #fff;box-shadow:0 0 0 1px #1b7837,0 1px 3px rgba(0,0,0,.3)}
.bus-ic{width:6px;height:6px;background:#35978f;border:1.5px solid #fff;transform:rotate(45deg);box-shadow:0 0 0 1px #35978f}

/* ---------- popups ---------- */
.leaflet-popup-content-wrapper{border-radius:var(--r-lg);box-shadow:var(--shadow-lg);padding:0;overflow:hidden;animation:stcFadeUp .22s var(--ease) both}
.leaflet-popup-content{margin:0!important;font-size:13px;line-height:1.45;width:auto!important;min-width:260px;max-width:300px}
.leaflet-popup-tip{box-shadow:none}
.leaflet-container a.leaflet-popup-close-button{top:10px;right:10px;width:26px;height:26px;border-radius:50%;font:400 18px/24px var(--font);color:var(--muted);
  display:grid;place-items:center;transition:background .15s}
.leaflet-container a.leaflet-popup-close-button:hover{background:var(--soft);color:var(--ink)}
.pp-head{padding:16px 44px 12px 16px;border-bottom:1px solid var(--line);position:relative}
.pp-head::before{content:"";position:absolute;left:0;top:0;right:0;height:4px;background:var(--sev,var(--accent))}
.pp-kicker{font-size:11px;font-weight:600;letter-spacing:.07em;text-transform:uppercase;color:var(--muted)}
.pp-title{font-size:15px;font-weight:700;letter-spacing:-.01em;color:var(--ink);margin-top:4px;line-height:1.3}
.chips{display:flex;flex-wrap:wrap;gap:4px;margin-top:8px}
.chip{font-size:11.5px;font-weight:600;padding:2px 8px;border-radius:999px;line-height:1.5}
.pp-body{padding:12px 16px 16px}
.pp-body dl{display:grid;grid-template-columns:auto 1fr;gap:4px 12px;margin:0}
.pp-body dt{color:var(--muted)}
.pp-body dd{margin:0;text-align:right;font-weight:600;color:var(--ink);font-variant-numeric:tabular-nums}
.pp-loc{margin-top:12px;padding-top:8px;border-top:1px dashed var(--line);color:var(--ink2)}
.pp-meta{margin-top:4px;font-size:11px;color:var(--faint)}
.kpis{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin-bottom:12px}
.kpi{background:var(--soft);border-radius:var(--r-sm);padding:8px;text-align:center}
.kpi b{display:block;font-size:20px;line-height:1.1;font-weight:700;color:var(--ink);font-variant-numeric:tabular-nums}
.kpi span{font-size:10px;font-weight:600;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.kpi.ksi b{color:var(--accent)}
.leaflet-popup-content{max-height:var(--pop-max,none);overflow-y:auto;overscroll-behavior:contain}
@media (max-width:640px), (max-height:500px){
  .kpi{padding:6px 4px}.kpi b{font-size:17px}.kpi span{font-size:9.5px;letter-spacing:.02em}
}
.yr{margin-top:12px}
.yr svg{display:block;width:100%;height:auto}
.yr text{font-family:var(--font)}
.sig{display:inline-flex;align-items:center;gap:4px}

/* ---------- mobile: bottom sheet ---------- */
@media (max-width:640px), (max-height:500px){
  #stc-panel{top:auto;bottom:0;left:0;right:0;width:auto;max-height:78%;border-radius:20px 20px 0 0;
    box-shadow:0 -8px 30px -8px rgba(16,24,40,.28);animation:stcSheetIn .6s var(--ease) both;padding-bottom:env(safe-area-inset-bottom)}
  @keyframes stcSheetIn{from{transform:translateY(40px);opacity:0}}
  .grab{display:block;width:40px;height:4px;border-radius:2px;background:#d4d8de;margin:8px auto 0}
  #stc-head{padding:8px 16px 12px 20px}
  #stc-head h1{font-size:18px;margin-top:2px}
  #stc-head .sub{display:none}
  #stc-head .peek{display:block;font-size:12.5px;color:var(--ink2);margin:4px 0 0}
  #stc-head .peek b{font-weight:700;color:var(--ink)}
  #stc-body{padding:0 20px 24px}
  #stc-toggle svg{transform:rotate(180deg)}
  #stc-panel.collapsed #stc-toggle svg{transform:rotate(0deg)}
  #stc-legend{display:none}
  .mobile-only{display:block}
  .leaflet-bottom{bottom:var(--sheet-h,0px);transition:bottom .4s var(--ease)}
  .leaflet-bottom.leaflet-left{left:0}
  .leaflet-control-zoom,.leaflet-control-scale{display:none}
  .leaflet-control-attribution{font-size:10px!important;max-width:100vw}
  .stc-ctl button{padding:8px 12px;font-size:12.5px}
  .leaflet-top.leaflet-right{top:4px}
}
html:lang(zh-Hant){--font:"Inter","PingFang TC","Noto Sans TC","Microsoft JhengHei",-apple-system,sans-serif}
html:lang(zh-Hans){--font:"Inter","PingFang SC","Noto Sans SC","Microsoft YaHei",-apple-system,sans-serif}
:lang(zh) .hero b,:lang(zh) #stc-head h1{letter-spacing:0}
#stc-panel .langs{display:flex;flex-wrap:wrap;gap:2px;margin:0 0 10px}
#stc-panel .langs a{color:var(--ink2);text-decoration:none;padding:5px 9px 4px;border-radius:999px;font-size:12px;line-height:1.3}
#stc-panel .langs a:hover{background:var(--soft);color:var(--ink)}
#stc-panel .langs a[aria-current]{background:var(--accent);color:#fff}
#stc-panel .langs a:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
@media (prefers-reduced-motion: reduce){
  *,*::before,*::after{animation:none!important;transition:none!important}
}
"""

PANELS = Environment(loader=FileSystemLoader(PANEL_DIR))  # site_src/map_panel/<lang>.html.j2

PIN_ICON = ('<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" '
            'stroke-linejoin="round"><path d="M2 6.5 14 2l-4.5 12-1.8-5.7z"/></svg>')

SCRIPT = Template("""
{% macro script(this, kwargs) %}
(function(){
  var map = {{ this._parent.get_name() }};
  var D = {{ this.data }};
  var SEV = {{ this.sev }};
  var C = {{ this.colors }};
  var RM = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  map.options.zoomSnap = 0.25; map.options.zoomDelta = 0.5; map.options.wheelPxPerZoomLevel = 90;
  map.attributionControl.setPrefix(false);
  setTimeout(function(){ map.attributionControl.removeAttribution('&nbsp;'); }, 0);
  function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
  var T = {{ this.T }};  // this page's language (src/i18n.py)
  function n(x){return Number(x).toLocaleString(T.locale);}
  function f(s, o){ return s.replace(/\\{(\\w+)\\}/g, function(m, k){ return o.hasOwnProperty(k) ? o[k] : m; }); }

  [['stc-lt',395],['stc-int',405],['stc-crash',420],['stc-ksi',430],['stc-poi',440]].forEach(function(p){
    map.createPane(p[0]); map.getPane(p[0]).style.zIndex = p[1]; });


  // --- city boundary (always on, subtle) ---
  var boundary = L.geoJSON(D.boundary, {interactive:false, style:{color:'#475569', weight:1.6, opacity:.75, dashArray:'6 5',
    fill:true, fillColor:'#475569', fillOpacity:.03}}).addTo(map);

  // --- Las Tunas highlight ---
  var lasTunas = L.geoJSON(D.lasTunas, {pane:'stc-lt', interactive:false,
    style:{color:C.lt, weight:11, opacity:.42, lineCap:'round', lineJoin:'round', className:'stc-lt'}});
  var ltBounds = lasTunas.getBounds();

  // --- crashes ---
  var crashes = L.featureGroup(), INV = [[T.inv[0],C.ped],[T.inv[1],C.bike],[T.inv[2],'#4b5563']], ALL = [];
  D.crashes.rows.forEach(function(r, i){
    var s = SEV[r[2]], flags = r[3], ped = flags & 1, bike = flags & 2, delay = (s[5] + (i * 37) % 260) + 'ms';
    var ring = ped ? C.ped : (bike ? C.bike : 'rgba(17,24,39,.45)');
    var pane = r[2] <= 1 ? 'stc-ksi' : 'stc-crash';
    if (r[2] === 0) {  // fatal: distinct outer ring
      var halo = L.circleMarker([r[0], r[1]], {pane:pane, radius:s[3] + 4, color:s[2], weight:1.6,
        opacity:.9, fill:false, interactive:false, className:'stc-halo'});
      halo.on('add', function(){ if (halo._path) halo._path.style.animationDelay = delay; });
      ALL.push([halo, flags]);
    }
    var mk = L.circleMarker([r[0], r[1]], {pane:pane, className:'stc-dot',
      radius: s[3] + ((ped||bike) ? 1 : 0), color: r[2] === 0 && !(ped||bike) ? '#ffffff' : ring,
      weight: (ped||bike) ? 2.2 : (r[2] === 0 ? 1.5 : 0.8), fillColor: s[2], fillOpacity: .95});
    mk.on('add', function(){ if (mk._path) mk._path.style.animationDelay = delay; });
    mk.bindPopup(function(){
      var chips = '<span class="chip" style="background:'+s[2]+';color:'+s[4]+'">'+esc(s[1])+'</span>';
      INV.forEach(function(v,k){ if (flags & (1<<k)) chips += '<span class="chip" style="background:'+v[1]+';color:#fff">'+esc(v[0])+'</span>'; });
      return '<div class="pp-head" style="--sev:'+s[2]+'"><div class="pp-kicker">'+T.crash+'</div><div class="pp-title num">'+esc(r[4])+'</div>'+
        '<div class="chips">'+chips+'</div></div><div class="pp-body"><dl>'+
        '<dt>'+T.cause+'</dt><dd>'+esc(D.crashes.causes[r[5]])+'</dd>'+
        '<dt>'+T.ctype+'</dt><dd>'+esc(D.crashes.types[r[6]])+'</dd>'+
        '<dt>'+T.killed+'</dt><dd>'+n(r[8])+'</dd><dt>'+T.injured+'</dt><dd>'+n(r[9])+'</dd></dl>'+
        '<div class="pp-loc">'+esc(r[7])+'</div></div>';
    }, {maxWidth: 300});
    ALL.push([mk, flags]);
  });
  ALL.forEach(function(p){ crashes.addLayer(p[0]); });

  // --- intersection risk ---
  var inters = L.featureGroup(), INT = [], BYNAME = {};
  function ksiColor(k){ return k >= 4 ? C.ksi[3] : (k >= 2 ? C.ksi[2] : (k >= 1 ? C.ksi[1] : C.ksi[0])); }
  function yearChart(ys){
    var years = D.inters.years, w = 22, h = 54, top = 14, max = Math.max.apply(null, ys) || 1;
    var W = ys.length * w, svg = '<svg viewBox="0 0 '+W+' '+(h+top+16)+'" role="img" aria-label="'+esc(T.yearAria)+'">'+
      '<defs><pattern id="stcHatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'+
      '<rect width="4" height="4" fill="#d9d2ee"/><rect width="1.6" height="4" fill="'+C.accent+'" opacity=".55"/></pattern></defs>';
    ys.forEach(function(v,i){
      var bh = Math.round(v / max * h), x = i*w + 3, partial = (years[i] === D.lastYear && D.lastYearPartial);
      if (v) svg += '<rect x="'+x+'" y="'+(top+h-bh)+'" width="'+(w-6)+'" height="'+bh+'" rx="2.5" fill="'+(partial?'url(#stcHatch)':C.accent)+'"><title>'+years[i]+(partial?' ('+D.lastYearLabel+')':'')+': '+v+'</title></rect>';
      svg += '<text x="'+(i*w + w/2)+'" y="'+(top+h-bh-4)+'" font-size="10" font-weight="600" text-anchor="middle" fill="'+(v?'#374151':'#8a9099')+'">'+v+'</text>';
      svg += '<text x="'+(i*w + w/2)+'" y="'+(top+h+13)+'" font-size="9.5" text-anchor="middle" fill="#6b7280">\\u2019'+String(years[i]).slice(2)+(partial?'*':'')+'</text>';
    });
    return svg + '<line x1="0" x2="'+W+'" y1="'+(top+h+.5)+'" y2="'+(top+h+.5)+'" stroke="#e5e7eb"/></svg>';
  }
  D.inters.rows.forEach(function(r, i){
    var rad = 4 + 3.3*Math.sqrt(r[3]);
    var mk = L.circleMarker([r[0], r[1]], {pane:'stc-int', radius:rad, color:'#ffffff', weight:1.3,
      fillColor: ksiColor(r[4]), fillOpacity:.62, className:'stc-int'});
    mk.on('add', function(){
      if (!mk._path) return;
      mk._path.style.animationDelay = (150 + (i * 53) % 400) + 'ms';
      setTimeout(function(){ if (mk._path) { mk._path.setAttribute('tabindex', '-1'); mk._path.setAttribute('aria-hidden', 'true'); } }, 0);
    });
    mk.bindPopup(function(){
      var sig = r[13] ? '<span class="chip" style="background:#ecfdf3;color:#05603a">'+T.signal+'</span>'
                      : '<span class="chip" style="background:#f3f4f6;color:#4b5563">'+T.noSignal+'</span>';
      return '<div class="pp-head" style="--sev:'+ksiColor(r[4])+'"><div class="pp-kicker">'+T.intersection+'</div>'+
        '<div class="pp-title">'+esc(r[2])+'</div><div class="chips">'+sig+'</div></div>'+
        '<div class="pp-body"><div class="kpis">'+(view === 'after'
          ? '<div class="kpi"><b>'+n(r[12])+'</b><span>'+T.kAfter+'</span></div>'
          : '<div class="kpi"><b>'+n(r[3])+'</b><span>'+T.kCrashes+'</span></div>')+
        '<div class="kpi"><b>'+n(r[6])+'</b><span>'+T.kPed+(view === 'after' ? T.allHours : '')+'</span></div><div class="kpi"><b>'+n(r[7])+'</b><span>'+T.kBike+(view === 'after' ? T.allHours : '')+'</span></div></div>'+
        '<dl><dt>'+T.ksi+(view === 'after' ? T.ksiAll : '')+'</dt><dd style="color:'+C.accent+'">'+n(r[4])+'</dd>'+
        '<dt>'+T.pKilled+'</dt><dd>'+n(r[9])+'</dd><dt>'+T.pInjured+'</dt><dd>'+n(r[8] - r[9])+'</dd>'+
        '<dt>'+T.wk36+'</dt><dd>'+n(r[12])+'</dd></dl>'+
        '<div class="yr"><div class="pp-kicker" style="margin-bottom:4px">'+T.byYear+'</div>'+yearChart(r[14])+'</div>'+
        (D.lastYearPartial ? '<div class="pp-meta">'+esc(f(T.partial, {y: D.lastYear, r: D.lastYearLabel}))+'</div>' : '')+'</div>';
    }, {maxWidth: 320, minWidth: 280});
    mk.bindTooltip(function(){
      return '<b>'+esc(r[2])+'</b><br>' + (view === 'after'
        ? esc(f(r[12] === 1 ? T.tipAfter1 : T.tipAfterN, {n: n(r[12]), t: n(r[3])}))
        : esc(f(T.tipAll, {n: n(r[3]), k: n(r[4])})));
    }, {sticky:true, direction:'top', opacity:.95, offset:[0,-6]});
    inters.addLayer(mk); INT.push([mk, r, rad]); BYNAME[r[2]] = mk;
  });

  // --- heat (KSI weighted) ---
  var heat = L.heatLayer(D.heat, {radius:18, blur:16, maxZoom:16, max:D.heatMax, minOpacity:.25,
    gradient:{0.2:'#fee391',0.45:'#fe9929',0.7:'#cc4c02',1.0:'#662506'}});

  // --- layer control ---
  function sw(html){ return '<span class="lc-sw">'+html+'</span>'; }
  var overlays = {};
  overlays[sw('<svg width="16" height="16"><circle cx="5" cy="10" r="3.5" fill="'+SEV[2][2]+'"/><circle cx="11" cy="6" r="4.5" fill="'+SEV[0][2]+'"/></svg>')+'<span>'+esc(T.lCrashes)+'</span>'] = crashes;
  overlays[sw('<svg width="16" height="16"><circle cx="8" cy="8" r="7" fill="'+C.ksi[2]+'" fill-opacity=".7" stroke="#fff"/></svg>')+'<span>'+esc(T.lInters)+'</span>'] = inters;
  overlays[sw('<span style="display:block;width:16px;height:10px;border-radius:3px;background:linear-gradient(90deg,#fee391,#fe9929,#cc4c02,#662506)"></span>')+'<span>'+esc(T.lHeat)+'</span>'] = heat;
  overlays[sw('<span style="display:block;width:16px;height:5px;border-radius:3px;background:'+C.lt+';opacity:.55"></span>')+'<span>'+esc(T.lLt)+'</span>'] = lasTunas;
  if (D.schools) {
    var schools = L.featureGroup();
    D.schools.forEach(function(s){
      L.marker([s[0], s[1]], {pane:'stc-poi', title: s[2], alt: s[2], icon: L.divIcon({className:'', html:'<div class="school-ic"></div>', iconSize:[14,14], iconAnchor:[7,7]})})
        .bindPopup('<div class="pp-head" style="--sev:#1b7837"><div class="pp-kicker">'+T.school+'</div><div class="pp-title">'+esc(s[2])+'</div></div>'+
          ((s[3] || s[4] != null) ? '<div class="pp-body">'+esc(s[3])+(s[3] && s[4] != null ? '<br>' : '')+
            (s[4] != null ? esc(f(T.enrollment, {n: n(s[4])})) : '')+'</div>' : ''))
        .addTo(schools);
    });
    overlays[sw('<span style="display:block;width:10px;height:10px;margin:3px;border-radius:3px;background:#1b7837"></span>')+'<span>'+esc(T.lSchools)+'</span>'] = schools;
  }
  if (D.bus) {
    var bus = L.featureGroup();
    D.bus.forEach(function(s){
      var bn = s[2] || T.busStop;
      L.marker([s[0], s[1]], {pane:'stc-poi', title: bn, alt: bn, icon: L.divIcon({className:'', html:'<div class="bus-ic"></div>', iconSize:[12,12], iconAnchor:[6,6]})})
        .bindPopup('<div class="pp-head" style="--sev:#35978f"><div class="pp-kicker">'+T.busStop+'</div><div class="pp-title">'+esc(bn)+'</div></div>'+
          '<div class="pp-body">'+esc(s[3])+(s[4]?esc(f(T.routes, {r: s[4]})):'')+'</div>')
        .addTo(bus);
    });
    overlays[sw('<span style="display:block;width:8px;height:8px;margin:4px;transform:rotate(45deg);background:#35978f"></span>')+'<span>'+esc(T.lBus)+'</span>'] = bus;
  }
  lasTunas.addTo(map); inters.addTo(map); crashes.addTo(map);
  L.control.layers(null, overlays, {collapsed:true, position:'topright'}).addTo(map);

  // --- zoom / navigation ---
  var panel = document.getElementById('stc-panel'), head = document.getElementById('stc-head'), tog = document.getElementById('stc-toggle');
  function isMobile(){ return window.matchMedia('(max-width:640px), (max-height:500px)').matches; }  // same query as the CSS
  function collapsed(){ return panel.classList.contains('collapsed'); }
  function pad(){
    if (isMobile()) {
      var bottom = (collapsed() ? head.offsetHeight + 12 : panel.offsetHeight) + 16;
      return {paddingTopLeft:[20, 64], paddingBottomRight:[20, bottom]};
    }
    if (collapsed()) return {paddingTopLeft:[24, head.offsetHeight + 40], paddingBottomRight:[240, 24]};
    return {paddingTopLeft:[panel.offsetWidth + 40, 32], paddingBottomRight:[240, 32]};
  }
  function go(bounds, tight){
    var o = pad();
    if (tight && !isMobile()) o.paddingBottomRight = [48, o.paddingBottomRight[1]];
    if (RM) { map.fitBounds(bounds, Object.assign({animate:false}, o)); return; }
    map.flyToBounds(bounds, Object.assign({duration:1.2, easeLinearity:0.2}, o));
  }
  function pulse(){
    lasTunas.eachLayer(function(l){ var p = l._path; if (!p) return; p.classList.remove('stc-lt-pulse'); void p.getBBox(); p.classList.add('stc-lt-pulse'); });
  }
  window.stcZoomLasTunas = function(){
    pending = null;
    if (isMobile() && !collapsed()) setCollapsed(true);
    if (!map.hasLayer(lasTunas)) lasTunas.addTo(map);
    map.once('moveend', pulse);
    setTimeout(function(){ go(ltBounds, true); }, isMobile() ? 120 : 0);
  };
  window.stcZoomCity = function(){
    pending = null;
    if (isMobile() && !collapsed()) { setCollapsed(true); setTimeout(function(){ go(boundary.getBounds()); }, 120); return; }
    go(boundary.getBounds());
  };
  var Ctl = L.Control.extend({options:{position:'topright'}, onAdd:function(){
    var d = L.DomUtil.create('div','stc-ctl leaflet-control');
    d.innerHTML = '<button type="button" class="go">{{ this.pin_icon }}'+esc(T.zoomLt)+'</button><button type="button" class="city">'+esc(T.city)+'</button>';
    L.DomEvent.disableClickPropagation(d);
    d.querySelector('.go').onclick = window.stcZoomLasTunas;
    d.querySelector('.city').onclick = window.stcZoomCity;
    return d; }});
  new Ctl().addTo(map);

  // --- views: all / after school / kids / 65+ (also ?view= from the landing page) ---
  var VIEWS = {all:[0,T.vAll], after:[32,T.vAfter], kids:[8,T.vKids], seniors:[16,T.vSeniors]};
  function styleInters(after){
    inters.clearLayers();
    INT.forEach(function(p){
      var mk = p[0], r = p[1];
      if (after) { if (!r[12]) return; mk.setRadius(5 + 4.5*Math.sqrt(r[12])); mk.setStyle({fillColor: C.ksi[2]}); }
      else { mk.setRadius(p[2]); mk.setStyle({fillColor: ksiColor(r[4])}); }
      inters.addLayer(mk);
    });
  }
  var seg = document.querySelectorAll('.seg [data-view]'), note = document.getElementById('stc-view-note'), view = 'all';
  function setView(name, fromUser){
    pending = null; map.closePopup();
    inters.eachLayer(function(l){ if (l.closeTooltip) l.closeTooltip(); });
    var bad = !VIEWS.hasOwnProperty(name);
    if (bad) name = 'all';
    if (bad && name !== view) fromUser = true;  // drop an unknown ?view= from the URL
    if ((name === 'after') !== (view === 'after') || bad) styleInters(name === 'after');
    view = name;
    document.body.classList.toggle('stc-after', name === 'after');
    var bit = VIEWS[name][0], shown = 0;
    crashes.clearLayers();
    ALL.forEach(function(p){ if (!bit || (p[1] & bit)) { crashes.addLayer(p[0]); if (p[0].options.className === 'stc-dot') shown++; } });
    if (!map.hasLayer(crashes)) crashes.addTo(map);
    if (name === 'after' && typeof schools !== 'undefined' && !map.hasLayer(schools)) schools.addTo(map);
    for (var i = 0; i < seg.length; i++) seg[i].setAttribute('aria-checked', String(seg[i].getAttribute('data-view') === name));
    note.textContent = f(VIEWS[name][1], {n: n(shown)});
    if (bad) fromUser = true;
    if (fromUser && window.history && history.replaceState) {
      try { var u = new URL(location.href); if (bit) u.searchParams.set('view', name); else u.searchParams.delete('view'); history.replaceState(null, '', u); } catch (e) {}
    }
  }
  for (var si = 0; si < seg.length; si++) seg[si].addEventListener('click', function(){ setView(this.getAttribute('data-view'), true); });
  Array.prototype.forEach.call(document.querySelectorAll('[data-view-go]'), function(b){
    b.addEventListener('click', function(){
      setView(b.getAttribute('data-view-go'), true);
      if (isMobile() && !collapsed()) setCollapsed(true);
      window.stcZoomCity();
    });
  });
  Array.prototype.forEach.call(document.querySelectorAll('[data-go]'), function(b){
    b.addEventListener('click', b.getAttribute('data-go') === 'lt' ? window.stcZoomLasTunas : window.stcZoomCity);
  });
  var q = null, pending = null;
  map.on('dragstart', function(){ pending = null; });
  try { q = new URLSearchParams(location.search).get('view'); } catch (e) {}
  if (q != null) { q = String(q).trim().toLowerCase().slice(0, 20); }
  Array.prototype.forEach.call(document.querySelectorAll('.int-link'), function(b){
    b.addEventListener('click', function(){
      var mk = BYNAME[b.getAttribute('data-int')]; if (!mk) return;
      if (!inters.hasLayer(mk)) setView('all', true);
      if (!map.hasLayer(inters)) inters.addTo(map);
      if (isMobile() && !collapsed()) setCollapsed(true);
      pending = mk;
      map.once('moveend', function(){ if (pending === mk) { pending = null; mk.openPopup(); } });
      if (RM) map.setView(mk.getLatLng(), 16, {animate:false}); else map.flyTo(mk.getLatLng(), 16, {duration:1});
    });
  });
  document.addEventListener('keydown', function(e){ if (e.key === 'Escape') map.closePopup(); });
  map.on('popupopen', function(e){
    if (pending && e.popup._source !== pending) pending = null;
    if (isMobile() && !collapsed()) {
      setCollapsed(true);
      setTimeout(function(){ syncSheet(); if (map.hasLayer(e.popup)) { e.popup.update(); if (e.popup._adjustPan) e.popup._adjustPan(); } }, 450);
    }
  });
  // any direct map interaction (wheel, +/-, tap, keys) cancels a link's pending popup
  ['wheel', 'mousedown', 'touchstart', 'keydown'].forEach(function(ev){
    map.getContainer().addEventListener(ev, function(){ pending = null; }, {passive: true, capture: true});  // capture: controls stop bubbling
  });
  L.control.zoom({position:'topright', zoomInTitle:T.zoomIn, zoomOutTitle:T.zoomOut}).addTo(map);
  var lt_ = document.querySelector('.leaflet-control-layers-toggle');
  if (lt_) { lt_.setAttribute('aria-label', T.layers); lt_.title = T.layers; }
  var ll_ = document.querySelector('.leaflet-control-layers-list');
  if (ll_) ll_.setAttribute('data-title', T.layers);
  // language links keep the current view (?view=...)
  Array.prototype.forEach.call(document.querySelectorAll('#stc-panel .langs a'), function(a){
    a.addEventListener('click', function(){  // carry only the (already validated) view, nothing else from the URL
      a.href = a.getAttribute('href').split('?')[0] + (view && view !== 'all' ? '?view=' + encodeURIComponent(view) : '');
    });
  });
  L.control.scale({position:'bottomleft', maxWidth:110}).addTo(map);

  // --- collapsible panel / bottom sheet ---
  var lastPopMax = null;
  function sideControls(){  // left edge and bottom of the top-right control column
    var l = Infinity, b = 0;
    Array.prototype.forEach.call(document.querySelectorAll('.leaflet-top.leaflet-right .leaflet-control'), function(c){
      if (!c.offsetHeight) return;
      var r = c.getBoundingClientRect(); l = Math.min(l, r.left); b = Math.max(b, r.bottom);
    });
    return {left: l, bottom: b};
  }
  function syncSheet(){
    document.documentElement.style.setProperty('--sheet-h', (isMobile() ? panel.offsetHeight : 0) + 'px');
    // keep popups clear of the floating panel, legend, controls and bottom sheet, and no taller than the space left
    var o = L.Popup.prototype.options, lg = document.getElementById('stc-legend');
    var W = map.getContainer().clientWidth, H = map.getContainer().clientHeight, popMax;
    if (isMobile()) {
      var attr = document.querySelector('.leaflet-control-attribution'), sc = sideControls();
      var beside = isFinite(sc.left) && sc.left >= 320 + 32;  // wide (sideways) phone: popup fits left of the controls
      var topEdge = beside ? 16 : (isFinite(sc.left) ? sc.bottom : 64) + 12;
      var bottomEdge = Math.min(panel.getBoundingClientRect().top, attr && attr.offsetHeight ? attr.getBoundingClientRect().top : H) - 12;
      o.autoPanPaddingTopLeft = [16, topEdge];
      o.autoPanPaddingBottomRight = [beside ? W - sc.left + 12 : 16, Math.max(16, H - bottomEdge)];
      popMax = bottomEdge - topEdge - 24;  // 24 = popup tip
    }
    else {
      o.autoPanPaddingTopLeft = collapsed() ? [24, head.offsetHeight + 40] : [panel.offsetWidth + 40, 24];
      o.autoPanPaddingBottomRight = [(lg && lg.offsetWidth ? lg.offsetWidth + 40 : 24), 24];
      popMax = H - 24 - 24 - 24;
    }
    popMax = Math.max(140, Math.round(popMax));
    if (popMax !== lastPopMax) {  // layout settled: refit an open popup to the new space
      lastPopMax = popMax;
      document.documentElement.style.setProperty('--pop-max', popMax + 'px');
      var pp = map._popup;
      if (pp && map.hasLayer(pp)) { pp.update(); if (pp._adjustPan) pp._adjustPan(); }
    }
  }
  if (window.ResizeObserver) new ResizeObserver(syncSheet).observe(panel);
  function setCollapsed(c){
    panel.classList.toggle('collapsed', c);
    document.body.classList.toggle('stc-collapsed', c);
    tog.setAttribute('aria-label', c ? T.expand : T.collapse);
    tog.setAttribute('aria-expanded', String(!c));
    var wrap = document.getElementById('stc-wrap');
    if (c && wrap.contains(document.activeElement)) tog.focus();
    wrap.inert = c;
    syncSheet();
  }
  document.addEventListener('transitionend', function(e){  // the sheet and the attribution bar both slide; resync after each
    if (e.target.closest && e.target.closest('#stc-panel, .leaflet-control-container')) syncSheet();
  });
  head.addEventListener('click', function(e){ if (e.target.closest('a')) return; setCollapsed(!collapsed()); });
  L.DomEvent.disableClickPropagation(panel); L.DomEvent.disableScrollPropagation(panel);
  var leg = document.getElementById('stc-legend');
  if (leg) { L.DomEvent.disableClickPropagation(leg); L.DomEvent.disableScrollPropagation(leg); }
  window.addEventListener('resize', syncSheet);
  map.on('resize', function(){ lastPopMax = null; syncSheet(); });  // rotation: refit and re-pan an open popup after Leaflet resizes
  setCollapsed(isMobile());
  if (isMobile()) { map.options.zoomSnap = 0.25; }
  map.fitBounds(boundary.getBounds(), Object.assign({animate:false}, pad()));
  if (isMobile()) { map.setZoom(map.getZoom() + 0.75, {animate:false}); map.panBy([-85, 40], {animate:false}); }
  view = null;
  setView(q || 'all', q != null);
  (function(){  // ask for a note once per browser, only after someone has really used the map
    try { if (localStorage.getItem('stc-nudge') === '1') return; } catch (e) {}
    var uses = 0, shown = false;
    function show(){
      if (shown) return; shown = true;
      try { localStorage.setItem('stc-nudge', '1'); } catch (e) {}
      var d = document.createElement('div'), p = document.createElement('p'), a = document.createElement('a'), x = document.createElement('button');
      d.id = 'stc-nudge'; d.setAttribute('role', 'status');
      p.textContent = T.nudgeQ; a.className = 'btn primary'; a.href = '../#reviews'; a.textContent = T.nudgeGo;
      x.type = 'button'; x.className = 'x'; x.setAttribute('aria-label', T.nudgeClose); x.textContent = '\u00d7';
      x.addEventListener('click', function(){ d.parentNode && d.parentNode.removeChild(d); });
      d.appendChild(p); d.appendChild(a); d.appendChild(x); document.body.appendChild(d);
      L.DomEvent.disableClickPropagation(d);
    }
    function used(){ if (++uses === 3) setTimeout(show, 4000); }  // 3 crashes opened or views changed, then a short pause
    map.on('popupopen', used);
    Array.prototype.forEach.call(document.querySelectorAll('.seg [data-view], [data-view-go], .int-link'), function(b){ b.addEventListener('click', used); });
    setTimeout(function(){ if (uses) show(); }, 90000);  // or 90 s on the map with at least one tap
  })();
  window.stcMap = map;
})();
{% endmacro %}
""")


class StcScript(MacroElement):
    def __init__(self, **kw):
        super().__init__()
        self._name = "StcScript"
        self._template = SCRIPT
        for k, v in kw.items():
            setattr(self, k, v)


def build_map(c, counts, v, streets, boundary, h, lang: str = "en") -> dict:
    crashes = crash_payload(c, v, lang)
    a = audience.audience_stats(c, v, counts)
    inters = intersection_payload(c, counts)
    lt = las_tunas_main(streets)
    bnd = boundary.copy()
    bnd["geometry"] = bnd.to_crs(2229).simplify(15).to_crs(4326)

    plot = c[c["lat"].notna() & ~c["coord_outlier"]]
    heat_w = plot["is_ksi"].map({True: 1.0, False: 1 / 3}).astype(float)
    heat = [[round(a, 6), round(b, 6), round(w, 3)] for a, b, w in zip(plot["lat"], plot["lon"], heat_w)]

    last_year = int(c["year"].max())
    last_dt = c["collision_datetime"].max()
    p2_months = (last_year - (P1[1] + 1)) * 12 + last_dt.month
    data = {
        "crashes": crashes, "inters": inters, "heat": heat, "heatMax": 4.0,
        "boundary": gdf_to_geojson(bnd), "lasTunas": gdf_to_geojson(lt),
        "lastYear": last_year, "lastYearPartial": bool(last_dt.month < 12),
        "lastYearLabel": i18n.partial_year_label(last_dt, lang), "p1Years": P1[1] - P1[0] + 1, "p2Years": round(p2_months / 12, 3),
    }
    data.update(optional_layers(lang))

    pts = gpd.GeoSeries(gpd.points_from_xy(plot["lon"], plot["lat"]), crs=4326).to_crs(2229)
    h["lt_spatial"] = int((pts.distance(streets[streets["name"] == LAS_TUNAS].to_crs(2229).union_all()) <= SPATIAL_CHECK_FT).sum())

    period = i18n.period_short(h["date_min"], h["date_max"], lang, spaced=True)
    period_short = i18n.period_short(h["date_min"], h["date_max"], lang)
    refs = [str(ref) for ref, _ in h["tims_check"].values()]
    tims_s = ("、".join(refs) if lang.startswith("zh") else
              ", ".join(refs[:-1]) + {"en": " and ", "vi": " và ", "es": " y "}[lang] + refs[-1])
    hv = dict(h)
    hv.update(n_s=i18n.num(h["n"], lang), lt_s=i18n.num(h["lt"], lang), lt_pct=i18n.pct(h["lt"], h["n"], lang),
              shown_s=i18n.num(h["n"] - h["hidden"], lang), pm_pct=pct(h["pm"], h["n"]),
              pm_hours_pct=pct(15, 168), matched_s=fmt(h["matched"]),
              hidden_mi_s=f"{h['hidden_mi'][0]:.1f}–{h['hidden_mi'][1]:.1f}",
              top3=[(title_name(nm), k, ksi) for nm, k, ksi in h["top3"]],
              tims_s=tims_s)
    assert all(ref == ours for ref, ours in h["tims_check"].values()), "intersection counts no longer match TIMS"

    t = i18n.MAP[lang]
    desc = t["desc"].format(n=i18n.num(h["n"], lang), period=period_short, killed=h["killed"], serious=h["serious"],
                            lt_pct=i18n.pct(h["lt"], h["n"], lang))
    m = folium.Map(location=[34.104, -118.058], zoom_start=14, tiles=None, control_scale=False,
                   prefer_canvas=False, zoom_control=False)
    m.default_js = []
    m.default_css = []
    # CARTO Positron now serves "API KEY REQUIRED" tiles without a key -> Esri Light Gray (keyless).
    esri = "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_{}/MapServer/tile/{{z}}/{{y}}/{{x}}"
    folium.TileLayer(
        tiles=esri.format("Base"),
        attr=(t["basemap"].format(osm='<a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>')
              + ' · ' + t["attribution"]),
        name="Light gray", max_native_zoom=16, max_zoom=19, control=False,
    ).add_to(m)
    folium.TileLayer(tiles=esri.format("Reference"), attr="&nbsp;", name="Labels", max_native_zoom=16, max_zoom=19,
                     control=False, overlay=True).add_to(m)

    root = m.get_root()
    root.title = t["title"]
    layers_uri = svg_uri(LAYERS_ICON)
    leaflet_css = (vendor("leaflet.css")
                   .replace("url(images/layers.png)", f'url("{layers_uri}")')
                   .replace("url(images/layers-2x.png)", f'url("{layers_uri}")'))
    head_html = f"""
<meta name="description" content="{desc}">
<meta property="og:title" content="{t['title']}">
<meta property="og:description" content="{desc}">
<meta property="og:type" content="website">\n<meta name="author" content="Dante Fernandez">
<meta name="twitter:card" content="summary">
<meta name="theme-color" content="#4b2991">
<link rel="icon" type="image/svg+xml" href="{svg_uri(FAVICON)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap">"""
    root.header.add_child(Element(head_html), name="stc_meta")
    root.header.add_child(Element(f"<style>{leaflet_css}</style>"), name="leaflet_css_inline")
    root.header.add_child(Element(f"<style>{CSS}</style>"), name="stc_css")
    root.header.add_child(Element(f"<script>{vendor('leaflet.js')}</script>"), name="leaflet_js_inline")
    root.header.add_child(Element("<script>" + vendor("leaflet-heat.js").replace('getContext("2d")', 'getContext("2d",{willReadFrequently:true})') + "</script>"), name="leaflet_heat_inline")
    legend = legend_html(int(counts["crashes_total"].max()), lang)
    root.html.add_child(Element(PANELS.get_template(f"{lang}.html.j2").render(
        h=hv, period=period, period_short=period_short, radius=MATCH_RADIUS_FT, legend=legend,
        last_year=last_year, last_month=i18n.month_name(last_dt, lang), hours_svg=hour_chart(c, lang), pin_icon=PIN_ICON,
        langs=i18n.switcher(lang, "map/"),
        a=dict(a, hotspots=[dict(x, name=title_name(x["name"])) for x in a.get("hotspots", [])]),
        a_pct_crashes=pct(a["after_school"], a["n"], 0), a_pct_hours=pct(a["week_hours"], 168, 0),
        kid_peak=i18n.hour_label(a["kid_peak_hour"], lang),
        sr_pct=pct(a["seniors"]["walk_bike_ksi"], a["seniors"]["walk_bike"], 0),
        kid_pct=pct(a["kids"]["walk_bike_ksi"], a["kids"]["walk_bike"], 0),
        all_pct=f"{100 * a['all_walk_bike_ksi_pct']:.0f}%")))
    stagger = {0: 700, 1: 450, 2: 200, 3: 0}  # least severe land first, fatal last
    sev_js = [[s[0], i18n.tr(i18n.SEVERITY, s[1], lang), s[2], s[3], s[4], stagger[i]] for i, s in enumerate(SEVERITY)]
    StcScript(data=json.dumps(data, separators=(",", ":"), ensure_ascii=False), sev=json.dumps(sev_js),
              colors=json.dumps({"ped": PED_RING, "bike": BIKE_RING, "lt": LT_COLOR, "ksi": KSI_COLORS, "accent": ACCENT}),
              pin_icon=PIN_ICON, T=i18n.js_strings(lang)).add_to(m)
    path = map_path(lang)
    m.save(str(path))

    out = path.read_text()
    out = out.replace("<html>", f'<html lang="{i18n.LANGS[lang]["code"]}">', 1)
    out = re.sub(r"initial-scale=1\.0, maximum-scale=1\.0, user-scalable=no", "initial-scale=1.0", out)
    assert "user-scalable=no" not in out, "pinch zoom still disabled"
    path.write_text(out)
    assert "<script src=" not in out, "external script referenced"
    ext_css = [l for l in out.split('<link rel="stylesheet" href="')[1:] if not l.startswith("https://fonts.googleapis.com")]
    assert not ext_css, "external stylesheet referenced"
    return {"optional": [k for k in ("schools", "bus") if k in data], "period": period_short}


# ----------------------------------------------------------------------------------------------
# Las Tunas fact sheet
# ----------------------------------------------------------------------------------------------
def build_summary(c, counts, v, h, period):
    lt = c[c["on_las_tunas"]].copy()
    n_lt, n = len(lt), len(c)
    # victims on located (crash-file) cases only; the victims-only cases have no road names
    vic = v.merge(c[["CASE_ID", "on_las_tunas", "intersection_id"]], on="CASE_ID", how="inner")
    vlt = vic[vic["on_las_tunas"]]
    hurt = vlt[vlt["is_injured"] | vlt["is_killed"]]
    allhurt = vic[vic["is_injured"] | vic["is_killed"]]
    last_year = int(c["year"].max())
    last_dt = c["collision_datetime"].max()
    full_last = last_year - 1 if last_dt.month < 12 else last_year
    names = counts.set_index("intersection_id")["name"]
    n_fatal_lt = int(lt["is_fatal"].sum())
    lt_serious = int(vlt["is_serious_injury"].sum())
    lt_ksi18, city_ksi18 = int(lt.loc[lt["year"] >= 2018, "is_ksi"].sum()), int(c.loc[c["year"] >= 2018, "is_ksi"].sum())
    lt_bike, lt_pm = int(lt["is_bicycle"].sum()), int(lt["pm_peak"].sum())
    top3 = "; ".join(f"{title_name(nm)} ({k})" for nm, k, _ in h["top3"])
    tims = " / ".join(str(ref) for ref, _ in h["tims_check"].values())

    L = ["# Las Tunas Dr: crash fact sheet", "",
         f"Temple City, CA · injury crashes, {period} · Source: UC Berkeley SafeTREC (TIMS) · Prepared by Dante Fernandez", "",
         "**KSI** = a crash where someone was killed or seriously injured. **Las Tunas** = crashes the police report "
         "places on Las Tunas Dr or at one of its cross streets.", ""]

    L += ["## How to frame Las Tunas", "",
          f"- **Lead with volume.** Las Tunas Dr has **{pct(n_lt, n)} of all injury crashes in the city** "
          f"({fmt(n_lt)} of {fmt(n)}). The three intersections with the most crashes are all on it: {top3}.",
          f"- **Don't lead with deaths.** {n_fatal_lt} of the city's {h['fatal_crashes']} fatal crashes were on Las Tunas. "
          "Make the case on crash volume and serious injuries.",
          f"- **Cite serious injuries from 2018 on only.** Since 2018, Las Tunas has {lt_ksi18} of the city's "
          f"{city_ksi18} KSI crashes ({pct(lt_ksi18, city_ksi18)}). Earlier years undercount serious injuries (see Notes).", ""]

    L += ["## Key numbers", "",
          "| Measure | Las Tunas | Citywide | Las Tunas share |", "|:---|---:|---:|---:|",
          f"| Injury crashes | {fmt(n_lt)} | {fmt(n)} | {pct(n_lt, n)} |",
          f"| KSI crashes | {h['lt_ksi']} | {h['ksi_crashes']} | {pct(h['lt_ksi'], h['ksi_crashes'])} |",
          f"| People seriously injured | {lt_serious} | {h['serious']} | {pct(lt_serious, h['serious'])} |",
          f"| Pedestrian crashes | {h['lt_ped']} | {h['ped']} | {pct(h['lt_ped'], h['ped'])} |",
          f"| Bicycle crashes | {lt_bike} | {h['bike']} | {pct(lt_bike, h['bike'])} |",
          f"| Weekday 3–6 PM crashes | {lt_pm} | {h['pm']} | {pct(lt_pm, h['pm'])} |",
          f"| Fatal crashes | {n_fatal_lt} | {h['fatal_crashes']} | {pct(n_fatal_lt, h['fatal_crashes'])} |", ""]

    years = list(range(int(c["year"].min()), last_year + 1))
    yc = lambda d: d.groupby("year").size().reindex(years, fill_value=0).astype(int)
    lt_y, lt_k, lt_p, city_y = yc(lt), yc(lt[lt["is_ksi"]]), yc(lt[lt["is_pedestrian"]]), yc(c)
    rows = ["| Year | Crashes | KSI crashes | Pedestrian crashes | Share of city crashes |", "|:---|---:|---:|---:|---:|"]
    for y in years:
        lbl = f"{y} (Jan–{last_dt:%b})" if y == last_year and last_dt.month < 12 else str(y)
        rows.append(f"| {lbl} | {lt_y[y]} | {lt_k[y] if y >= 2018 else '—'} | {lt_p[y]} | {pct(lt_y[y], city_y[y])} |")
    a, b = lt_y.loc[P1[0]:P1[1]], lt_y.loc[P1[1] + 1:full_last]
    k1, k2 = lt_k.loc[2018:P1[1]], lt_k.loc[P1[1] + 1:full_last]
    L += ["## By year", ""] + rows + ["",
          f"Average per year: {a.mean():.1f} crashes in {P1[0]}–{P1[1]} vs {b.mean():.1f} in {P1[1] + 1}–{full_last}; "
          f"KSI crashes {k1.mean():.1f} in 2018–{P1[1]} vs {k2.mean():.1f} in {P1[1] + 1}–{full_last}. "
          "KSI before 2018 is left blank because it is not comparable (see Notes).", ""]

    hrs = lt.groupby("hour").size().reindex(range(24), fill_value=0)
    pk = int(hrs.idxmax())

    def hl(hh):
        return f"{(hh % 12) or 12} {'AM' if hh < 12 else 'PM'}"
    dow = lt.groupby("weekday").size()
    dark = lt["lighting_desc"].fillna("").str.startswith("Dark")
    pm_any = int(lt["hour"].between(15, 17).sum())
    L += ["## When", "",
          f"- **Afternoons:** {pm_any} crashes ({pct(pm_any, n_lt)}) happened 3–6 PM. On weekdays alone that window has "
          f"{lt_pm} ({pct(lt_pm, n_lt)}), though it is only {pct(15, 168)} of the hours in a week. "
          f"Busiest hour: {hl(pk)}–{hl((pk + 1) % 24)} ({int(hrs.max())} crashes).",
          f"- **Busiest day:** {dow.idxmax()} ({int(dow.max())} crashes, {pct(dow.max(), n_lt)}).",
          f"- **After dark:** {int(dark.sum())} crashes ({pct(dark.sum(), n_lt)}), including "
          f"{int((dark & lt['is_ksi']).sum())} of {h['lt_ksi']} KSI crashes and "
          f"{int((dark & lt['is_pedestrian']).sum())} of {h['lt_ped']} pedestrian crashes.", ""]

    plain = {"Traffic signals and signs": "Ignoring a traffic signal or sign",
             "Automobile right of way": "Failing to yield to another vehicle",
             "Unsafe speed": "Unsafe speed",
             "Following too closely": "Following too closely",
             "Pedestrian right of way": "Failing to yield to a pedestrian",
             "Improper turning": "Improper turn"}
    cz = (lt.groupby("pcf_viol_category_desc").agg(Crashes=("CASE_ID", "size"), KSI=("is_ksi", "sum"))
          .sort_values("Crashes", ascending=False).head(6))
    assert set(cz.index) <= set(plain), set(cz.index) - set(plain)
    ct = lt["type_of_collision_desc"].value_counts().head(3)
    L += ["## Main causes (as reported by police)", "",
          "| Cause | Crashes | Share | KSI crashes |", "|:---|---:|---:|---:|"]
    L += [f"| {plain[k]} | {int(r['Crashes'])} | {pct(r['Crashes'], n_lt)} | {int(r['KSI'])} |" for k, r in cz.iterrows()]
    L += ["", "Most common crash types: " + ", ".join(f"{k.lower()} {v} ({pct(v, n_lt)})" for k, v in ct.items()) + ".", ""]

    on = counts[counts["street_names"].apply(lambda s: LAS_TUNAS in list(s)) & (counts["crashes_total"] > 0)]
    on = on.sort_values(["crashes_total", "crashes_ksi"], ascending=False).head(10)
    L += ["## Top 10 intersections on Las Tunas", "",
          "| # | Intersection | Crashes | KSI crashes | Pedestrian | Bicycle |", "|:---|:---|---:|---:|---:|---:|"]
    L += [f"| {i} | {title_name(r['name'])} | {int(r['crashes_total'])} | {int(r['crashes_ksi'])} | {int(r['crashes_ped'])} | "
          f"{int(r['crashes_bike'])} |" for i, (_, r) in enumerate(on.iterrows(), 1)]
    sig = "All 10 have traffic signals." if on["signalized"].all() else f"{int(on['signalized'].sum())} of 10 have traffic signals."
    L += ["", f"{sig} A crash counts toward an intersection if it happened within {MATCH_RADIUS_FT} ft of it. "
          f"This reproduces TIMS's own counts for the top three ({tims}).", ""]

    lp = lt[lt["is_pedestrian"]]
    pv = vlt[vlt["victim_role_desc"] == "Pedestrian"]
    bv = vlt[vlt["victim_role_desc"] == "Bicyclist"]
    in_xwalk = int((lp["ped_action_desc"] == "Crossing in crosswalk at intersection").sum())
    yield_ped = int((lp["pcf_viol_category_desc"] == "Pedestrian right of way").sum())
    pl = lp["intersection_id"].map(lambda i: title_name(names[i]) if pd.notna(i) else None).value_counts()
    groups = (("Children 14 and under", lambda d: d["victim_age"] <= 14), ("Adults 65 and over", lambda d: d["victim_age"] >= 65))
    age_lines = []
    for label, f in groups:
        g, gc = hurt[f(hurt).fillna(False)], allhurt[f(allhurt).fillna(False)]
        nped = int((g["victim_role_desc"] == "Pedestrian").sum())
        age_lines.append(f"- **{label}:** {len(g)} hurt on Las Tunas ({pct(len(g), len(gc))} of {len(gc)} citywide), "
                         f"{int(g['is_killed'].sum())} killed, {int(g['is_serious_injury'].sum())} seriously injured"
                         + (f"; {nped} were pedestrians." if nped else "."))
    L += ["## Pedestrians, bicyclists, children and older adults", "",
          f"- **Pedestrians:** {len(lp)} crashes, {int(lp['is_ksi'].sum())} KSI. {int(pv['is_serious_injury'].sum())} pedestrians "
          f"seriously injured, {int(pv['is_killed'].sum())} killed. In {in_xwalk} of the {len(lp)} crashes the pedestrian was "
          f"in a crosswalk at an intersection, and in {yield_ped} the main cause was a driver failing to yield. "
          f"Most at one spot: {pl.index[0]} ({int(pl.iloc[0])}).",
          f"- **Bicyclists:** {lt_bike} crashes; {int(bv['is_serious_injury'].sum())} bicyclist seriously injured, "
          f"{int(bv['is_killed'].sum())} killed."] + age_lines + [""]

    vv = v.copy()
    vv["yr"] = vv["ACCIDENT_YEAR"].astype(int)
    code5 = vv[vv["VICTIM_DEGREE_OF_INJURY"].astype(str) == "5"].groupby("yr").size()
    ksi_y = c[c["is_ksi"]].groupby("year").size().reindex(years, fill_value=0)
    L += ["## Notes", "",
          f"- **Source:** UC Berkeley SafeTREC TIMS, which uses California's statewide crash reports (SWITRS). Covers {period}; "
          f"{last_year} is partial. Includes only crashes where someone was hurt or killed.",
          f"- **Serious injuries before 2018:** the \"suspected serious injury\" category barely appears before 2018 "
          f"({int(code5.loc[code5.index < 2018].sum())} victim{'' if code5.loc[code5.index < 2018].sum() == 1 else 's'} in 2015–2017 vs {int(code5.loc[code5.index >= 2018].sum())} since). "
          f"Citywide KSI crashes go from {ksi_y.loc[2015:2017].mean():.1f}/yr in 2015–2017 to {ksi_y.loc[2018:full_last].mean():.1f}/yr in "
          f"2018–{full_last}. That is a change in how injuries were recorded, not a real jump.",
          f"- **Deaths:** {h['killed']} people were killed citywide. {h['killed_missing_cases']} of those deaths "
          f"(a pedestrian, in 2025) is in the victim records without a crash location, so it can't be placed on or off "
          f"Las Tunas and isn't on the map. Victim counts on this sheet use only crashes with a location.",
          "- **Two ways of counting:** the Las Tunas totals use the street names in the police report; the intersection "
          "table uses distance. The two differ slightly for crashes at cross streets or mid-block."]
    SUMMARY_MD.write_text("\n".join(L) + "\n")


def main():
    c, counts, v, streets, boundary = load()
    h = headline(c, counts, v)
    for name, (ref, ours) in h["tims_check"].items():
        if ref != ours:
            print(f"WARNING: {name}: TIMS {ref} vs ours {ours}")
    for lang in i18n.LANGS:
        info = build_map(c, counts, v, streets, boundary, h, lang)
        size = map_path(lang).stat().st_size
        print(f"wrote {map_path(lang).relative_to(ROOT)} ({size / 1e6:.2f} MB); optional layers: {info['optional'] or 'none'}")
        if lang == "en":
            build_summary(c, counts, v, h, info["period"])
    print(f"wrote {SUMMARY_MD.relative_to(ROOT)}")
    print(f"crashes {h['n']} | killed {h['killed']} (crash file {h['killed_crashfile']}) | seriously injured {h['serious']} | "
          f"ped crashes {h['ped']} | wkday 3-6PM {h['pm']} ({pct(h['pm'], h['n'])}) | Las Tunas {h['lt']} ({pct(h['lt'], h['n'])}), "
          f"spatial check {h['lt_spatial']} | hidden {h['hidden']} ({h['hidden_mi'][0]:.1f}-{h['hidden_mi'][1]:.1f} mi), "
          f"outside drawn {h['outside_drawn']} (>{BOUNDARY_BUFFER_FT} ft: {h['outside_drawn_far']})")
    print("top3:", h["top3"])


if __name__ == "__main__":
    main()
