"""Follow one road across city lines: which street pieces are the same road, in what order, and which crashes are on it.

Used by local_pages_data.py. No files are read here, so tests/test_corridors.py can check it on made-up streets.

  road_name()   what a police report calls a street, cleaned: '1301 W VALLEY BLVD' -> 'VALLEY BLVD'
  centerline()  street pieces with the road's names -> one line from end to end. Where the road has no street in our
                files (another name, a county area, Temple City) the line is bridged and that stretch is kept as a gap.
  Line          mile <-> point on that line
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import networkx as nx
import numpy as np
from scipy.spatial import cKDTree
from shapely.geometry import LineString, Point
from shapely.ops import substring

MILE = 5280.0
SIDES_FT = 160.0        # the two sides of a divided road are separate lines on the map; closer than this = same road
DIRS = r"(?:N|S|E|W|NORTH|SOUTH|EAST|WEST|NB|SB|EB|WB|N/B|S/B|E/B|W/B|NORTHBOUND|SOUTHBOUND|EASTBOUND|WESTBOUND)"
SUFFIX = {"BOULEVARD": "BLVD", "BL": "BLVD", "AVENUE": "AVE", "AV": "AVE", "ROAD": "RD", "DRIVE": "DR", "STREET": "ST", "HIGHWAY": "HWY"}
KINDS = {"BLVD", "AVE", "RD", "DR", "ST", "HWY", "PL"}


def road_name(raw) -> str:
    """The street in a report's road field, without house numbers, 'block of' or direction words."""
    s = re.sub(r"\s+", " ", str(raw or "").upper().strip())
    if s in ("", "NAN", "NONE"):
        return ""
    s = re.sub(r"^(?:STATE )?(?:ROUTE|RTE|RT|SR|HWY)[- ]?(\d+)\b.*$", r"RT \1", s)       # a numbered highway keeps its number
    if s.startswith("RT "):
        return s
    s = re.sub(r"^\d+ (?:BLOCK OF |BLK OF )?", "", s)
    words = [SUFFIX.get(w, w) for w in s.split()]
    while len(words) > 1 and re.fullmatch(DIRS, words[0]):
        words.pop(0)
    while len(words) > 1 and (re.fullmatch(DIRS, words[-1]) or re.fullmatch(r"\d+", words[-1])):
        words.pop()
    return " ".join(words)


def says(raw, names: set[str]) -> bool:
    """Does this report's road field name the road? 'VALLEY' alone counts too: the caller also checks it's on the line."""
    n = road_name(raw)
    return n in names or (bool(n) and any(a.rsplit(" ", 1)[0] == n and a.rsplit(" ", 1)[-1] in KINDS for a in names))


def has_name(street: str, names: set[str]) -> bool:
    """OpenStreetMap streets can carry two names where they meet: 'LAS TUNAS DR / MAIN ST'."""
    return any(p.strip() in names for p in str(street or "").split("/"))


@dataclass
class Line:
    geom: LineString
    gaps: list[tuple[float, float]] = field(default_factory=list)     # (from, to) in feet along the line

    @property
    def feet(self) -> float:
        return self.geom.length

    def at(self, x: float, y: float) -> tuple[float, float]:
        """(feet from the start, feet away from the line)."""
        p = Point(x, y)
        return self.geom.project(p), self.geom.distance(p)

    def point(self, ft: float) -> Point:
        return self.geom.interpolate(ft)

    def cut(self, a: float, b: float) -> LineString:
        return substring(self.geom, a, b)


