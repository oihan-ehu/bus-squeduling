#!/usr/bin/env python3
"""Run the GTFS-to-matrices data-processing pipeline for one feed directory."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROCESSING = Path(__file__).resolve().parent


def find_stops(gtfs_dir: Path, temp_dir: Path) -> Path:
    """Find stops.txt directly, or extract it from the one GTFS zip in a dir."""
    direct = sorted(p for p in gtfs_dir.rglob("stops.txt") if p.is_file())
    if len(direct) == 1:
        return direct[0]
    if len(direct) > 1:
        raise SystemExit(f"Found multiple stops.txt files under {gtfs_dir}; use a directory containing one feed")

    archives = sorted(p for p in gtfs_dir.iterdir()
                      if p.is_file() and p.suffix.lower() == ".zip")
    if len(archives) != 1:
        raise SystemExit(f"Expected one stops.txt or one GTFS .zip in {gtfs_dir}; found {len(archives)} zip files")
    archive = archives[0]
    try:
        with zipfile.ZipFile(archive) as zf:
            entries = [name for name in zf.namelist()
                       if not name.endswith("/") and Path(name).name.lower() == "stops.txt"]
            if len(entries) != 1:
                raise SystemExit(f"Expected one stops.txt in {archive}; found {len(entries)}")
            target = temp_dir / "stops.txt"
            with zf.open(entries[0]) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
    except (zipfile.BadZipFile, OSError) as exc:
        raise SystemExit(f"Could not read GTFS archive {archive}: {exc}") from exc
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gtfs_dir", type=Path,
                        help="directory containing stops.txt or one GTFS .zip archive")
    parser.add_argument("--feed-name", help="name for output directories (defaults to directory name)")
    parser.add_argument("--padding-m", type=float, default=1500,
                        help="OSM bounding-box padding in metres (default: 1500)")
    parser.add_argument("--threshold-m", type=float, default=250,
                        help="maximum stop-cluster diameter in metres (default: 250)")
    parser.add_argument("--osm-out", type=Path,
                        help="OSM extract path (default: data/raw/osm/<feed-name>.osm.gz)")
    parser.add_argument("--out-dir", type=Path,
                        help="processed output directory (default: data/processed/<feed-name>)")
    parser.add_argument("--activity-data", "--activity-osm", dest="activity_data", type=Path,
                        help="GeoEuskadi activity GeoJSON (default: data/raw/activity/<feed-name>_workplaces.geojson)")
    parser.add_argument("--population-grid", type=Path,
                        help="JRC/Eurostat population grid ZIP (downloaded automatically if absent)")
    parser.add_argument("--refresh-downloads", action="store_true",
                        help="download OSM and population inputs again even if cached files exist")
    args = parser.parse_args()

    gtfs_dir = args.gtfs_dir.resolve()
    if not gtfs_dir.is_dir():
        parser.error(f"GTFS directory does not exist: {gtfs_dir}")
    feed_name = args.feed_name or gtfs_dir.name
    if Path(feed_name).name != feed_name or feed_name in {"", ".", ".."}:
        parser.error("--feed-name must be a simple directory name")
    osm_path = (args.osm_out or ROOT / "data/raw/osm" / f"{feed_name}.osm.gz").resolve()
    out_dir = (args.out_dir or ROOT / "data/processed" / feed_name).resolve()
    activity_path = (args.activity_data or ROOT / "data/raw/activity" / f"{feed_name}_workplaces.geojson").resolve()
    population_path = (args.population_grid or ROOT / "data/raw/population/JRC-ESTAT_Census_Population_2021_100m.zip").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="tndp-gtfs-") as scratch:
        stops_path = find_stops(gtfs_dir, Path(scratch))
        steps = []
        if args.refresh_downloads or not osm_path.is_file():
            steps.append(("Download OSM road extract", [
                sys.executable, str(PROCESSING / "download_osm.py"),
                "--stops", str(stops_path), "--out", str(osm_path),
                "--padding-m", str(args.padding_m),
            ]))
        else:
            print(f"Using existing OSM road extract: {osm_path}")
        steps.extend([
            ("Build directed road matrices", [
                sys.executable, str(PROCESSING / "build_road_matrices.py"),
                "--stops", str(stops_path), "--osm", str(osm_path),
                "--out-dir", str(out_dir),
            ]),
            ("Collapse nearby stops and symmetrize matrices", [
                sys.executable, str(PROCESSING / "collapse_stops.py"),
                "--stops", str(stops_path),
                "--time-matrix", str(out_dir / "road_time_matrix_minutes.csv"),
                "--distance-matrix", str(out_dir / "road_distance_on_fastest_time_path_m.csv"),
                "--threshold-m", str(args.threshold_m), "--out-dir", str(out_dir),
            ]),
        ])
        if args.refresh_downloads or not activity_path.is_file():
            steps.append(("Download GeoEuskadi economic activity data", [
                sys.executable, str(PROCESSING / "download_activity_data.py"),
                "--stops", str(stops_path), "--out", str(activity_path),
            ]))
        else:
            print(f"Using existing economic activity data: {activity_path}")
        if args.refresh_downloads or not population_path.is_file():
            steps.append(("Download population grid if needed", [
                sys.executable, str(PROCESSING / "download_population_grid.py"),
                "--out", str(population_path),
            ]))
        else:
            print(f"Using existing population grid: {population_path}")
        steps.extend([
            ("Build data-derived relative demand matrices", [
                sys.executable, str(PROCESSING / "build_demand_matrix.py"),
                "--clusters", str(out_dir / "collapsed_stops.csv"),
                "--osm", str(osm_path), "--activities", str(activity_path),
                "--population-grid", str(population_path),
                "--distance-matrix", str(out_dir / "collapsed_distance_matrix_m.csv"),
                "--out-dir", str(out_dir),
            ]),
            ("Render stops and collapsed clusters map", [
                sys.executable, str(PROCESSING / "visualize_stops.py"),
                "--stops", str(stops_path), "--osm", str(osm_path),
                "--clusters", str(out_dir / "collapsed_stops.csv"),
                "--out", str(out_dir / "stops_map.html"),
            ]),
            ("Plot demand distribution", [
                sys.executable, str(PROCESSING / "plot_demand_distribution.py"),
                "--demand-matrix", str(out_dir / "demand_matrix_relative.csv"),
                "--out", str(out_dir / "demand_distribution.png"),
            ]),
        ])
        for label, command in steps:
            print(f"\n== {label} ==", flush=True)
            subprocess.run(command, check=True)

    print(f"\nPipeline complete. OSM extract: {osm_path}")
    print(f"Processed matrices: {out_dir}")


if __name__ == "__main__":
    main()
