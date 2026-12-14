"""Road drive times and route shapes from OpenStreetMap, precomputed by tools/build_roads.py.

roads/table.json  every stop's snapped road position and the drive minutes and road miles between
                  every pair of stops (fastest path, free-flow car speeds from OpenStreetMap)
roads/graph.npz   the road network itself, used only to draw each planned leg along real roads

If the files are missing, available() is False and the planner falls back to straight-line estimates.
Road data (c) OpenStreetMap contributors, ODbL.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIR = HERE / "roads"

_T = {"loaded": False, "table": None, "index": {}, "graph": None}


def key(lat: float, lon: float) -> str:
    """Stops are matched to the table by their coordinates, rounded to about a metre."""
    return f"{lat:.5f},{lon:.5f}"


def _load():
    if _T["loaded"]:
        return
    _T["loaded"] = True
    p = DIR / "table.json"
    if p.exists():
        t = json.loads(p.read_text())
        _T["table"] = t
        _T["index"] = {k: i for i, k in enumerate(t["keys"])}


def available() -> bool:
    _load()
    return _T["table"] is not None


def info() -> dict:
    _load()
    t = _T["table"] or {}
    return {k: t.get(k) for k in ("built", "source", "stops", "graph_nodes", "far_snaps")}


def lookup(a: dict, b: dict):
    """(minutes, miles) by road between two stops, or None if either isn't in the table."""
    _load()
    ix = _T["index"]
    i, j = ix.get(key(a["lat"], a["lon"])), ix.get(key(b["lat"], b["lon"]))
    if i is None or j is None:
        return None
    t = _T["table"]
    return t["minutes"][i][j], t["miles"][i][j]


# ---- route shapes --------------------------------------------------------

def _graph():
    if _T["graph"] is None:
        import numpy as np
        from scipy.sparse import csr_matrix
        g = np.load(DIR / "graph.npz")
        n = len(g["lat"])
        csr = csr_matrix((g["w_time"], g["indices"], g["indptr"]), shape=(n, n))
        _T["graph"] = {"np": np, "csr": csr, **{k: g[k] for k in g.files}}
    return _T["graph"]


@lru_cache(maxsize=256)
def _tree(src: int):
    from scipy.sparse.csgraph import dijkstra
    g = _graph()
    _, pred = dijkstra(g["csr"], indices=src, return_predecessors=True)
    return pred


def path(a: dict, b: dict) -> list | None:
    """The road path from stop a to stop b as [[lat, lon], ...], or None if unavailable."""
    _load()
    ix = _T["index"]
    i, j = ix.get(key(a["lat"], a["lon"])), ix.get(key(b["lat"], b["lon"]))
    if i is None or j is None or not (DIR / "graph.npz").exists():
        return None
    g = _graph()
    np = g["np"]
    s, t = _T["table"]["node"][i], _T["table"]["node"][j]
    pred = _tree(s)
    seq = [t]
    while seq[-1] != s:
        p = pred[seq[-1]]
        if p < 0:
            return None
        seq.append(int(p))
    seq.reverse()
    pts = [[a["lat"], a["lon"]], [round(float(g["lat"][s]), 5), round(float(g["lon"][s]), 5)]]
    for u, v in zip(seq, seq[1:]):
        lo, hi = g["indptr"][u], g["indptr"][u + 1]
        e = lo + int(np.nonzero(g["indices"][lo:hi] == v)[0][0])
        o0, o1 = g["geo_off"][e], g["geo_off"][e + 1]
        pts.extend([[round(float(y), 5), round(float(x), 5)] for y, x in zip(g["geo_lat"][o0:o1], g["geo_lon"][o0:o1])])
    pts.append([b["lat"], b["lon"]])
    return pts
