"""The /route/ page's street file: data/route/graph.bin (gzip) + data/route/tested.json. PC only, needs the raw city data.

    python -X utf8 src/safer_route_export.py

Same method that was tested (form locked on 2016-2021), now fitted on every year so the page uses all the records.
Per street and corner it holds totals only: estimated crashes per million trips and how many crashes are on record.
Layout: "SGVR", header length (4 bytes), header JSON (padded to 4 bytes), then the arrays it lists, one after another.
"""
from __future__ import annotations

import gzip
import json
import pickle

import numpy as np
import pandas as pd

import safer_route_graph as G
import safer_route_model as M
import safer_route_paths as R
import safer_route_test as X

OUT = M.ROOT / "data" / "route"
ALL_YEARS = (M.TRAIN[0], M.TEST[1])


def pack(head: dict, arrays: dict[str, np.ndarray]) -> bytes:
    body, at, listed = [], 0, []
    for k, a in arrays.items():
        a = np.ascontiguousarray(a)
        b = a.astype(a.dtype.newbyteorder("<")).tobytes()
        listed.append([k, a.dtype.str[1:], at, len(a)])
        b += b"\0" * (-len(b) % 4)
        body.append(b)
        at += len(b)
    h = json.dumps(dict(head, arrays=listed), ensure_ascii=False, separators=(",", ":")).encode()
    h += b" " * (-len(h) % 4)
    return b"SGVR" + len(h).to_bytes(4, "little") + h + b"".join(body)


def risks(D: M.Data, window: tuple[int, int]) -> tuple[pd.DataFrame, pd.Series]:
    V = M.elements(D.g, trust=X.CHOSEN)
    r = M.fit_rates(V, M.counts(D.C, V, window), M.exposure_years(D.C.attrs["share"], window))
    return V, pd.Series(M.per_trip(r["eb"], V["vol"]), index=V.index)


def arrays(D: M.Data, V: pd.DataFrame, risk: pd.Series) -> tuple[dict, dict]:
    """Only streets inside the 21 cities, the area the test covered. Nodes and streets are renumbered."""
    g, a = D.g, D.arcs
    keep = X.inside_cities(D, V)
    segs = np.unique(a["seg"][keep])
    s = g.seg.loc[segs]
    nodes = np.unique(np.r_[s["a"], s["b"]])
    new = np.full(len(g.xy), -1)
    new[nodes] = np.arange(len(nodes))
    sid = np.full(len(g.seg), -1)
    sid[segs] = np.arange(len(segs))
    js = np.unique(g.node_j[nodes])
    js = js[js >= 0]
    jid = np.full(len(g.junc), -1)
    jid[js] = np.arange(len(js))
    way = np.zeros(len(segs), np.uint8)                       # bit 1: a -> b may be driven, bit 2: b -> a
    np.bitwise_or.at(way, sid[a["seg"][keep]], np.where(a["fwd"][keep], 1, 2).astype(np.uint8))
    count = D.C["el"].value_counts()
    of = lambda x, ids, fill=0: x.reindex(ids).fillna(fill).to_numpy()
    S, J = [f"S{i}" for i in segs], [f"J{i}" for i in js]
    cities = sorted(c for c in V["city"].unique() if c != "outside")
    city = lambda ids: V["city"].reindex(ids).map({c: i for i, c in enumerate(cities)}).fillna(255).to_numpy(np.uint8)
    names = [""] + sorted({x for x in s["label"] if x})
    nid = {x: i for i, x in enumerate(names)}
    # a corner is called after its two busiest streets with different names
    legs = pd.concat([pd.DataFrame(dict(j=g.seg[k], n=g.seg["label"], v=g.seg["vol"])) for k in ("ja", "jb")])
    legs = legs[(legs["j"] >= 0) & (legs["n"] != "")].groupby(["j", "n"])["v"].max().reset_index().sort_values(["j", "v", "n"], ascending=[True, False, True])
    two = legs.groupby("j")["n"].agg(lambda v: list(v)[:2])
    pair = np.array([[nid.get(n, 0) for n in (two.get(j, []) + ["", ""])[:2]] for j in js], np.uint16).reshape(-1, 2)
    hs, he = {}, {}
    fw = a[a["fwd"]].reset_index(drop=True)
    for i, h, e in zip(fw["seg"], *G.arc_headings(g, fw)):
        hs[i], he[i] = h, e
    from pyproj import Transformer
    tr = Transformer.from_crs(2229, 4326, always_xy=True)
    q = lambda v: np.round(np.asarray(v) * 1e5).astype(np.int32)
    jlon, jlat = tr.transform(g.junc["x"].to_numpy()[js], g.junc["y"].to_numpy()[js])
    n_mid, dx, dy = [], [], []                                # bends between the two ends, as steps from the start
    for i, u in zip(segs, s["a"]):
        c = np.array(g.geom[i][1:-1]).reshape(-1, 2)
        n_mid.append(len(c))
        if len(c):
            lon, lat = tr.transform(c[:, 0], c[:, 1])
            dx.append(np.diff(np.r_[q(g.lonlat[u, 0]), q(lon)])), dy.append(np.diff(np.r_[q(g.lonlat[u, 1]), q(lat)]))
    ban = [(sid[i], new[n], sid[o]) for i, n, o in g.banned if sid[i] >= 0 and sid[o] >= 0 and new[n] >= 0]
    ok = X.biggest_component(D, keep)[nodes]
    A = dict(node_lon=q(g.lonlat[nodes, 0]), node_lat=q(g.lonlat[nodes, 1]), node_j=jid[g.node_j[nodes]].astype(np.int32) * (g.node_j[nodes] >= 0) - (g.node_j[nodes] < 0),
             node_ok=ok.astype(np.uint8), node_end=(np.bincount(a["u"], minlength=len(g.xy))[nodes] == 1).astype(np.uint8),      # real dead ends: the only place to turn around
             j_lon=q(jlon), j_lat=q(jlat), j_risk=of(risk, J).astype(np.float32), j_n=of(count, J).astype(np.uint16), j_name=pair.ravel(), j_city=city(J),
             j_signal=g.junc["signal"].to_numpy()[js].astype(np.uint8), j_stop=g.junc["stop"].to_numpy()[js].astype(np.uint8), j_rank=g.junc["rank"].to_numpy()[js].astype(np.uint8),
             s_a=new[s["a"]].astype(np.uint16 if len(nodes) < 65536 else np.uint32), s_b=new[s["b"]].astype(np.uint16 if len(nodes) < 65536 else np.uint32), s_way=way,
             s_sec=(s["ft"] / (s["mph"] * G.SPEED_FACTOR * 5280 / 3600)).to_numpy(np.float32), s_risk=of(risk, S).astype(np.float32), s_n=of(count, S).astype(np.uint16),
             s_city=city(S), s_name=s["label"].map(nid).to_numpy(np.uint16), s_cls=s["cls"].map({c: 7 - i for i, c in enumerate(G.STREETS)}).to_numpy(np.uint8),
             s_hs=np.round([hs[i] * 50 for i in segs]).astype(np.int16), s_he=np.round([he[i] * 50 for i in segs]).astype(np.int16),
             s_mid=np.array(n_mid, np.uint16), mid_x=np.concatenate(dx).astype(np.int16), mid_y=np.concatenate(dy).astype(np.int16), ban=np.array(ban, np.uint32).ravel())
    assert max(map(np.abs, (np.concatenate(dx), np.concatenate(dy))), key=np.max).max() < 32768
    head = dict(names=names, cities=cities, signal=G.SIGNAL_S, stop=G.STOP_S, left=G.LEFT_S, right=G.RIGHT_S, uturn=G.UTURN, lambdas=X.LAMBDAS, cap_share=R.CAP_SHARE, cap_s=R.CAP_S)
    return head, A


