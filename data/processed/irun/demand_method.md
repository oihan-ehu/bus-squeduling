# Synthetic relative demand matrix

This is a synthetic relative-demand input, not observed ridership or an absolute passenger forecast. The matrix is independent of existing bus routes, shapes, schedules and frequencies. Its values sum to 1 across all OD pairs.

Built for 41 collapsed stops from 23 destination features and 800 nonempty population-grid cells. All 800 cells were assigned to their nearest stop cluster. Each mapped destination feature was also assigned to its nearest cluster.

## Method

Population counts from the 2021 JRC/Eurostat 100 m raster provide origin weights. Destination attraction uses GeoEuskadi economic-activity area polygons as coarse workplace-area proxies, qualifying OSM POI tags, and explicit school/health/station/shop cues in GTFS stop names. The GeoEuskadi features are mapped areas, not counts of jobs or establishments. Each mapped feature contributes one count; each population cell contributes its raster population count. Each cell and feature is assigned to its nearest stop cluster.

For each available destination category, origins are distributed in proportion to destination-feature counts divided by independent road distance. Category matrices are summed before normalizing, so categories with more mapped features contribute proportionally more without manually assigned purpose shares. Flows are mirrored for return trips and diagonal flows are excluded.

Available destination categories: commute, education, health, shopping, rail_access. Their contributions arise from mapped feature counts, not fixed purpose shares.

## Limitations and later calibration

The population raster is a 2021 census-based 100 m grid; its downscaling inherits uncertainty from residential building and land-use proxies. GeoEuskadi activity polygons represent broad areas rather than job counts; OSM workplace/POI coverage and stop-name cues are incomplete. The inverse-distance gravity form, equal feature counts, nearest-stop assignment, and mirrored return flows are structural assumptions; the available sources contain no observed trips from which to estimate them. This output has relative weights only; it must not be read as trips/day or bus passenger demand. The purpose-specific CSVs are retained so departure-time profiles can be applied later for a time-dependent demand matrix.

Population source: JRC/Eurostat Census Population Grid 2021, 100 m; attribution to the European Commission. Activity-area source: GeoEuskadi, economic activity layer. OSM source: OpenStreetMap contributors; © OpenStreetMap contributors, ODbL. GTFS stop-name cues: the input feed.
