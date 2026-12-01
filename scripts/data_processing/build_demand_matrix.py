#!/usr/bin/env python3
"""Build a synthetic, route-independent relative OD demand matrix."""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import rasterio
from rasterio.warp import transform as transform_coords
from rasterio.windows import Window, from_bounds

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STOPS = ROOT / "data/processed/irun/collapsed_stops.csv"
DEFAULT_ACTIVITIES = ROOT / "data/raw/activity/irun_workplaces.geojson"
DEFAULT_OSM = ROOT / "data/raw/osm/irun_bbox.osm.gz"
DEFAULT_POPULATION = ROOT / "data/raw/population/JRC-ESTAT_Census_Population_2021_100m.zip"
DEFAULT_DISTANCES = ROOT / "data/processed/irun/collapsed_distance_matrix_m.csv"
DEFAULT_OUT = ROOT / "data/processed/irun"
PURPOSES = {"commute": "work", "education": "education", "health": "health",
            "shopping": "shopping", "leisure": "leisure", "rail_access": "station"}


def haversine(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    q = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * 6_371_008.8 * math.asin(math.sqrt(q))


def load_stops(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        raise SystemExit(f"No stop clusters found in {path}")
    return [{**row, "latitude": float(row["latitude"]), "longitude": float(row["longitude"])}
            for row in rows]


def classify(tags: dict[str, str]):
    building = tags.get("building", "").lower()
    amenity = tags.get("amenity", "").lower()
    shop = tags.get("shop", "").lower()
    leisure = tags.get("leisure", "").lower()
    tourism = tags.get("tourism", "").lower()
    railway = tags.get("railway", "").lower()
    public_transport = tags.get("public_transport", "").lower()

    residential_types = {"apartments", "residential", "house", "detached", "semidetached_house",
                         "terrace", "dormitory", "bungalow", "houseboat"}
    if building in residential_types:
        return "home", 1.0

    if amenity in {"school", "college", "university", "kindergarten"} or building in {"school", "kindergarten", "university", "college"}:
        return "education", 1.0
    if amenity in {"hospital", "clinic", "doctors", "health_post", "social_facility"} or building in {"hospital", "clinic"}:
        return "health", 1.0
    if railway in {"station", "halt", "tram_stop"} or public_transport == "station" or amenity == "bus_station":
        return "station", 1.0
    if shop or amenity == "marketplace":
        return "shopping", 1.0
    if amenity in {"theatre", "cinema", "library", "arts_centre", "community_centre", "place_of_worship"} or leisure or tourism:
        return "leisure", 1.0
    if (tags.get("office") or tags.get("industrial") or
            building in {"commercial", "industrial", "office", "retail"} or
            tags.get("landuse") in {"commercial", "industrial", "retail"}):
        return "work", 1.0
    return None


def load_activity(path: Path):
    features = []
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as f:
        for _, elem in ET.iterparse(f, events=("end",)):
            if elem.tag not in {"node", "way", "relation"}:
                continue
            tags = {tag.attrib["k"]: tag.attrib["v"] for tag in elem.findall("tag")}
            category_weight = classify(tags)
            if category_weight:
                center = elem.find("center")
                lat = elem.attrib.get("lat") or (center.attrib.get("lat") if center is not None else None)
                lon = elem.attrib.get("lon") or (center.attrib.get("lon") if center is not None else None)
                if lat is not None and lon is not None:
                    category, weight = category_weight
                    features.append({"osm_type": elem.tag, "osm_id": elem.attrib["id"],
                                     "category": category, "weight": weight,
                                     "latitude": float(lat), "longitude": float(lon),
                                     "name": tags.get("name", "")})
            elem.clear()
    return features


def polygon_center(coordinates):
    """Return a polygon centroid, accounting for holes and ring orientation."""
    if not coordinates or not coordinates[0]:
        return None
    # These features cover a small local area, so planar lon/lat centroid is
    # adequate as a location proxy. Ring orientation gives holes the opposite sign.
    weighted_x = weighted_y = signed_area = 0.0
    for ring in coordinates:
        area2 = cx = cy = 0.0
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            cross = float(x1) * float(y2) - float(x2) * float(y1)
            area2 += cross
            cx += (float(x1) + float(x2)) * cross
            cy += (float(y1) + float(y2)) * cross
        if abs(area2) > 1e-18:
            # Centroid components use area2 as denominator; preserve the ring sign.
            weighted_x += cx / 3.0
            weighted_y += cy / 3.0
            signed_area += area2
    if abs(signed_area) <= 1e-18:
        return None
    return weighted_y / signed_area, weighted_x / signed_area


def load_geojson_activities(path: Path):
    data = json.loads(path.read_text(encoding="utf-8"))
    features = []
    for feature in data.get("features", []):
        props = feature.get("properties") or {}
        geom = feature.get("geometry") or {}
        coordinates = geom.get("coordinates") or []
        if geom.get("type") == "Point":
            lon, lat = coordinates[:2]
            center = (float(lat), float(lon))
        elif geom.get("type") == "Polygon":
            center = polygon_center(coordinates)
        elif geom.get("type") == "MultiPolygon":
            centers = [polygon_center(poly) for poly in coordinates]
            centers = [center for center in centers if center]
            center = (sum(p[0] for p in centers) / len(centers),
                      sum(p[1] for p in centers) / len(centers)) if centers else None
        else:
            center = None
        category = props.get("category")
        if center and category in {"work", "education", "health", "shopping", "leisure", "station"}:
            features.append({"osm_type": "external", "osm_id": str(props.get("OBJECTID", len(features))),
                             "category": category, "weight": 1.0,
                             "latitude": center[0], "longitude": center[1],
                             "name": str(props.get("GAE_DS_E", props.get("name", "")))})
    return features


def named_stop_landmarks(clusters):
    """Use explicit POI names in GTFS stop labels as supplemental activity cues."""
    categories = {
        "health": ("ospit", "hospital", "osasun", "ambulator", "clinic"),
        "education": ("eskola", "ikastola", "school", "colegio", "univers", "la salle"),
        "station": ("euskotren", "renfe", "estacion", "station", "geltoki", "train"),
        "shopping": ("merkatal", "merkatu", "mercado", "shopping", "supermarket"),
        "work": ("industrialde", "poligono industrial", "industrial estate"),
    }
    features = []
    for cluster in clusters:
        names = " ".join((cluster.get("representative_stop_name", ""),
                           cluster.get("member_stop_names", ""))).casefold()
        names = "".join(c for c in unicodedata.normalize("NFKD", names)
                        if not unicodedata.combining(c))
        for category, terms in categories.items():
            if any(term in names for term in terms):
                features.append({"osm_type": "gtfs_stop_name", "osm_id": cluster["cluster_id"],
                                 "category": category, "weight": 1.0,
                                 "latitude": cluster["latitude"],
                                 "longitude": cluster["longitude"],
                                 "name": cluster.get("representative_stop_name", "")})
    return features


def allocate(features, clusters):
    """Assign each raster cell or mapped feature to its nearest cluster."""
    scores = [0.0] * len(clusters)
    assigned = 0
    for feature in features:
        point = (feature["latitude"], feature["longitude"])
        nearest = min(range(len(clusters)), key=lambda i: haversine(
            point, (clusters[i]["latitude"], clusters[i]["longitude"])))
        scores[nearest] += feature["weight"]
        assigned += 1
    return scores, assigned


def population_origins(archive: Path, clusters):
    """Read population cells in the cluster bounding box and retain their counts."""
    try:
        with zipfile.ZipFile(archive) as zf:
            rasters = [name for name in zf.namelist() if name.lower().endswith((".tif", ".tiff"))]
    except (OSError, zipfile.BadZipFile) as exc:
        raise SystemExit(f"Could not read population-grid archive {archive}: {exc}") from exc
    if len(rasters) != 1:
        raise SystemExit(f"Expected exactly one GeoTIFF in {archive}; found {len(rasters)}")
    raster_path = f"/vsizip/{archive.resolve().as_posix()}/{rasters[0]}"
    with rasterio.open(raster_path) as dataset:
        if dataset.crs is None:
            raise SystemExit("Population GeoTIFF has no coordinate reference system")
        stop_x, stop_y = transform_coords(
            "EPSG:4326", dataset.crs,
            [s["longitude"] for s in clusters], [s["latitude"] for s in clusters],
        )
        window = from_bounds(min(stop_x), min(stop_y), max(stop_x), max(stop_y),
                             dataset.transform).round_offsets().round_lengths()
        window = window.intersection(Window(0, 0, dataset.width, dataset.height))
        values = dataset.read(1, window=window, masked=True)
        active = np.argwhere((~np.ma.getmaskarray(values)) & (values.filled(0) > 0))
        if not len(active):
            return [], 0
        global_rows = active[:, 0] + int(window.row_off)
        global_cols = active[:, 1] + int(window.col_off)
        xs, ys = rasterio.transform.xy(dataset.transform, global_rows, global_cols, offset="center")
        lons, lats = transform_coords(dataset.crs, "EPSG:4326", xs, ys)
        cells = [{"latitude": float(lat), "longitude": float(lon),
                  "weight": float(values[row, col])}
                 for (row, col), lat, lon in zip(active, lats, lons)
                 if float(values[row, col]) > 0]
    return cells, len(cells)


def gravity_matrix(origins, attractions, distances):
    """Gravity model with destination counts and inverse road-distance impedance."""
    n = len(origins)
    flows = [[0.0] * n for _ in range(n)]
    for i, origin in enumerate(origins):
        if origin <= 0:
            continue
        for j, attraction in enumerate(attractions):
            distance = distances[i][j]
            if i == j or attraction <= 0 or distance is None or distance <= 0:
                continue
            flows[i][j] = origin * attraction / distance
    # Daily round trips: pair each outbound opportunity with an equal return flow.
    return [[flows[i][j] + flows[j][i] for j in range(n)] for i in range(n)]


def normalize(matrix):
    total = sum(map(sum, matrix))
    return [[value / total if total else 0.0 for value in row] for row in matrix]


def read_distance_matrix(path: Path, clusters):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    ids = [cluster["cluster_id"] for cluster in clusters]
    if len(rows) != len(ids) + 1 or rows[0][1:] != ids:
        raise SystemExit(f"Distance matrix cluster IDs or dimensions do not match {path}")
    if [row[0] for row in rows[1:]] != ids or any(len(row) != len(ids) + 1 for row in rows[1:]):
        raise SystemExit(f"Distance matrix must be square and ordered like clusters: {path}")
    try:
        return [[None if value.strip() == "" else float(value) for value in row[1:]]
                for row in rows[1:]]
    except ValueError as exc:
        raise SystemExit(f"Invalid distance value in {path}: {exc}") from exc


def write_matrix(path: Path, clusters, matrix):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        ids = [row["cluster_id"] for row in clusters]
        writer.writerow(["cluster_id", *ids])
        for cluster, row in zip(clusters, matrix):
            writer.writerow([cluster["cluster_id"], *[f"{v:.10f}" for v in row]])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clusters", type=Path, default=DEFAULT_STOPS,
                        help="collapsed_stops.csv")
    parser.add_argument("--osm", type=Path, default=DEFAULT_OSM,
                        help="local OSM extract used for mapped POI tags, XML plain or gzip")
    parser.add_argument("--activities", type=Path, default=DEFAULT_ACTIVITIES,
                        help="GeoEuskadi activity GeoJSON")
    parser.add_argument("--population-grid", type=Path, default=DEFAULT_POPULATION,
                        help="JRC/Eurostat 2021 100 m population grid ZIP")
    parser.add_argument("--distance-matrix", type=Path, default=DEFAULT_DISTANCES,
                        help="independent road-distance matrix between collapsed stops")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    clusters = load_stops(args.clusters)
    distances = read_distance_matrix(args.distance_matrix, clusters)
    features = (load_activity(args.osm) + load_geojson_activities(args.activities)
                + named_stop_landmarks(clusters))
    by_category = defaultdict(list)
    for feature in features:
        by_category[feature["category"]].append(feature)
    population_cells, population_count = population_origins(args.population_grid, clusters)
    home_scores, home_count = allocate(population_cells, clusters)
    if not any(home_scores):
        raise SystemExit("No population-grid cells were assigned to stops; cannot form demand origins")

    category_scores = {}
    assignment_counts = {}
    for category in {"work", "education", "health", "shopping", "leisure", "station"}:
        category_scores[category], assignment_counts[category] = allocate(by_category[category], clusters)

    args.out_dir.mkdir(parents=True, exist_ok=True)
    parts = {}
    available_purposes = {purpose: category for purpose, category in PURPOSES.items()
                          if any(category_scores[category])}
    if not available_purposes:
        raise SystemExit("No mapped destination features matched the configured purposes")
    for purpose in PURPOSES:
        (args.out_dir / f"demand_{purpose}_relative.csv").unlink(missing_ok=True)
    raw_parts = {}
    for purpose, category in available_purposes.items():
        raw = gravity_matrix(home_scores, category_scores[category], distances)
        if not sum(map(sum, raw)):
            continue
        raw_parts[purpose] = raw
        parts[purpose] = normalize(raw)
        write_matrix(args.out_dir / f"demand_{purpose}_relative.csv", clusters, parts[purpose])
    combined = [[0.0] * len(clusters) for _ in clusters]
    for matrix in raw_parts.values():
        for i in range(len(clusters)):
            for j in range(len(clusters)):
                combined[i][j] += matrix[i][j]
    write_matrix(args.out_dir / "demand_matrix_relative.csv", clusters, normalize(combined))

    with (args.out_dir / "demand_activity_scores.csv").open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["cluster_id", "population_origin_weight", "workplace_area_proxy", "education_proxy",
                         "health_proxy", "shopping_proxy", "leisure_proxy", "rail_station_proxy"])
        for i, cluster in enumerate(clusters):
            writer.writerow([cluster["cluster_id"], f"{home_scores[i]:.4f}",
                             *[f"{category_scores[c][i]:.4f}" for c in
                               ("work", "education", "health", "shopping", "leisure", "station")]])

    purpose_names = ", ".join(parts)
    with (args.out_dir / "demand_method.md").open("w", encoding="utf-8") as f:
        f.write("# Synthetic relative demand matrix\n\n")
        f.write("This is a synthetic relative-demand input, not observed ridership or an absolute passenger forecast. The matrix is independent of existing bus routes, shapes, schedules and frequencies. Its values sum to 1 across all OD pairs.\n\n")
        f.write(f"Built for {len(clusters)} collapsed stops from {len(features)} destination features and {population_count} nonempty population-grid cells. All {home_count} cells were assigned to their nearest stop cluster. Each mapped destination feature was also assigned to its nearest cluster.\n\n")
        f.write("## Method\n\n")
        f.write("Population counts from the 2021 JRC/Eurostat 100 m raster provide origin weights. Destination attraction uses GeoEuskadi economic-activity area polygons as coarse workplace-area proxies, qualifying OSM POI tags, and explicit school/health/station/shop cues in GTFS stop names. The GeoEuskadi features are mapped areas, not counts of jobs or establishments. Each mapped feature contributes one count; each population cell contributes its raster population count. Each cell and feature is assigned to its nearest stop cluster.\n\n")
        f.write("For each available destination category, origins are distributed in proportion to destination-feature counts divided by independent road distance. Category matrices are summed before normalizing, so categories with more mapped features contribute proportionally more without manually assigned purpose shares. Flows are mirrored for return trips and diagonal flows are excluded.\n\n")
        f.write(f"Available destination categories: {purpose_names}. Their contributions arise from mapped feature counts, not fixed purpose shares.\n\n")
        f.write("## Limitations and later calibration\n\n")
        f.write("The population raster is a 2021 census-based 100 m grid; its downscaling inherits uncertainty from residential building and land-use proxies. GeoEuskadi activity polygons represent broad areas rather than job counts; OSM workplace/POI coverage and stop-name cues are incomplete. The inverse-distance gravity form, equal feature counts, nearest-stop assignment, and mirrored return flows are structural assumptions; the available sources contain no observed trips from which to estimate them. This output has relative weights only; it must not be read as trips/day or bus passenger demand. The purpose-specific CSVs are retained so departure-time profiles can be applied later for a time-dependent demand matrix.\n\n")
        f.write("Population source: JRC/Eurostat Census Population Grid 2021, 100 m; attribution to the European Commission. Activity-area source: GeoEuskadi, economic activity layer. OSM source: OpenStreetMap contributors; © OpenStreetMap contributors, ODbL. GTFS stop-name cues: the input feed.\n")

    print(f"clusters={len(clusters)} destination_features={len(features)} population_cells={population_count} origins_assigned={home_count}")
    print(f"purpose_matrices={len(parts)} categories={purpose_names}")
    print(f"wrote relative demand matrix and diagnostics to {args.out_dir}")


if __name__ == "__main__":
    main()