def centerline(pieces: list[tuple], axis: str, max_gap_ft: float) -> Line:
    """pieces: (node a, node b, LineString in feet). axis 'we' or 'sn': which end comes first.
    Pieces further than max_gap_ft from the rest are some other road with the same name and are dropped."""
    g = nx.Graph()
    for a, b, ln in pieces:
        old = g.get_edge_data(a, b)
        if a != b and (old is None or ln.length < old["w"]):
            g.add_edge(a, b, w=ln.length, ln=ln, gap=False)
        for n, xy in ((a, ln.coords[0]), (b, ln.coords[-1])):
            g.add_node(n, xy=xy)
    assert g.number_of_edges(), "no street has this road's name"
    ids = list(g)           # let the path step across the median, or it would run up one side and back down the other
    pos = np.array([g.nodes[n]["xy"] for n in ids])
    for i, j in cKDTree(pos).query_pairs(SIDES_FT):
        if not g.has_edge(ids[i], ids[j]):
            d = float(np.hypot(*(pos[i] - pos[j])))
            g.add_edge(ids[i], ids[j], w=2 * d + 30, ln=LineString([pos[i], pos[j]]) if d else None, gap=False)
    comps = [list(c) for c in nx.connected_components(g)]
    xy = {n: np.array([g.nodes[n]["xy"] for n in c]) for c in comps for n in c[:1]}
    length = {c[0]: g.subgraph(c).size("w") for c in comps}
    comps.sort(key=lambda c: -length[c[0]])
    main, rest = [comps[0]], comps[1:]
    while rest:             # nearest leftover piece joins next, across the shortest gap
        best = None
        for c in rest:
            for m in main:
                d = np.hypot(*(xy[c[0]][:, None, :] - xy[m[0]][None, :, :]).transpose(2, 0, 1))
                i, j = np.unravel_index(d.argmin(), d.shape)
                if best is None or d[i, j] < best[0]:
                    best = (float(d[i, j]), c, c[i], m[j])
        dist, c, a, b = best
        if dist > max_gap_ft:
            break
        g.add_edge(a, b, w=2 * dist + .01, ln=LineString([g.nodes[a]["xy"], g.nodes[b]["xy"]]) if dist else None, gap=True)
        main.append(c)
        rest.remove(c)
    k = 0 if axis == "we" else 1
    keep = [n for c in main for n in c]
    g = g.subgraph(keep)
    # the two ends: furthest apart along the road
    start = min(keep, key=lambda n: g.nodes[n]["xy"][k])
    far = nx.single_source_dijkstra_path_length(g, start, weight="w")
    end = max(far, key=far.get)
    back = nx.single_source_dijkstra_path_length(g, end, weight="w")
    start = max(back, key=back.get)
    if g.nodes[start]["xy"][k] > g.nodes[end]["xy"][k]:
        start, end = end, start
    path = nx.dijkstra_path(g, start, end, weight="w")
    pts, gaps, ft = [g.nodes[path[0]]["xy"]], [], 0.0
    for a, b in zip(path, path[1:]):
        e = g[a][b]
        if e["ln"] is None:
            continue
        c = list(e["ln"].coords)
        if np.hypot(c[0][0] - pts[-1][0], c[0][1] - pts[-1][1]) > np.hypot(c[-1][0] - pts[-1][0], c[-1][1] - pts[-1][1]):
            c.reverse()
        if e["gap"] and e["ln"].length > 1:
            gaps.append((ft, ft + e["ln"].length))
        ft += e["ln"].length
        pts += c[1:]
    return Line(LineString(pts), gaps)


def runs(line: Line, area_of, step: float = 100.0, short: float = 700.0) -> list[dict]:
    """The road cut where it crosses a city line: [{area, a, b}] in feet. area_of(x, y) -> a name. Slivers shorter than
    `short` (the line weaving over a border that runs down the middle of the street) join the stretch before them."""
    n = max(2, int(line.feet // step) + 1)
    ft = np.linspace(0, line.feet, n)
    seen = [area_of(*line.point(f).coords[0]) for f in ft]
    out: list[dict] = []
    for f, a in zip(ft, seen):
        if out and out[-1]["area"] == a:
            out[-1]["b"] = f
        else:
            if out:
                out[-1]["b"] = f
            out.append(dict(area=a, a=f, b=f))
    while len(out) > 1:
        i = min(range(len(out)), key=lambda i: out[i]["b"] - out[i]["a"])
        if out[i]["b"] - out[i]["a"] >= short:
            break
        r = out.pop(i)
        if i:
            out[i - 1]["b"] = r["b"]
        else:
            out[0]["a"] = r["a"]
        j = 1
        while j < len(out):
            if out[j]["area"] == out[j - 1]["area"]:
                out[j - 1]["b"] = out.pop(j)["b"]
            else:
                j += 1
    return out
