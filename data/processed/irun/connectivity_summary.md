# Irun directed road-network connectivity

Analysis of `irun_road_time_matrix_minutes.csv` (78 GTFS stops; 6,084 directed origin-destination pairs).

- **Weakly connected components:** 1 containing all 78 stops. Every stop pair is connected if one-way restrictions are ignored.
- **Strongly connected components:** one group of 74 stops, plus four one-stop components: 1553, 1555, 1586, and 1579. The 74-stop group can mutually reach itself; the four singletons are not mutually reachable with the main group under directed one-way roads.
- **No-path directed pairs:** 302 (all are listed in `irun_unreachable_pairs.csv`).

The missing pairs have a compact pattern:

- Each of the 74 stops in the main strongly connected group cannot reach stop **1555** (`Lastaola Postetxearena, 16 Behobia`): 74 pairs. Stop 1555 can reach the main group, but the reverse paths are absent.
- Stop **1553** (`Iglesia-dario De Regoyos, 4 (irun)`) can reach only itself, 1586, and 1579: 75 missing pairs.
- Stop **1586** (`Dario Regoyos 10`) can reach only itself and 1579: 76 missing pairs.
- Stop **1579** (`Portu Plazatxoa`) can reach only itself: 77 missing pairs.

These are **directed reachability** results, not separate physical islands: the undirected projection of the road graph is connected. The asymmetry follows the OSM one-way tags and should be checked for the four stop locations and their nearby roads before using the matrix as a final line-design cost input. The 302 blank cells are kept blank rather than assigned artificial times.
