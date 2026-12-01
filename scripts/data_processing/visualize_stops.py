#!/usr/bin/env python3
"""Render an offline HTML map of GTFS stops over roads from an OSM extract."""

from __future__ import annotations

import argparse
import csv
import gzip
import html
import math
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STOPS = ROOT / "data/raw/gtfs/irunbus/stops.txt"
DEFAULT_OSM = ROOT / "data/raw/osm/irun_bbox.osm.gz"
DEFAULT_OUT = ROOT / "data/processed/irun/stops_map.html"
DEFAULT_CLUSTERS = ROOT / "data/processed/irun/collapsed_stops.csv"
WIDTH, HEIGHT, MARGIN = 1200, 850, 35


def read_stops(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"No stops found in {path}")
    return [(row["stop_id"], row.get("stop_name", ""), float(row["stop_lat"]),
             float(row["stop_lon"])) for row in rows]


def read_roads(path: Path):
    nodes = {}
    ways = []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as f:
        for _, elem in ET.iterparse(f, events=("end",)):
            if elem.tag == "node":
                nodes[elem.attrib["id"]] = (float(elem.attrib["lat"]), float(elem.attrib["lon"]))
                elem.clear()
            elif elem.tag == "way":
                highway = next((tag.attrib["v"] for tag in elem.findall("tag")
                                if tag.attrib.get("k") == "highway"), None)
                if highway:
                    refs = [nd.attrib["ref"] for nd in elem.findall("nd")]
                    ways.append((highway, refs))
                elem.clear()
    paths = [(highway, [nodes[ref] for ref in refs if ref in nodes])
             for highway, refs in ways]
    return [(highway, points) for highway, points in paths if len(points) >= 2]


