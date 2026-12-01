# TNDP algorithms

Put C++ problem-solving code here: for example, route-set generation, line selection, frequency optimization, and vehicle scheduling.

Algorithms should consume inputs from `data/processed/<feed>/`. Keep GTFS/OSM parsing, stop aggregation, and matrix preparation in `scripts/data_processing/` so optimization code can work from a stable, feed-independent input format.

There are no optimization algorithms in this directory yet.

## Shared C++ problem module

`common.hpp` is a header-only C++17 module for the common TNDP data model,
feasibility checks, objective calculations, and labeled matrix CSV input. It
uses zero-based stop indices internally. Matrix CSV files use the format
written by the data-processing scripts: a first column and header row of stop
IDs, followed by a square matrix. The IDs are returned so algorithm output can
be mapped back to the data.

```cpp
#include "algorithms/common.hpp"

auto [travel_time, stop_ids] = tndp::read_matrix_csv("expected_time_matrix_minutes.csv");
auto [demand, demand_ids] = tndp::read_matrix_csv("demand_matrix_relative.csv");
if (stop_ids != demand_ids) throw std::runtime_error("matrix stop order differs");

tndp::Problem problem{travel_time, demand, 5.0, 3, 3, 12, stop_ids};
problem.validate();
tndp::Network network{{0, 1, 2, 3}, {3, 4, 5}, {6, 2, 7}};
auto score = tndp::evaluate(problem, network);
// score.passenger_cost is F1, score.network_length is F2.
```

`evaluate` builds the line-stop graph, allows transfers only at shared stops,
and runs shortest paths from each origin. As in the problem definition, F1 is
infinite if any positive-demand pair is unreachable; `unserved_demand` reports
the corresponding demand share. Line length counts travel time in both
directions for every adjacent stop pair. A line cannot repeat a stop, but
different lines may share stops. `Problem::validate` checks matrix dimensions,
demand normalization, and parameter bounds; `is_feasible` checks a candidate
network against those bounds.
