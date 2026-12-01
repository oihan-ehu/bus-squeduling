#!/usr/bin/env python3
"""Collapse nearby Irun GTFS stops and symmetrize road costs."""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def read_stops(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        stops = list(csv.DictReader(f))
    for stop in stops:
        stop["stop_lat"] = float(stop["stop_lat"])
        stop["stop_lon"] = float(stop["stop_lon"])
    return stops


def haversine(a, b):
    lat1, lon1 = math.radians(a["stop_lat"]), math.radians(a["stop_lon"])
    lat2, lon2 = math.radians(b["stop_lat"]), math.radians(b["stop_lon"])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    q = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(q))


def read_matrix(path):
    with path.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    ids = rows[0][1:]
    return ids, {
        rows[i][0]: {ids[j]: (float(value) if value else None)
                     for j, value in enumerate(rows[i][1:])}
        for i in range(1, len(rows))
    }


def complete_link_clusters(stops, pair_distance, threshold):
    clusters = [{i} for i in range(len(stops))]
    stop_keys = [s["stop_id"] for s in stops]
    while True:
        best = None
        for x in range(len(clusters)):
            for y in range(x + 1, len(clusters)):
                diameter_between = max(pair_distance[i][j] for i in clusters[x] for j in clusters[y])
                if diameter_between > threshold:
                    continue
                left = tuple(sorted(stop_keys[i] for i in clusters[x]))
                right = tuple(sorted(stop_keys[i] for i in clusters[y]))
                key = (diameter_between, min(left, right), max(left, right))
                if best is None or key < best[0]:
                    best = (key, x, y)
        if best is None:
            break
        _, x, y = best
        clusters[x] |= clusters[y]
        clusters.pop(y)
    return clusters


def symmetrize(a, b):
    values = [v for v in (a, b) if v is not None]
    return sum(values) / len(values) if values else None


def write_matrix(path, cluster_ids, values):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["cluster_id", *cluster_ids])
        for cid, row in zip(cluster_ids, values):
            writer.writerow([cid, *["" if v is None else f"{v:.3f}" for v in row]])


def main():
    ap = argparse.ArgumentParser()
    processed = ROOT / "data/processed/irun"
    ap.add_argument("--stops", type=Path, default=ROOT / "data/raw/gtfs/irunbus/stops.txt",
                    help="GTFS stops.txt used to build the input matrices")
    ap.add_argument("--time-matrix", type=Path, default=processed / "road_time_matrix_minutes.csv")
    ap.add_argument("--distance-matrix", type=Path,
                    default=processed / "road_distance_on_fastest_time_path_m.csv")
    ap.add_argument("--threshold-m", type=float, default=250.0)
    ap.add_argument("--out-dir", type=Path, default=processed)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    stops = read_stops(args.stops)
    ids = [s["stop_id"] for s in stops]
    time_ids, times = read_matrix(args.time_matrix)
    distance_ids, distances = read_matrix(args.distance_matrix)
    if set(ids) != set(time_ids) or set(ids) != set(distance_ids):
        raise SystemExit("Stop IDs in GTFS and input matrices do not match")

    geo = [[haversine(a, b) for b in stops] for a in stops]
    groups = complete_link_clusters(stops, geo, args.threshold_m)

    reps = []
    for group in groups:
        # Use a real stop nearest to the group's geographic medoid; this keeps
        # every collapsed node on an existing GTFS stop location.
        rep_i = min(group, key=lambda i: (sum(geo[i][j] for j in group), stops[i]["stop_id"]))
        diameter = max(geo[i][j] for i in group for j in group)
        reps.append((rep_i, group, diameter))
    reps.sort(key=lambda item: stops[item[0]]["stop_id"])
    cluster_ids = [f"IRUN_{i:03d}" for i in range(1, len(reps) + 1)]
    rep_ids = [stops[rep_i]["stop_id"] for rep_i, _, _ in reps]

    with (args.out_dir / "collapsed_stops.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cluster_id", "representative_stop_id", "representative_stop_name",
                    "latitude", "longitude", "member_count", "max_intra_cluster_distance_m",
                    "member_stop_ids", "member_stop_names"])
        for cid, (rep_i, group, diameter) in zip(cluster_ids, reps):
            rep = stops[rep_i]
            members = sorted(group, key=lambda i: stops[i]["stop_id"])
            w.writerow([cid, rep["stop_id"], rep["stop_name"], rep["stop_lat"], rep["stop_lon"],
                        len(group), f"{diameter:.2f}",
                        ";".join(stops[i]["stop_id"] for i in members),
                        ";".join(stops[i]["stop_name"] for i in members)])

    time_rows, distance_rows = [], []
    for origin in rep_ids:
        time_rows.append([0.0 if origin == dest else symmetrize(times[origin][dest], times[dest][origin])
                          for dest in rep_ids])
        distance_rows.append([0.0 if origin == dest else symmetrize(distances[origin][dest], distances[dest][origin])
                              for dest in rep_ids])
    write_matrix(args.out_dir / "expected_time_matrix_minutes.csv", cluster_ids, time_rows)
    write_matrix(args.out_dir / "collapsed_distance_matrix_m.csv", cluster_ids, distance_rows)

    sizes = sorted((len(group) for _, group, _ in reps), reverse=True)
    missing = sum(v is None for row in time_rows for v in row)
    with (args.out_dir / "collapsed_method.md").open("w", encoding="utf-8") as f:
        f.write("# Collapsed stop matrix\n\n")
        f.write(f"Collapsed {len(stops)} stops into {len(reps)} representative stops using a {args.threshold_m:.0f} m complete-link geographic threshold. ")
        f.write("Every pair of source stops inside a cluster is within the threshold; proximity chains cannot expand a cluster beyond it.\n\n")
        f.write("Each collapsed node is represented by the member stop minimizing the sum of geographic distances to the other members (a medoid). Matrix entries use the original road costs between medoids. The expected-time and distance matrices are symmetrized by averaging the two directions when both exist, or using the available direction when only one exists.\n\n")
        f.write(f"Cluster sizes: {', '.join(map(str, sizes))}. The expected-time matrix has {missing} blank cells after symmetrization.\n")

    print(f"stops={len(stops)} collapsed_stops={len(reps)} threshold_m={args.threshold_m:g}")
    print(f"cluster_sizes={sizes} blank_symmetric_pairs={missing}")
    print(f"wrote collapsed stops and matrices to {args.out_dir}")


if __name__ == "__main__":
    main()
