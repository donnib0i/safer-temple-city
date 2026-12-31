"""Does the page's route finder (site_src/sgv_route/core.js) give the same answers as the tested Python code?  PC only.

    python -X utf8 src/safer_route_parity.py      # 300 trips through both; prints the largest difference
"""
import json
import subprocess

import numpy as np

import safer_route_audit as A
import safer_route_export as XP
import safer_route_model as M

JS = """const fs=require('fs'),z=require('zlib'),C=require('./site_src/sgv_route/core.js');const b=z.gunzipSync(fs.readFileSync('data/route/graph.bin'));
const g=C.build(C.open(b.buffer.slice(b.byteOffset,b.byteOffset+b.length)));const t=JSON.parse(fs.readFileSync(0));const t0=Date.now();
const o=t.map(([a,b])=>{const r=C.routes(g,a,b);return [r.fast.sec,r.low.sec,r.fast.risk,r.low.risk]});console.log(JSON.stringify({o,ms:(Date.now()-t0)/t.length}))"""


def main() -> None:
    D = M.load()
    V, r = XP.risks(D, XP.ALL_YEARS)
    E = M.elements(D.g)
    T = A.setup(D, E, 300, 7)
    v = A.X.arc_values(D, V, r)
    low = A.lowest(T, v)
    keep = A.X.inside_cities(D, V)
    s = D.g.seg.loc[np.unique(D.arcs["seg"][keep])]
    nodes = np.unique(np.r_[s["a"], s["b"]])
    q = np.c_[np.searchsorted(nodes, T.O), np.searchsorted(nodes, T.T)].tolist()
    out = json.loads(subprocess.run(["node", "-e", JS], input=json.dumps(q), capture_output=True, text=True, cwd=M.ROOT, check=True).stdout)
    js, py = np.array(out["o"]), np.c_[T.seconds(T.fast), T.seconds(low), A.X.value(T.fast, v), A.X.value(low, v)]
    d = np.abs(js - py)
    print("largest difference: fastest s, lower-crash s, risk, risk", d.max(0).round(4), "| trips off by over 1 s:", (d[:, :2] > 1).any(1).sum(), "of", len(d), "|", round(out["ms"]), "ms a trip in node")
    print("lower-crash vs fastest risk: page", round(js[:, 3].sum() / js[:, 2].sum() - 1, 4), "python", round(py[:, 3].sum() / py[:, 2].sum() - 1, 4))


if __name__ == "__main__":
    main()