def read_clusters(path: Path):
    if path is None or not path.exists():
        return []
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stops", type=Path, default=DEFAULT_STOPS, help="GTFS stops.txt")
    parser.add_argument("--osm", type=Path, default=DEFAULT_OSM, help="OSM XML extract, plain or .gz")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output standalone HTML map")
    parser.add_argument("--clusters", type=Path, default=DEFAULT_CLUSTERS,
                        help="collapsed_stops.csv (omit to show only original stops)")
    args = parser.parse_args()

    stops = read_stops(args.stops)
    roads = read_roads(args.osm)
    clusters = read_clusters(args.clusters)
    if not roads:
        raise SystemExit(f"No OSM highway geometry found in {args.osm}")

    lat0 = sum(stop[2] for stop in stops) / len(stops)
    scale_x = 111_320 * math.cos(math.radians(lat0))
    scale_y = 111_320

    def project(lat, lon):
        return lon * scale_x, lat * scale_y

    all_xy = [project(lat, lon) for _, points in roads for lat, lon in points]
    all_xy.extend(project(lat, lon) for _, _, lat, lon in stops)
    all_xy.extend(project(float(row["latitude"]), float(row["longitude"])) for row in clusters)
    xmin, xmax = min(p[0] for p in all_xy), max(p[0] for p in all_xy)
    ymin, ymax = min(p[1] for p in all_xy), max(p[1] for p in all_xy)
    span_x, span_y = max(xmax - xmin, 1), max(ymax - ymin, 1)
    factor = min((WIDTH - 2 * MARGIN) / span_x, (HEIGHT - 2 * MARGIN) / span_y)

    def svg_point(lat, lon):
        x, y = project(lat, lon)
        return ((x - xmin) * factor + (WIDTH - span_x * factor) / 2,
                HEIGHT - ((y - ymin) * factor + (HEIGHT - span_y * factor) / 2))

    major = {"motorway", "trunk", "primary", "secondary", "tertiary"}
    svg = [f'<svg viewBox="0 0 {WIDTH} {HEIGHT}" role="img" aria-label="OSM roads and GTFS stops">']
    for highway, points in roads:
        coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in
                           (svg_point(lat, lon) for lat, lon in points))
        cls = "major" if highway in major else "minor"
        svg.append(f'<polyline class="{cls}" points="{coords}"/>')
    svg.append('<g id="stops-layer">')
    for stop_id, name, lat, lon in stops:
        x, y = svg_point(lat, lon)
        label = html.escape(f"{stop_id}: {name}", quote=True)
        svg.append(f'<g class="stop"><title>{label}</title><circle cx="{x:.1f}" cy="{y:.1f}" r="5"/><text x="{x + 7:.1f}" y="{y - 6:.1f}">{html.escape(stop_id)}</text></g>')
    svg.append("</g>")
    if clusters:
        svg.append('<g id="clusters-layer" style="display:none">')
        for row in clusters:
            lat, lon = float(row["latitude"]), float(row["longitude"])
            x, y = svg_point(lat, lon)
            cluster_id = row["cluster_id"]
            details = html.escape(f"{cluster_id}: {row.get('representative_stop_name', '')}; members: {row.get('member_stop_ids', '')}", quote=True)
            svg.append(f'<g class="cluster"><title>{details}</title><circle cx="{x:.1f}" cy="{y:.1f}" r="7"/><text x="{x + 9:.1f}" y="{y - 7:.1f}">{html.escape(cluster_id)}</text></g>')
        svg.append("</g>")
    svg.append("</svg>")
    if clusters:
        controls = '''<fieldset><legend>Show</legend>
<label><input type="radio" name="layer" value="stops" checked> GTFS stops</label>
<label><input type="radio" name="layer" value="clusters"> Collapsed clusters</label>
 </fieldset>
<script>document.querySelectorAll('input[name="layer"]').forEach(input => input.addEventListener('change', () => {
  const selected = document.querySelector('input[name="layer"]:checked').value;
  document.getElementById('stops-layer').style.display = selected === 'stops' ? '' : 'none';
  document.getElementById('clusters-layer').style.display = selected === 'clusters' ? '' : 'none';
}));</script>'''
        view_count = f"{len(stops)} stops · {len(clusters)} collapsed clusters"
    else:
        controls = ""
        view_count = f"{len(stops)} stops"
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GTFS stops over OpenStreetMap roads</title>
<style>
body{{font:14px system-ui,sans-serif;margin:0;background:#f5f7f8;color:#203040}}
header{{padding:12px 20px;display:flex;align-items:center;gap:24px;flex-wrap:wrap}}h1{{font-size:18px;margin:0 0 4px}}p{{margin:0;color:#52616b}}
fieldset{{border:1px solid #cbd5da;border-radius:6px;padding:4px 10px}}legend{{color:#52616b}}label{{margin-right:12px;white-space:nowrap}}
svg.map{{display:block;width:100vw;height:calc(100vh - 70px);background:#fff}}
polyline{{fill:none;stroke-linecap:round;stroke-linejoin:round}}.minor{{stroke:#d7dee2;stroke-width:1.2}}.major{{stroke:#aebdc5;stroke-width:2.5}}
.stop circle{{fill:#d62828;stroke:#fff;stroke-width:1.5}}.stop text{{font:10px system-ui,sans-serif;fill:#6d1d1d;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}}
.cluster circle{{fill:#1769aa;stroke:#fff;stroke-width:2}}.cluster text{{font:11px system-ui,sans-serif;font-weight:600;fill:#124b78;paint-order:stroke;stroke:#fff;stroke-width:3px;stroke-linejoin:round}}
</style></head><body><header><h1>GTFS stops over OSM roads</h1>
<p>{view_count} · {len(roads)} OSM highway ways. Hover over a marker for details. © OpenStreetMap contributors (ODbL).</p>{controls}</header>
{''.join(svg).replace('<svg ', '<svg class="map" ', 1)}</body></html>"""
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(page, encoding="utf-8")
    print(f"Rendered {len(stops)} stops and {len(clusters)} clusters over {len(roads)} OSM highway ways to {args.out}")


if __name__ == "__main__":
    main()
