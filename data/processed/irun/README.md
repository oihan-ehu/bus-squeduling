# Irun processed inputs

## Files

- `road_time_matrix_minutes.csv`: directed stop-to-stop matrix before collapsing; rows are origins, columns are destinations, and blank cells indicate no directed path.
- `road_distance_on_fastest_time_path_m.csv`: distance along the fastest-time road path, not an independent shortest-distance matrix.
- `stop_road_snaps.csv`: distance from each GTFS stop to the nearest eligible road segment.
- `unreachable_pairs.csv` and `connectivity_summary.md`: reachability details for the directed matrix.
- `collapsed_stops.csv`: 41 representative stops formed from the 78 GTFS stops.
- `expected_time_matrix_minutes.csv`: symmetric expected road travel times for the collapsed stops, in minutes.
- `collapsed_distance_matrix_m.csv`: symmetric road distances for the collapsed stops, in metres.
- `collapsed_method.md`: stop-clustering and matrix-symmetrization details.
- `demand_matrix_relative.csv`: normalized all-purpose synthetic relative demand across stop clusters.
- `demand_<purpose>_relative.csv`: normalized purpose-specific synthetic matrices, retained for later time-of-day profiles.
- `demand_activity_scores.csv` and `demand_method.md`: population origin weights, destination attraction proxies, model assumptions, and limitations.
- `stops_map.html`: offline map with a switch between original stops and collapsed clusters.
- `demand_distribution.png`: histogram and rank plot of per-cluster total demand interaction from the all-purpose matrix.

## Method and assumptions

Stop locations come from `data/raw/gtfs/irunbus/stops.txt`. The independent street graph comes from `data/raw/osm/irun_bbox.osm.gz`. GTFS routes, shapes, trips, and schedules do not determine road paths or edge costs. Stops are projected onto their nearest eligible OSM road segment, and directed paths honor one-way tags.

Road time is segment length divided by an assumed bus cruising speed, capped by numeric OSM speed limits. These values are modelling assumptions, not observed bus speeds:

| OSM road class | Assumed speed (km/h) |
| --- | ---: |
| living_street | 8 |
| service | 15 |
| residential, unclassified | 20 |
| tertiary | 25 |
| secondary | 30 |
| primary | 35 |
| trunk | 50 |

Times exclude dwell, waiting, transfers, traffic, signals, turning penalties, and bus acceleration. Stop snap distance adds no time; large snap distances need review.

The collapsed data uses complete-link geographic clusters with a 250 m maximum pairwise separation. Each cluster is represented by a member stop nearest the cluster's geographic medoid. The expected-time matrix averages the two directed estimates when both exist, or uses the one available direction. The current matrix has no blank pairs.

## Provenance and attribution

- GTFS: Irunbus feed in `data/raw/gtfs/irunbus/`, dated 2026-11-02 and valid through 2027-01-31.
- OSM: OpenStreetMap contributors, retrieved 2026-11-03 from 12 tiles covering approximately longitude -1.846 to -1.750 and latitude 43.315 to 43.350. © OpenStreetMap contributors, available under the [Open Database License](https://www.openstreetmap.org/copyright).
- Synthetic demand population origins: JRC/Eurostat Census Population Grid 2021, 100 m, modified 2026-07. Population counts are from the 2021 census and disaggregated to 100 m using residential built-up proxies. [Dataset and reuse conditions](https://data.jrc.ec.europa.eu/dataset/98336641-fd1c-4992-8c7b-c470dd5eb81e).
- Synthetic demand destinations: GeoEuskadi economic-activity area polygons, qualifying OpenStreetMap POIs, and GTFS stop-name cues. The GeoEuskadi polygons are broad activity areas, not counts of jobs or establishments. OSM © OpenStreetMap contributors, available under the [Open Database License](https://www.openstreetmap.org/copyright).

## Rebuild

From the project root:

```sh
uv run python scripts/data_processing/build_road_matrices.py
uv run python scripts/data_processing/collapse_stops.py
```

The scripts accept `--stops`, `--osm`, `--time-matrix`, `--distance-matrix`, and `--out-dir` overrides for other feeds and areas. See the project [README](../../../README.md) for an example.
