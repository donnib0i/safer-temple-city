"""One street graph for the 21 cities + 1 mile: no seams at city lines, one-ways, turn restrictions, traffic volumes.

    python -X utf8 src/safer_route_graph.py        # cache/safer_route/osm.json + hpms.json -> cache/safer_route/graph.pkl

Pieces
  segment   street between two graph nodes (an OpenStreetMap node where streets meet or end)
  junction  street nodes of 3+ legs, joined when a piece of street up to JOIN_FT connects them. A divided road crossing
            another divided road is 4 map nodes but ONE junction, so a trip through it pays its risk once.
  arc       one segment in one allowed direction. Routing runs on arcs (not nodes), so banned turns and turn delays work.
Freeways are not in the graph at all, and neither are their ramps (motorway, motorway_link are never downloaded).

Volumes: vehicles a day from HPMS 2020 where a counted section lies on the street, else a typical number for that kind of
street (an ESTIMATE, `vol_src` says which). There is no pedestrian count anywhere in the area.
"""
from __future__ import annotations

import json
import math
import pickle
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd
from pyproj import Transformer
from shapely import STRtree
from shapely.geometry import LineString, Point

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "cache" / "safer_route"
STREETS = ("trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street")
WALK_ONLY = ("pedestrian", "footway", "path", "steps")
JOIN_FT = 100.0
MPH = {"trunk": 45, "primary": 38, "secondary": 35, "tertiary": 30, "unclassified": 25, "residential": 25, "living_street": 15}
TYPICAL_VOL = {"trunk": 28000, "primary": 25000, "secondary": 15000, "tertiary": 6000, "unclassified": 2000,
               "residential": 700, "living_street": 200}          # only a fallback; replaced by the area's own medians where counted
SPEED_FACTOR = 0.85                                               # nobody holds the limit from corner to corner
SIGNAL_S, STOP_S, LEFT_S, RIGHT_S = 14.0, 6.0, 7.0, 2.0           # average delays, not live traffic
WALK_FTS, WALK_SIGNAL_S = 4.4, 18.0                               # 3 mph
HPMS_DEFAULTS = {10, 111, 450}                                    # placeholder numbers in the federal file, not counts
UTURN = 175.0


@dataclass
class Graph:
    xy: np.ndarray                 # node x, y in feet (EPSG 2229)
    lonlat: np.ndarray
    osm: np.ndarray                # node -> OSM id
    seg: pd.DataFrame              # a, b, cls, name, ft, oneway, mph, lanes, vol, vol_src, drive, walk, ja, jb
    geom: list                     # segment -> [(x, y), ...] in feet
    node_j: np.ndarray             # node -> junction or -1
    junc: pd.DataFrame             # x, y, legs, signal, stop, vol, vol_minor, cls, lanes
    banned: set = field(default_factory=set)      # (segment in, node, segment out)

    def arcs(self) -> pd.DataFrame:
        """Driving arcs: each segment once per allowed direction."""
        s = self.seg[self.seg["drive"]]
        f = pd.DataFrame(dict(seg=s.index, u=s["a"], v=s["b"], fwd=True))
        r = s[~s["oneway"]]
        out = pd.concat([f, pd.DataFrame(dict(seg=r.index, u=r["b"], v=r["a"], fwd=False))], ignore_index=True)
        # junction paid when the arc enters one from outside; pieces inside a junction are free
        ju, jv = self.node_j[out["u"]], self.node_j[out["v"]]
        out["enter"] = np.where((jv >= 0) & (ju != jv), jv, -1)
        out["inside"] = (jv >= 0) & (ju == jv)
        return out


def heading(p, q) -> float:
    return math.degrees(math.atan2(q[0] - p[0], q[1] - p[1]))


def turn_angle(h_in: float, h_out: float) -> float:
    """-180..180, positive = right."""
    return (h_out - h_in + 180) % 360 - 180


def arc_headings(g: Graph, arcs: pd.DataFrame, probe: float = 60.0) -> tuple[np.ndarray, np.ndarray]:
    """Heading at the start and at the end of each arc, measured over the first/last ~60 ft."""
    hs, he = {}, {}
    for s in set(arcs["seg"]):
        L = LineString(g.geom[s])
        d = min(probe, L.length)
        c = g.geom[s]
        p, q = L.interpolate(d), L.interpolate(L.length - d)
        hs[s], he[s] = heading(c[0], (p.x, p.y)), heading((q.x, q.y), c[-1])
    start = [hs[s] if f else he[s] + 180 for s, f in zip(arcs["seg"], arcs["fwd"])]
    end = [he[s] if f else hs[s] + 180 for s, f in zip(arcs["seg"], arcs["fwd"])]
    return np.array(start), np.array(end)


