#!/usr/bin/env python3
"""Download GeoEuskadi economic-activity area polygons around GTFS stops."""

from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import rasterio.warp

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STOPS = ROOT / "data/raw/gtfs/irunbus/stops.txt"
DEFAULT_OUTPUT = ROOT / "data/raw/activity/irun_workplaces.geojson"
SERVICE = "https://www.geo.euskadi.eus/geoeuskadi/rest/services/DGSGIS/WFS_DGSGIS/MapServer/10/query"


def get_bbox(stops_path: Path, padding_m: float):
    import csv
    with stops_path.open(encoding="utf-8-sig", newline="") as f:
        stops = list(csv.DictReader(f))
    if not stops:
        raise SystemExit(f"No stops found in {stops_path}")
    xs, ys = rasterio.warp.transform(
        "EPSG:4326", "EPSG:25830",
        [float(row["stop_lon"]) for row in stops],
        [float(row["stop_lat"]) for row in stops],
    )
    return (min(xs) - padding_m, min(ys) - padding_m,
            max(xs) + padding_m, max(ys) + padding_m)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stops", type=Path, default=DEFAULT_STOPS, help="GTFS stops.txt")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT, help="output GeoJSON file")
    parser.add_argument("--padding-m", type=float, default=2500,
                        help="expand the stop bounding box by this many metres (default: 2500)")
    parser.add_argument("--timeout", type=int, default=120, help="service timeout in seconds")
    args = parser.parse_args()
    if args.padding_m < 0 or args.timeout <= 0:
        parser.error("--padding-m must be non-negative and --timeout must be positive")

    xmin, ymin, xmax, ymax = get_bbox(args.stops, args.padding_m)
    params = {
        "where": "1=1",
        "geometry": f"{xmin},{ymin},{xmax},{ymax}",
        "geometryType": "esriGeometryEnvelope",
        "inSR": "25830",
        "outSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "GAE_CODAE,GAE_DS_E,GAE_DS_C,SHAPE.AREA",
        "returnGeometry": "true",
        "orderByFields": "OBJECTID",
        "resultRecordCount": "1000",
        "f": "geojson",
    }
    url = SERVICE + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "tndp-tools/0.1 (research synthetic demand inputs)"})
    print(f"Querying GeoEuskadi economic activities in EPSG:25830 bbox {xmin:.0f},{ymin:.0f},{xmax:.0f},{ymax:.0f}")
    try:
        with urllib.request.urlopen(request, timeout=args.timeout) as response:
            data = json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SystemExit(f"GeoEuskadi query failed: {exc}") from exc
    if "error" in data:
        raise SystemExit(f"GeoEuskadi query failed: {data['error']}")

    features = []
    for feature in data.get("features", []):
        props = feature.get("properties") or {}
        props.update({"category": "work", "weight": 1.0,
                      "source": "GeoEuskadi economic activity"})
        feature["properties"] = props
        features.append(feature)
    result = {"type": "FeatureCollection", "name": "geoeuskadi_economic_activity",
              "crs": {"type": "name", "properties": {"name": "EPSG:4326"}},
              "features": features}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"Saved {len(features)} economic-activity area polygons to {args.out} (area proxies, not job counts)")


if __name__ == "__main__":
    main()
