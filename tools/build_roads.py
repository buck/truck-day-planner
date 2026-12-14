#!/usr/bin/env -S uv run --managed-python --script
# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = ["osmnx>=2,<3", "scipy", "numpy", "ortools>=9.10,<10"]
# ///
"""Download the road network from OpenStreetMap and precompute drive times between every stop.

Run from the project folder whenever the partner or store list changes:

    uv run --managed-python --script tools/build_roads.py

Writes roads/table.json (stop-to-stop minutes and miles) and roads/graph.npz (the road network, for
drawing routes along real roads). The planner needs only numpy and scipy to read them.
Road data (c) OpenStreetMap contributors, ODbL.
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import osmnx as ox
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import dijkstra

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import planner  # noqa: E402
import roads  # noqa: E402

MARGIN_DEG = 0.06   # road network extends this far beyond the outermost stop (about 4 miles)
FAR_SNAP_M = 500    # report stops whose nearest road is farther than this


def stops():
    partners, _, _, stores, _, _ = planner.load_world()
    out = [("WH", planner.WAREHOUSE["lat"], planner.WAREHOUSE["lon"])]
    out += [(p["partner_id"], p["lat"], p["lon"]) for p in partners.values()]
    out += [(s["id"], s["lat"], s["lon"]) for s in stores.values()]
    return out


def main():
    t0 = time.time()
    S = stops()
    lats, lons = [s[1] for s in S], [s[2] for s in S]
    bbox = (min(lons) - MARGIN_DEG, min(lats) - MARGIN_DEG, max(lons) + MARGIN_DEG, max(lats) + MARGIN_DEG)
    print(f"{len(S)} stops; downloading drive network for bbox {tuple(round(x, 3) for x in bbox)} ...")
    G = ox.graph_from_bbox(bbox, network_type="drive")
    G = ox.truncate.largest_component(G, strongly=True)
    G = ox.routing.add_edge_speeds(G)
    G = ox.routing.add_edge_travel_times(G)
    print(f"  {G.number_of_nodes():,} intersections, {G.number_of_edges():,} road segments ({time.time() - t0:.0f} s)")

    nodes = list(G.nodes)
    idx = {n: i for i, n in enumerate(nodes)}
    nlat = np.array([G.nodes[n]["y"] for n in nodes])
    nlon = np.array([G.nodes[n]["x"] for n in nodes])

    # One edge per (u, v): the fastest of any parallel edges, with its shape from u to v.
    best = {}
    for u, v, d in G.edges(data=True):
        k = (idx[u], idx[v])
        if k not in best or d["travel_time"] < best[k][0]:
            geom = list(d["geometry"].coords) if "geometry" in d else [(nlon[k[0]], nlat[k[0]]), (nlon[k[1]], nlat[k[1]])]
            best[k] = (d["travel_time"], d["length"], geom)
    keys = sorted(best)
    n = len(nodes)
    rows = np.array([k[0] for k in keys], dtype=np.int32)
    indices = np.array([k[1] for k in keys], dtype=np.int32)
    indptr = np.searchsorted(rows, np.arange(n + 1)).astype(np.int32)
    w_time = np.array([best[k][0] for k in keys], dtype=np.float32)
    w_len = np.array([best[k][1] for k in keys], dtype=np.float32)
    geo_off, geo_lat, geo_lon = [0], [], []
    for k in keys:
        for x, y in best[k][2][1:]:   # skip the first point: it's the previous edge's last
            geo_lon.append(x)
            geo_lat.append(y)
        geo_off.append(len(geo_lat))

    # Snap each stop to its nearest intersection.
    k_lon = np.cos(np.radians(np.mean(lats)))
    snap, snap_m = [], []
    for _, la, lo in S:
        d2 = ((nlat - la) * 111_000) ** 2 + ((nlon - lo) * 111_000 * k_lon) ** 2
        j = int(np.argmin(d2))
        snap.append(j)
        snap_m.append(round(float(np.sqrt(d2[j]))))

    csr = csr_matrix((w_time, indices, indptr), shape=(n, n))
    print("  shortest paths ...")
    dist, pred = dijkstra(csr, indices=sorted(set(snap)), return_predecessors=True)
    row_of = {s: r for r, s in enumerate(sorted(set(snap)))}
    length = {(int(u), int(v)): float(l) for u, v, l in zip(rows, indices, w_len)}

    m = len(S)
    minutes = [[0.0] * m for _ in range(m)]
    miles = [[0.0] * m for _ in range(m)]
    for i in range(m):
        r = row_of[snap[i]]
        for j in range(m):
            if snap[i] == snap[j]:
                continue
            minutes[i][j] = round(float(dist[r, snap[j]]) / 60, 1)
            metres, v = 0.0, snap[j]
            while v != snap[i]:
                u = int(pred[r, v])
                metres += length[(u, v)]
                v = u
            miles[i][j] = round(metres / 1609.344, 2)

    out = ROOT / "roads"
    out.mkdir(exist_ok=True)
    np.savez_compressed(out / "graph.npz", lat=nlat.astype(np.float32), lon=nlon.astype(np.float32),
                        indptr=indptr, indices=indices, w_time=w_time, w_len=w_len,
                        geo_off=np.array(geo_off, dtype=np.int32),
                        geo_lat=np.array(geo_lat, dtype=np.float32), geo_lon=np.array(geo_lon, dtype=np.float32))
    far = [{"id": s[0], "metres": d} for s, d in zip(S, snap_m) if d > FAR_SNAP_M]
    (out / "table.json").write_text(json.dumps({
        "built": date.today().isoformat(),
        "source": f"OpenStreetMap drive network via OSMnx {ox.__version__}; free-flow car speeds",
        "stops": m, "graph_nodes": n, "bbox": bbox,
        "ids": [s[0] for s in S], "keys": [roads.key(s[1], s[2]) for s in S],
        "node": snap, "snap_m": snap_m, "far_snaps": far,
        "minutes": minutes, "miles": miles,
    }, separators=(",", ":")))
    print(f"wrote roads/ for {m} stops in {time.time() - t0:.0f} s; {len(far)} stops more than {FAR_SNAP_M} m from a road")


if __name__ == "__main__":
    main()
