#!/usr/bin/env python3
"""Build a route-independent stop-to-stop road travel-time matrix for Irun.

Uses GTFS stops as candidate points and an OpenStreetMap road graph. It does
not use GTFS routes, shapes, trips, or stop times to determine paths or costs.
Only the Python standard library is required.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import heapq
import math
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STOPS = ROOT / "data/raw/gtfs/irunbus/stops.txt"
DEFAULT_OSM = ROOT / "data/raw/osm/irun_bbox.osm.gz"
DEFAULT_OUT = ROOT / "data/processed/irun"
EXCLUDED_HIGHWAYS = {
    "bridleway", "bus_guideway", "construction", "cycleway", "elevator",
    "bus_stop", "footway", "motorway", "motorway_link", "path", "pedestrian",
    "platform", "proposed", "raceway", "steps", "track",
}
BUS_CRUISE_KMH = {
    "living_street": 8, "service": 15, "residential": 20,
    "unclassified": 20, "tertiary": 25, "tertiary_link": 22,
    "secondary": 30, "secondary_link": 27, "primary": 35,
    "primary_link": 30, "trunk": 50, "trunk_link": 40,
}


def haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    q = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6371008.8 * math.asin(math.sqrt(q))


def read_stops(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["stop_lat"] = float(row["stop_lat"])
        row["stop_lon"] = float(row["stop_lon"])
    return rows


def parse_osm(path: Path):
    nodes: dict[str, tuple[float, float]] = {}
    ways: dict[str, tuple[list[str], dict[str, str]]] = {}
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as f:
        for _, elem in ET.iterparse(f, events=("end",)):
            if elem.tag == "node":
                nodes[elem.attrib["id"]] = (float(elem.attrib["lat"]), float(elem.attrib["lon"]))
                elem.clear()
            elif elem.tag == "way":
                refs = [n.attrib["ref"] for n in elem.findall("nd")]
                tags = {t.attrib["k"]: t.attrib["v"] for t in elem.findall("tag")}
                ways[elem.attrib["id"]] = (refs, tags)
                elem.clear()
    return nodes, ways


def parse_speed(tags: dict[str, str]) -> float:
    highway = tags["highway"]
    raw = tags.get("maxspeed", "")
    if raw:
        # Handle ordinary numeric OSM values (including mph); symbolic values
        # such as ES:urban fall back to the road-class assumption below.
        token = raw.split(";", 1)[0].strip().lower()
        digits = "".join(c for c in token if c.isdigit() or c == ".")
        try:
            speed = float(digits)
            if "mph" in token:
                speed *= 1.609344
            if speed > 0:
                return min(speed, float(BUS_CRUISE_KMH.get(highway, 20)))
        except ValueError:
            pass
    return float(BUS_CRUISE_KMH.get(highway, 20))


def allowed_way(tags: dict[str, str]) -> bool:
    highway = tags.get("highway", "")
    if not highway or highway in EXCLUDED_HIGHWAYS:
        return False
    if tags.get("bus") == "no" or tags.get("access") == "no":
        return False
    if tags.get("access") == "private" and tags.get("bus") not in {"yes", "designated"}:
        return False
    if tags.get("motor_vehicle") == "no" and tags.get("bus") not in {"yes", "designated"}:
        return False
    return True


def local_xy(point: tuple[float, float], lat0: float) -> tuple[float, float]:
    lat, lon = point
    scale = math.pi / 180 * 6371008.8
    return lon * scale * math.cos(math.radians(lat0)), lat * scale


def closest_segment(stop, edges, node_coords, lat0):
    p = local_xy((stop["stop_lat"], stop["stop_lon"]), lat0)
    best = None
    for u, v, _, speed, forward, backward in edges:
        a = local_xy(node_coords[u], lat0)
        b = local_xy(node_coords[v], lat0)
        dx, dy = b[0] - a[0], b[1] - a[1]
        denom = dx * dx + dy * dy
        if denom == 0:
            continue
        t = min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / denom))
        qx, qy = a[0] + t * dx, a[1] + t * dy
        snap = math.hypot(p[0] - qx, p[1] - qy)
        if best is None or snap < best[0]:
            best = (snap, u, v, t, speed, forward, backward)
    return best


def dijkstra(graph, source):
    times = {source: 0.0}
    distances = {source: 0.0}
    heap = [(0.0, source)]
    while heap:
        t, u = heapq.heappop(heap)
        if t != times.get(u):
            continue
        for v, edge_time, edge_distance in graph.get(u, ()):
            candidate = t + edge_time
            if candidate < times.get(v, math.inf):
                times[v] = candidate
                distances[v] = distances[u] + edge_distance
                heapq.heappush(heap, (candidate, v))
    return times, distances


def write_matrix(path: Path, stops, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        ids = [s["stop_id"] for s in stops]
        w.writerow(["stop_id", *ids])
        for i, stop in enumerate(stops):
            w.writerow([stop["stop_id"], *[
                "" if rows[i][j] is None else f"{rows[i][j]:.3f}" for j in range(len(stops))
            ]])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stops", type=Path, default=DEFAULT_STOPS,
                    help="GTFS stops.txt (defaults to the local Irun feed)")
    ap.add_argument("--osm", type=Path, default=DEFAULT_OSM,
                    help="OSM XML extract, plain or .gz (defaults to the local Irun extract)")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    stops = read_stops(args.stops)
    raw_nodes, ways = parse_osm(args.osm)
    # Keep only nodes referenced by roads eligible for bus travel.
    used = set()
    usable_ways = []
    for way_id, (refs, tags) in ways.items():
        if allowed_way(tags):
            refs = [r for r in refs if r in raw_nodes]
            if len(refs) >= 2:
                usable_ways.append((way_id, refs, tags))
                used.update(refs)
    coords = {n: raw_nodes[n] for n in used}

    # Base directed graph segments. OSM oneway and roundabouts are respected.
    base_edges = []
    for _, refs, tags in usable_ways:
        speed = parse_speed(tags)
        oneway = tags.get("oneway", "")
        if not oneway and tags.get("junction") == "roundabout":
            oneway = "yes"
        if oneway in {"-1", "reverse"}:
            forward, backward = False, True
        elif oneway in {"yes", "1", "true"}:
            forward, backward = True, False
        else:
            forward, backward = True, True
        for u, v in zip(refs, refs[1:]):
            length = haversine_m(coords[u], coords[v])
            if length > 0:
                base_edges.append((u, v, length, speed, forward, backward))
    if not base_edges:
        raise SystemExit("No eligible OSM road segments found in extract")

    # Snap each stop to its nearest eligible road segment, then split the
    # segment at the stop. This avoids snapping stops to distant intersections.
    lat0 = sum(s["stop_lat"] for s in stops) / len(stops)
    by_segment = defaultdict(list)
    snap_rows = []
    for stop in stops:
        match = closest_segment(stop, base_edges, coords, lat0)
        if match is None:
            raise SystemExit(f"Could not snap stop {stop['stop_id']} to road network")
        snap, u, v, t, speed, forward, backward = match
        key = (u, v, speed, forward, backward)
        sid = "stop:" + str(stop["stop_id"])
        by_segment[key].append((t, sid))
        snap_rows.append((stop, sid, snap))

    graph = defaultdict(list)
    segment_lookup = defaultdict(list)
    for u, v, length, speed, forward, backward in base_edges:
        segment_lookup[(u, v, speed, forward, backward)].append(length)
    for key, lengths in segment_lookup.items():
        u, v, speed, forward, backward = key
        # Normally one OSM segment maps to one key. If parallel duplicate
        # geometry shares it, preserve each copy without collapsing topology.
        for length in lengths:
            sequence = [(0.0, u)] + sorted(by_segment.get(key, [])) + [(1.0, v)]
            compact = []
            for item in sequence:
                if compact and abs(item[0] - compact[-1][0]) < 1e-9 and item[1] == compact[-1][1]:
                    continue
                compact.append(item)
            for (ta, a), (tb, b) in zip(compact, compact[1:]):
                segment_length = max(0.0, (tb - ta) * length)
                seconds = segment_length / (speed * 1000 / 3600)
                if forward:
                    graph[a].append((b, seconds, segment_length))
                if backward:
                    graph[b].append((a, seconds, segment_length))

    times_matrix, distance_matrix = [], []
    for stop in stops:
        source = "stop:" + str(stop["stop_id"])
        times, distances = dijkstra(graph, source)
        times_matrix.append([times.get("stop:" + str(dst["stop_id"])) for dst in stops])
        distance_matrix.append([distances.get("stop:" + str(dst["stop_id"])) for dst in stops])

    time_path = args.out_dir / "road_time_matrix_minutes.csv"
    distance_path = args.out_dir / "road_distance_on_fastest_time_path_m.csv"
    write_matrix(time_path, stops, times_matrix)
    write_matrix(distance_path, stops, distance_matrix)
    with (args.out_dir / "stop_road_snaps.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["stop_id", "stop_name", "latitude", "longitude", "snapped_distance_m"])
        for stop, _, snap in snap_rows:
            w.writerow([stop["stop_id"], stop["stop_name"], stop["stop_lat"], stop["stop_lon"], f"{snap:.2f}"])

    # Convert seconds to minutes for the time output.
    with time_path.open(encoding="utf-8", newline="") as f:
        data = list(csv.reader(f))
    for row in data[1:]:
        for j in range(1, len(row)):
            if row[j]:
                row[j] = f"{float(row[j]) / 60:.3f}"
    with time_path.open("w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(data)

    unreachable = sum(v is None for row in times_matrix for v in row)
    max_snap = max(snap for _, _, snap in snap_rows)
    print(f"stops={len(stops)} road_segments={len(base_edges)}")
    print(f"unreachable_pairs={unreachable} max_stop_snap_m={max_snap:.1f}")
    print(f"wrote matrices and snap report to {args.out_dir}")


if __name__ == "__main__":
    main()
