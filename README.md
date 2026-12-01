# TNDP tools

A small `uv` project for preparing transit-network inputs and, later, solving the line-design and scheduling problems. It is organized around scripts; there is no installable application package or runtime dependency set.

## Layout

```text
data/
  raw/                       Original GTFS and OpenStreetMap inputs
  processed/<feed>/          Stops, matrices, and other derived inputs
scripts/
  data_processing/           Feed conversion and matrix preparation
  algorithms/                TNDP line-design and scheduling algorithms
```

Keep raw inputs unchanged. Data-processing scripts read from `data/raw` (or explicit paths) and write derived files to `data/processed`. Problem-solving algorithms belong under `scripts/algorithms` and should consume the processed files.

## Current Irun workflow

Download an OSM road extract around the GTFS stops, then build road travel-time and distance matrices from that independent network:

```sh
uv run python scripts/data_processing/download_osm.py
uv run python scripts/data_processing/build_road_matrices.py
```

The downloader uses a bounding box around the supplied `stops.txt`, expanded by 1,500 m by default. Set `--padding-m` to adjust the area and `--out` to choose the extract path. The default output matches the road-matrix script's default input. For another feed, pass its `--stops` path and set `--out`, then pass that same path to `build_road_matrices.py --osm`.

To run the full workflow for another feed directory, use the pipeline. The directory may contain `stops.txt` (including in a nested folder) or one GTFS zip containing it:

```sh
uv run python scripts/data_processing/run_pipeline.py data/raw/gtfs/another-feed
```

The pipeline downloads a feed-specific OSM road extract under `data/raw/osm/` and GeoEuskadi economic-activity polygons under `data/raw/activity/`. It downloads the JRC/Eurostat population grid once under `data/raw/population/`, builds the directed road matrices, collapses nearby stops, and generates relative demand matrices. Set `--feed-name` if the directory name is not the desired output name; `--padding-m` and `--threshold-m` adjust the OSM margin and clustering distance.

The pipeline writes `stops_map.html` and `demand_distribution.png` separately in the processed output directory. The HTML map shows GTFS stops or collapsed representative clusters over the road geometry. The PNG plots the distribution of total demand interaction across clusters as both a histogram and a ranked curve. To plot a purpose matrix, run `uv run python scripts/data_processing/plot_demand_distribution.py --demand-matrix data/processed/irun/demand_commute_relative.csv --out data/processed/irun/demand_commute_distribution.png`. The map is standalone and offline.

Demand outputs include `demand_matrix_relative.csv` (all-purpose matrix), `demand_<purpose>_relative.csv` (purpose-specific matrices), `demand_activity_scores.csv`, and `demand_method.md`. Population counts and mapped destination-feature counts set their respective weights; the model has no manually assigned purpose percentages or attraction multipliers. It assigns cells and features to their nearest clusters and applies inverse road distance to destination attraction. The resulting matrix is relative, not trips/day or observed ridership. These sources contain no observed trips, so the gravity form, equal feature counts, and return-trip symmetry remain structural assumptions. The model uses no existing bus routes, schedules, or frequencies. Review `demand_method.md` before using the synthetic matrices.

Collapse nearby stops and produce a symmetric expected-time matrix:

```sh
uv run python scripts/data_processing/collapse_stops.py
```

Set the clustering distance in metres with `--threshold-m` (for example, `--threshold-m 300`). It defaults to 250 m.

Both commands default to the Irun files and write to `data/processed/irun/`. Override the input and output paths to process another feed:

```sh
uv run python scripts/data_processing/build_road_matrices.py \
  --stops data/raw/gtfs/another-feed/stops.txt \
  --osm data/raw/osm/another-area.osm.gz \
  --out-dir data/processed/another-feed

uv run python scripts/data_processing/collapse_stops.py \
  --stops data/raw/gtfs/another-feed/stops.txt \
  --time-matrix data/processed/another-feed/road_time_matrix_minutes.csv \
  --distance-matrix data/processed/another-feed/road_distance_on_fastest_time_path_m.csv \
  --threshold-m 250 \
  --out-dir data/processed/another-feed
```

The current data and assumptions are documented in [data/processed/irun/README.md](data/processed/irun/README.md). The OSM extract attribution is in that file as well.