def side_streets(D: M.Data) -> dict[str, int]:
    """% of the distance on residential-type streets, from the held-out run's saved routes."""
    with open(M.CACHE / "paths_final.pkl", "rb") as f:
        P = pickle.load(f)["P"]
    s = D.g.seg.loc[D.arcs["seg"]]
    ft = s["ft"].to_numpy()
    small = np.where(s["cls"].isin(["residential", "unclassified", "living_street"]), ft, 0)
    return {k: round(100 * X.value(P[n], small).sum() / X.value(P[n], ft).sum()) for k, n in (("side_fast", "fastest"), ("side_low", "lower-crash route"))}


def tested() -> dict:
    """What the page may say about the test. Read from the held-out run, never typed by hand."""
    o = json.loads((M.ROOT / "outputs" / "safer_route_final.json").read_text(encoding="utf-8"))
    pairs = [o["checks"][k]["pairs"]["lower-crash route vs fastest"] for k in X.VOLUMES]
    c = pairs[0]
    m = o["methods"]["lower-crash route"]
    return dict(trips=o["trips"], fit=o["fit"], check=o["check"], fewer=round(-c["change"] * 100), lo=round(-c["hi"] * 100), hi=round(-c["lo"] * 100),
                least=round(-max(p["change"] for p in pairs) * 100), most=round(-min(p["change"] for p in pairs) * 100),
                seconds=round(m["minutes_added"] * 60), worse=round(o["per_trip"]["worse"] * 100), better=round(o["per_trip"]["better"] * 100), same=round(o["per_trip"]["same"] * 100))


def main() -> None:
    D = M.load()
    V, r = risks(D, ALL_YEARS)
    raw = pack(*arrays(D, V, r))
    t = tested() | side_streets(D)
    OUT.mkdir(parents=True, exist_ok=True)
    z = gzip.compress(raw, 9, mtime=0)
    (OUT / "graph.bin").write_bytes(z)
    (OUT / "tested.json").write_text(json.dumps(t, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"graph.bin {len(z) / 1e6:.2f} MB (open: {len(raw) / 1e6:.2f} MB)", t)


if __name__ == "__main__":
    main()