def turns(g: Graph, arcs: pd.DataFrame) -> pd.DataFrame:
    """Every allowed move from one arc to the next: i, j, kind (0 straight, 1 right, 2 left). U-turns only at dead ends."""
    hs, he = arc_headings(g, arcs)
    out_of = defaultdict(list)
    seg, u, v = arcs["seg"].to_numpy(), arcs["u"].to_numpy(), arcs["v"].to_numpy()
    for j in range(len(arcs)):
        out_of[u[j]].append(j)
    I, J, K = [], [], []
    for i in range(len(arcs)):
        opts = out_of[v[i]]
        for j in opts:
            if seg[j] == seg[i] and u[i] != u[j]:          # straight back where you came from
                if len(opts) > 1:
                    continue
                k = 0
            elif (seg[i], v[i], seg[j]) in g.banned:
                continue
            else:
                t = turn_angle(he[i], hs[j])
                if abs(t) > UTURN:
                    continue
                k = 0 if abs(t) < 40 else 1 if t > 0 else 2
            I.append(i), J.append(j), K.append(k)
    return pd.DataFrame(dict(i=I, j=J, kind=K))


def restriction_pairs(rel: dict, segs_of_way: dict, ends: dict) -> list[tuple[int, int, int]]:
    """A turn restriction with a single via node -> the (in, node, out) moves it forbids. Time-limited ones are skipped."""
    t = rel.get("tags", {})
    kind = t.get("restriction")
    if not kind or not kind.startswith(("no_", "only_")) or "on_red" in kind:
        return []
    m = defaultdict(list)
    for x in rel["members"]:
        m[x["role"]].append(x)
    if len(m["via"]) != 1 or m["via"][0]["type"] != "node" or not m["from"] or not m["to"]:
        return []
    n = m["via"][0]["ref"]
    at = lambda xs: [s for x in xs for s in segs_of_way.get(x["ref"], []) if n in ends[s]]
    fr, to = at(m["from"]), at(m["to"])
    if kind.startswith("no_"):
        return [(a, n, b) for a in fr for b in to]
    if not to:                      # the only allowed way out isn't in our graph (a freeway ramp): can't apply it
        return []
    others = [s for s in ends["@", n] if s not in to]
    return [(a, n, b) for a in fr for b in others if b != a]


def oneway_of(t: dict) -> int:
    v = t.get("oneway")
    if v == "-1":
        return -1
    return int(v in ("yes", "true", "1") or (v is None and t.get("junction") in ("roundabout", "circular")))


def number(v) -> float:
    import intersections as ix
    x = ix.parse_num(v)
    return float("nan") if x is None else float(x)


def join_junctions(n_nodes: int, legs: np.ndarray, segs) -> np.ndarray:
    """Union 3+ leg nodes linked by a street piece up to JOIN_FT long. segs: (a, b, feet)."""
    up = list(range(n_nodes))

    def find(i):
        while up[i] != i:
            up[i] = up[up[i]]
            i = up[i]
        return i
    for a, b, ft in segs:
        if ft <= JOIN_FT and legs[a] >= 3 and legs[b] >= 3:
            up[find(a)] = find(b)
    root, ids = {}, np.full(n_nodes, -1)
    for i in range(n_nodes):
        if legs[i] >= 3:
            ids[i] = root.setdefault(find(i), len(root))
    return ids


