"""Routing on arcs: cost = time + lambda * risk (or a baseline's penalty), the detour cap, and the choice under the cap."""
from __future__ import annotations

import numpy as np
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

CAP_SHARE, CAP_S = 0.20, 240.0           # at most 20% AND at most 4 minutes longer than the fastest


def allowed(seconds: np.ndarray, fastest: np.ndarray, share: float = CAP_SHARE, cap: float = CAP_S) -> np.ndarray:
    return seconds <= fastest + np.minimum(share * fastest, cap) + 1e-6


def total_cost(seconds, risk, lam: float):
    """lam = extra seconds worth spending to avoid 1 expected crash per million trips."""
    return np.asarray(seconds, float) + lam * np.asarray(risk, float)


class Router:
    """arcs: n rows with u, v. turns: i -> j moves. Sources are virtual rows added after the arcs."""

    def __init__(self, u: np.ndarray, v: np.ndarray, turn_i: np.ndarray, turn_j: np.ndarray, keep: np.ndarray | None = None):
        self.n = len(u)
        keep = np.ones(self.n, bool) if keep is None else keep
        ok = keep[turn_i] & keep[turn_j]
        self.ti, self.tj, self.pick = turn_i[ok], turn_j[ok], np.flatnonzero(ok)
        self.keep = keep
        self.into, self.out = {}, {}
        for a in np.flatnonzero(keep):
            self.out.setdefault(int(u[a]), []).append(a)
            self.into.setdefault(int(v[a]), []).append(a)

    def routes(self, arc_cost: np.ndarray, turn_cost: np.ndarray, origins: np.ndarray, dests: np.ndarray, known: list | None = None, chunk: int = 60) -> list:
        """Best path (list of arcs) per trip, None if there is none. `known`: any valid path per trip, used only to stop early."""
        src, row = np.unique(origins, return_inverse=True)
        si = np.concatenate([np.full(len(self.out.get(int(o), [])), self.n + k) for k, o in enumerate(src)]) if len(src) else np.array([], int)
        sj = np.concatenate([np.array(self.out.get(int(o), []), int) for o in src]) if len(src) else np.array([], int)
        w = np.concatenate([arc_cost[self.tj] + turn_cost[self.pick], arc_cost[sj]]) + 1e-9
        N = self.n + len(src)
        M = csr_matrix((w, (np.concatenate([self.ti, si]).astype(int), np.concatenate([self.tj, sj]).astype(int))), shape=(N, N))
        lim = np.full(len(src), np.inf)
        if known is not None:
            tk = {(int(i), int(j)): k for i, j, k in zip(self.ti, self.tj, self.pick)} if not hasattr(self, "_tk") else self._tk
            self._tk = tk
            c = np.array([path_cost(p, arc_cost, turn_cost, tk) if p else 0 for p in known])
            lim = np.zeros(len(src))
            np.maximum.at(lim, row, c)
        order = np.argsort(lim)
        out: list = [None] * len(origins)
        trips = [[] for _ in src]
        for t, r in enumerate(row):
            trips[r].append(t)
        for s in range(0, len(order), chunk):
            rows = order[s:s + chunk]
            top = lim[rows].max()
            dist, pred = dijkstra(M, indices=self.n + rows, return_predecessors=True, limit=top * (1 + 1e-6) + 1e-3)
            for d, p, r in zip(dist, pred, rows):
                for t in trips[r]:
                    ends = self.into.get(int(dests[t]), [])
                    if not ends:
                        continue
                    e = ends[int(np.argmin(d[ends]))]
                    if not np.isfinite(d[e]):
                        continue
                    path = []
                    while e < self.n:
                        path.append(int(e))
                        e = p[e]
                    out[t] = path[::-1]
        return out


def path_cost(path, arc_cost, turn_cost, turn_of) -> float:
    return float(arc_cost[path].sum() + sum(turn_cost[turn_of[a, b]] for a, b in zip(path, path[1:])))


def choose(seconds: np.ndarray, value: np.ndarray, fastest: np.ndarray) -> np.ndarray:
    """seconds, value: trips x candidates (candidate 0 = the fastest route). Lowest value among those inside the cap."""
    ok = allowed(seconds, fastest[:, None])
    ok[:, 0] = True
    return np.argmin(np.where(ok, value, np.inf), axis=1)
