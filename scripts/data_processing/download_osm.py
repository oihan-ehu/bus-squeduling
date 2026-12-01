#!/usr/bin/env python3
"""Download a road-only OpenStreetMap extract around GTFS stops.

The extract is fetched from the Overpass API and contains highway ways plus
their referenced nodes. It does not use GTFS routes or shapes.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import math
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STOPS = ROOT / "data/raw/gtfs/irunbus/stops.txt"
DEFAULT_OUTPUT = ROOT / "data/raw/osm/irun_bbox.osm.gz"
DEFAULT_ENDPOINT = "https://overpass.private.coffee/api/interpreter"


def read_stop_coordinates(path: Path) -> list[tuple[float, float]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    points = []
    for row in rows:
        try:
            lat, lon = float(row["stop_lat"]), float(row["stop_lon"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SystemExit(f"Invalid stop coordinates in {path}: {row}") from exc
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise SystemExit(f"Coordinates out of range in {path}: {lat}, {lon}")
        points.append((lat, lon))
    if not points:
        raise SystemExit(f"No stops found in {path}")
    return points


def padded_bbox(points: list[tuple[float, float]], padding_m: float):
    south, north = min(p[0] for p in points), max(p[0] for p in points)
    west, east = min(p[1] for p in points), max(p[1] for p in points)
    center_lat = (south + north) / 2
    lat_pad = padding_m / 111_320
    lon_pad = padding_m / (111_320 * max(0.01, math.cos(math.radians(center_lat))))
    return south - lat_pad, west - lon_pad, north + lat_pad, east + lon_pad


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stops", type=Path, default=DEFAULT_STOPS,
                        help="GTFS stops.txt used to define the download area")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUTPUT,
                        help="output OSM XML file (use .gz for gzip compression)")
    parser.add_argument("--padding-m", type=float, default=1500,
                        help="expand the stops' bounding box by this many metres (default: 1500)")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT,
                        help="Overpass API interpreter endpoint")
    parser.add_argument("--timeout", type=int, default=180,
                        help="Overpass query timeout in seconds")
    args = parser.parse_args()
    if args.padding_m < 0 or args.timeout <= 0:
        parser.error("--padding-m must be non-negative and --timeout must be positive")

    south, west, north, east = padded_bbox(read_stop_coordinates(args.stops), args.padding_m)
    bbox = f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"
    query = f"[out:xml][timeout:{args.timeout}];(way[highway]({bbox}););(._;>;);out body;"
    request = urllib.request.Request(
        args.endpoint,
        data=urllib.parse.urlencode({"data": query}).encode(),
        headers={"User-Agent": "tndp-tools/0.1 (OSM road extract for research)",
                 "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    print(f"Requesting highway ways for bbox south,west,north,east={bbox}")
    try:
        with urllib.request.urlopen(request, timeout=args.timeout + 30) as response:
            xml = response.read()
    except (urllib.error.URLError, TimeoutError) as exc:
        raise SystemExit(f"Overpass request failed: {exc}") from exc

    if not xml.lstrip().startswith(b"<?xml") and b"<osm" not in xml[:1000]:
        preview = xml[:300].decode("utf-8", errors="replace").strip()
        raise SystemExit(f"Overpass returned a non-OSM response: {preview}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.out.suffix == ".gz":
        with gzip.open(args.out, "wb") as f:
            f.write(xml)
    else:
        args.out.write_bytes(xml)
    print(f"Downloaded {len(xml):,} bytes of OSM XML to {args.out}")
    print("Data © OpenStreetMap contributors, available under the ODbL.")


if __name__ == "__main__":
    main()