def build(osm: dict, hpms: list | None) -> Graph:
    import intersections as ix
    nodes, ways, rels = {}, [], []
    for e in osm["elements"]:
        if e["type"] == "node":
            nodes[e["id"]] = e
        elif e["type"] == "way":
            t = e["tags"]
            if t.get("access") in ("private", "no") or t.get("area") == "yes":
                continue
            cls = t["highway"].replace("_link", "")
            # mapped sidewalks and crossings repeat the street next to them: walking uses the street line instead
            if cls in WALK_ONLY and (t.get("footway") in ("sidewalk", "crossing", "traffic_island", "access_aisle") or t.get("foot") == "no"):
                continue
            ways.append((e, cls))
        else:
            rels.append(e)
    use = Counter()
    for w, _ in ways:
        for k, n in enumerate(w["nodes"]):
            use[n] += 2 if k in (0, len(w["nodes"]) - 1) else 1
    tr = Transformer.from_crs(4326, 2229, always_xy=True)
    ids = list({n for w, _ in ways for n in w["nodes"]})
    X, Y = tr.transform([nodes[i]["lon"] for i in ids], [nodes[i]["lat"] for i in ids])
    ft = dict(zip(ids, zip(X, Y)))

    index: dict[int, int] = {}
    rows, geom, way_segs, ends, signals, stops = [], [], defaultdict(list), defaultdict(list), [], []
    for i in ids:
        hw = nodes[i].get("tags", {}).get("highway")
        (signals if hw == "traffic_signals" else stops if hw == "stop" else []).append(ft[i])
    for w, cls in ways:
        t, run = w["tags"], [w["nodes"][0]]
        one = oneway_of(t) if cls in STREETS else 0
        for n in w["nodes"][1:]:
            run.append(n)
            if use[n] < 2 and n != w["nodes"][-1]:
                continue
            line = [ft[k] for k in run]
            if one == -1:
                line, run = line[::-1], run[::-1]
            L = sum(math.dist(p, q) for p, q in zip(line, line[1:]))
            if L > 0:
                a, b = (index.setdefault(k, len(index)) for k in (run[0], run[-1]))
                s = len(rows)
                rows.append(dict(a=a, b=b, cls=cls, name=ix.normalize_name(t["name"]) if t.get("name") else "", label=t.get("name", ""),
                                 ft=L, oneway=bool(one), mph=ix.parse_num(t.get("maxspeed"), speed=True), lanes=number(t.get("lanes")),
                                 link=t["highway"].endswith("_link"), drive=cls in STREETS, walk=cls != "trunk" and t.get("foot") != "no"))
                geom.append(line)
                way_segs[w["id"]].append(s)
                ends[s] = (run[0], run[-1])
                ends["@", run[0]].append(s)
                ends["@", run[-1]].append(s)
            run = [n]
    seg = pd.DataFrame(rows)
    seg["mph"] = pd.to_numeric(seg["mph"]).fillna(seg["cls"].map(MPH)).fillna(15.0)
    osm_ids = np.array(list(index))
    xy = np.array([ft[i] for i in osm_ids])
    lonlat = np.array([(nodes[i]["lon"], nodes[i]["lat"]) for i in osm_ids])

    street = seg[seg["drive"]]
    legs = np.zeros(len(index), int)
    np.add.at(legs, street["a"].to_numpy(), 1)
    np.add.at(legs, street["b"].to_numpy(), 1)
    node_j = join_junctions(len(index), legs, zip(street["a"], street["b"], street["ft"]))
    seg["ja"], seg["jb"] = node_j[seg["a"]], node_j[seg["b"]]
    seg["inside"] = (seg["ja"] >= 0) & (seg["ja"] == seg["jb"])

    banned = {(a, index[n], b) for r in rels for a, n, b in restriction_pairs(r, way_segs, ends)}
    add_volumes(seg, geom, hpms or [])
    g = Graph(xy, lonlat, osm_ids, seg, geom, node_j, pd.DataFrame(), banned)
    g.junc = junctions(g, signals, stops)
    return g


def add_volumes(seg: pd.DataFrame, geom: list, hpms: list, reach: float = 70.0) -> None:
    """Vehicles a day in the direction(s) each segment carries. Nearest HPMS section that runs the same way."""
    vol = np.full(len(seg), np.nan)
    if hpms:
        tr = Transformer.from_crs(4326, 2229, always_xy=True)
        lines, info = [], []
        for h in hpms:
            if h["aadt"] in HPMS_DEFAULTS:
                continue
            for p in h["paths"]:
                x, y = tr.transform([q[0] for q in p], [q[1] for q in p])
                L = LineString(list(zip(x, y))) if len(p) > 1 else None
                if L is not None and L.length > 0:
                    lines.append(L), info.append((h["aadt"], h["facility_type"]))
        tree = STRtree(lines)
        for i, (c, cls, one) in enumerate(zip(geom, seg["cls"], seg["oneway"])):
            if cls not in STREETS[:6] or seg.at[i, "link"]:
                continue
            L = LineString(c)
            m = L.interpolate(.5, normalized=True)
            best = None
            for k in tree.query(m.buffer(reach)):
                d = lines[k].distance(m)
                if d > (reach if cls not in ("residential", "unclassified") else 25):
                    continue
                at = lines[k].project(m)
                p, q = lines[k].interpolate(max(0, at - 30)), lines[k].interpolate(min(lines[k].length, at + 30))
                s, e = L.interpolate(max(0, L.length / 2 - 30)), L.interpolate(min(L.length, L.length / 2 + 30))
                off = abs(turn_angle(heading((s.x, s.y), (e.x, e.y)), heading((p.x, p.y), (q.x, q.y))))
                if min(off, 180 - off) <= 25 and (best is None or d < best[0]):
                    best = (d, k)
            if best:
                v, kind = info[best[1]]
                vol[i] = v / 2 if one and kind == 2 else v      # half of a divided road carries half the traffic
    seg["vol_src"] = np.where(np.isnan(vol), "typical", "counted")
    # typical = the area's own median for that kind of street where there are enough counted pieces
    typical = dict(TYPICAL_VOL)
    both = pd.Series(vol) * np.where(seg["oneway"], 2, 1)
    for k in ("primary", "secondary", "tertiary"):
        m = (seg["cls"] == k) & both.notna()
        if m.sum() >= 50:
            typical[k] = float(both[m].median())
    est = seg["cls"].map(typical).fillna(0) * np.where(seg["oneway"], .5, 1.0) * np.where(seg["link"], .3, 1.0)
    seg["vol_typ"] = est
    seg["vol"] = np.where(np.isnan(vol), est, vol)
    seg.attrs["typical"] = typical


def junctions(g: Graph, signals: list, stops: list) -> pd.DataFrame:
    """One row per junction. vol = vehicles entering a day = half of what all its legs carry (each leg is in + out)."""
    n = int(g.node_j.max()) + 1
    s = g.seg[g.seg["drive"] & ~g.seg["inside"]]
    rank = {c: len(STREETS) - i for i, c in enumerate(STREETS)}
    legs = pd.concat([pd.DataFrame(dict(j=s[k], vol=s["vol"], typ=s["vol_typ"], cls=s["cls"], name=s["name"], lanes=s["lanes"], one=s["oneway"], src=s["vol_src"]))
                      for k in ("ja", "jb")])
    legs = legs[legs["j"] >= 0]
    legs["rank"] = legs["cls"].map(rank)
    q = legs.groupby("j")
    out = pd.DataFrame(index=range(n))
    pts = pd.DataFrame(dict(j=g.node_j, x=g.xy[:, 0], y=g.xy[:, 1]))
    out[["x", "y"]] = pts[pts["j"] >= 0].groupby("j")[["x", "y"]].mean()
    out["vol"], out["vol_typ"] = q["vol"].sum() / 2, q["typ"].sum() / 2
    out["rank"] = q["rank"].max()
    named = legs.groupby(["j", "name"])["vol"].sum() / 2
    top = named.groupby("j").max()
    out["vol_minor"] = (out["vol"] - top).clip(lower=0)
    out["counted"] = q["src"].agg(lambda v: (v == "counted").any())
    out["legs"] = (q.size() - q["one"].sum() / 2).round()        # two halves of a divided road are one leg
    out["lanes"] = q["lanes"].max()
    out["names"] = q["name"].agg(lambda v: sorted({x for x in v if x}))
    from scipy.spatial import cKDTree
    P = out[["x", "y"]].to_numpy()
    for k, pt, r in (("signal", signals, 120), ("stop", stops, 80)):
        out[k] = cKDTree(np.array(pt)).query(P)[0] <= r if len(pt) else False
    out["vol"] = out["vol"].fillna(TYPICAL_VOL["residential"])
    out["vol_typ"] = out["vol_typ"].fillna(TYPICAL_VOL["residential"])
    out = out.fillna(dict(vol_minor=0, rank=2, legs=3))
    return out


def drive_seconds(g: Graph, arcs: pd.DataFrame, t: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """(seconds per arc incl. the junction it enters, extra seconds per turn). Usual speeds and delays, no live traffic."""
    s = g.seg.loc[arcs["seg"]]
    sec = s["ft"].to_numpy() / (s["mph"].to_numpy() * SPEED_FACTOR * 5280 / 3600)
    e = arcs["enter"].to_numpy()
    sig, stop = g.junc["signal"].to_numpy(), g.junc["stop"].to_numpy()
    small = s["cls"].isin(["residential", "unclassified", "living_street"]).to_numpy()
    wait = np.where(e < 0, 0, np.where(sig[e], SIGNAL_S, np.where(stop[e] & small, STOP_S, 0)))
    extra = np.select([t["kind"] == 1, t["kind"] == 2], [RIGHT_S, LEFT_S], 0.0)
    return sec + wait, extra


def main() -> None:
    import sys
    sys.path[:0] = [str(ROOT / "src")]
    g = build(json.loads((CACHE / "osm.json").read_bytes()), json.loads((CACHE / "hpms.json").read_text(encoding="utf-8")))
    a = g.arcs()
    t = turns(g, a)
    with open(CACHE / "graph.pkl", "wb") as f:
        pickle.dump(dict(g=g, arcs=a, turns=t), f)
    d = g.seg[g.seg["drive"]]
    print(len(g.xy), "nodes", len(g.seg), "segments", len(d), "drivable", len(a), "arcs", len(t), "turns", len(g.banned), "banned moves", len(g.junc), "junctions")
    print("counted share of miles by class:\n", d.assign(c=d["vol_src"] == "counted").groupby("cls").apply(lambda x: pd.Series(dict(miles=x.ft.sum() / 5280, counted=x.ft[x.c].sum() / x.ft.sum(), med=(x.vol*np.where(x.oneway,2,1)).median()))).round(2))
    print("typical", g.seg.attrs["typical"])
    print(g.junc.describe().round(1).to_string())


if __name__ == "__main__":
    import safer_route_graph              # so the saved graph says safer_route_graph.Graph, not __main__.Graph
    safer_route_graph.main()
