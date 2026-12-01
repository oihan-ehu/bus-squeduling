#pragma once

// Shared model and objective evaluation for transit-network heuristics.
// Stop indices in this API are zero-based; matrix CSV labels are retained in
// stop_ids so algorithms can map results back to the input data.

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <fstream>
#include <limits>
#include <queue>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace tndp {

using Matrix = std::vector<std::vector<double>>;
using Line = std::vector<std::size_t>;
using Network = std::vector<Line>;
inline constexpr double infinity = std::numeric_limits<double>::infinity();

struct Problem {
    Matrix travel_time;
    Matrix demand;
    double transfer_penalty = 0.0;
    std::size_t line_count = 0;
    std::size_t min_stops_per_line = 2;
    std::size_t max_stops_per_line = 2;
    std::vector<std::string> stop_ids;

    std::size_t stop_count() const { return travel_time.size(); }

    void validate() const {
        const auto n = travel_time.size();
        if (n == 0 || demand.size() != n)
            throw std::invalid_argument("travel-time and demand matrices must have the same nonzero size");
        if (line_count == 0) throw std::invalid_argument("line_count must be positive");
        if (min_stops_per_line < 2 || min_stops_per_line > max_stops_per_line || max_stops_per_line > n)
            throw std::invalid_argument("invalid per-line stop bounds");
        if (!std::isfinite(transfer_penalty) || transfer_penalty < 0)
            throw std::invalid_argument("transfer penalty must be finite and nonnegative");
        if (!stop_ids.empty() && stop_ids.size() != n)
            throw std::invalid_argument("stop_ids size must match matrix dimensions");

        double demand_sum = 0.0;
        for (std::size_t i = 0; i < n; ++i) {
            if (travel_time[i].size() != n || demand[i].size() != n)
                throw std::invalid_argument("matrices must be square");
            for (std::size_t j = 0; j < n; ++j) {
                const double t = travel_time[i][j], d = demand[i][j];
                if (std::isnan(t) || t < 0) throw std::invalid_argument("travel times must be nonnegative");
                if (!std::isfinite(d) || d < 0) throw std::invalid_argument("demand values must be finite and nonnegative");
                if (i == j && d != 0) throw std::invalid_argument("diagonal demand must be zero");
                demand_sum += d;
            }
        }
        if (std::abs(demand_sum - 1.0) > 1e-8)
            throw std::invalid_argument("demand matrix must sum to one");
    }
};

// Reads the labeled square CSV format produced by scripts/data_processing.
inline std::pair<Matrix, std::vector<std::string>> read_matrix_csv(const std::string& path) {
    std::ifstream input(path);
    if (!input) throw std::runtime_error("cannot open matrix CSV: " + path);
    std::string line;
    if (!std::getline(input, line)) throw std::runtime_error("empty matrix CSV: " + path);
    auto split = [](const std::string& row) {
        std::vector<std::string> fields;
        std::stringstream stream(row);
        std::string field;
        while (std::getline(stream, field, ',')) fields.push_back(field);
        if (!row.empty() && row.back() == ',') fields.emplace_back();
        return fields;
    };
    auto header = split(line);
    if (header.size() < 2) throw std::runtime_error("matrix CSV has no stop columns: " + path);
    std::vector<std::string> ids(header.begin() + 1, header.end());
    Matrix matrix;
    while (std::getline(input, line)) {
        if (line.empty()) continue;
        auto fields = split(line);
        if (fields.size() != ids.size() + 1) throw std::runtime_error("malformed matrix row in: " + path);
        if (matrix.size() >= ids.size()) throw std::runtime_error("matrix CSV has extra rows: " + path);
        if (fields[0] != ids[matrix.size()]) throw std::runtime_error("row/column stop labels differ in: " + path);
        std::vector<double> row;
        row.reserve(ids.size());
        for (std::size_t j = 1; j < fields.size(); ++j) {
            std::size_t used = 0;
            double value;
            try { value = std::stod(fields[j], &used); }
            catch (...) { throw std::runtime_error("invalid numeric value in: " + path); }
            if (used != fields[j].size()) throw std::runtime_error("invalid numeric value in: " + path);
            row.push_back(value);
        }
        matrix.push_back(std::move(row));
    }
    if (matrix.size() != ids.size()) throw std::runtime_error("matrix CSV is not square: " + path);
    return {std::move(matrix), std::move(ids)};
}

inline bool is_feasible(const Problem& problem, const Network& network) {
    if (network.size() != problem.line_count) return false;
    for (const auto& line : network) {
        if (line.size() < problem.min_stops_per_line || line.size() > problem.max_stops_per_line) return false;
        std::vector<bool> seen(problem.stop_count(), false);
        for (auto stop : line) {
            if (stop >= problem.stop_count() || seen[stop]) return false;
            seen[stop] = true;
        }
    }
    return true;
}

inline void require_feasible(const Problem& problem, const Network& network) {
    if (!is_feasible(problem, network)) throw std::invalid_argument("network is not feasible for this problem");
}

inline double line_length(const Problem& problem, const Line& line) {
    double length = 0.0;
    for (std::size_t r = 1; r < line.size(); ++r)
        length += problem.travel_time[line[r - 1]][line[r]] + problem.travel_time[line[r]][line[r - 1]];
    return length;
}

inline double network_length(const Problem& problem, const Network& network) {
    double length = 0.0;
    for (const auto& line : network) length += line_length(problem, line);
    return length;
}

struct Evaluation {
    double passenger_cost = infinity;
    double network_length = infinity;
    double unserved_demand = 1.0;
    Matrix journey_cost;
};

inline Evaluation evaluate(const Problem& problem, const Network& network) {
    require_feasible(problem, network);
    const auto n = problem.stop_count();
    std::vector<std::vector<std::size_t>> stop_lines(n);
    for (std::size_t k = 0; k < network.size(); ++k)
        for (auto stop : network[k]) stop_lines[stop].push_back(k);

    // One graph node for each (stop, line) occurrence.
    std::vector<std::vector<std::size_t>> node(n, std::vector<std::size_t>(network.size(), n * network.size()));
    std::size_t node_count = 0;
    for (std::size_t k = 0; k < network.size(); ++k)
        for (auto stop : network[k]) node[stop][k] = node_count++;
    struct Edge { std::size_t to; double cost; };
    std::vector<std::vector<Edge>> graph(node_count);
    for (std::size_t k = 0; k < network.size(); ++k) {
        const auto& route = network[k];
        for (std::size_t r = 1; r < route.size(); ++r) {
            auto a = route[r - 1], b = route[r];
            graph[node[a][k]].push_back({node[b][k], problem.travel_time[a][b]});
            graph[node[b][k]].push_back({node[a][k], problem.travel_time[b][a]});
        }
    }
    for (std::size_t stop = 0; stop < n; ++stop)
        for (auto from : stop_lines[stop]) for (auto to : stop_lines[stop])
            if (from != to) graph[node[stop][from]].push_back({node[stop][to], problem.transfer_penalty});

    Evaluation result;
    result.network_length = network_length(problem, network);
    result.journey_cost.assign(n, std::vector<double>(n, infinity));
    double served = 0.0;
    result.passenger_cost = 0.0;
    for (std::size_t origin = 0; origin < n; ++origin) {
        if (stop_lines[origin].empty()) continue;
        std::vector<double> distance(node_count, infinity);
        using Entry = std::pair<double, std::size_t>;
        std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> queue;
        for (auto k : stop_lines[origin]) {
            auto v = node[origin][k];
            distance[v] = 0.0;
            queue.push({0.0, v});
        }
        while (!queue.empty()) {
            auto [cost, u] = queue.top(); queue.pop();
            if (cost != distance[u]) continue;
            for (const auto& edge : graph[u]) if (cost + edge.cost < distance[edge.to]) {
                distance[edge.to] = cost + edge.cost;
                queue.push({distance[edge.to], edge.to});
            }
        }
        for (std::size_t destination = 0; destination < n; ++destination) {
            for (auto k : stop_lines[destination])
                result.journey_cost[origin][destination] = std::min(result.journey_cost[origin][destination], distance[node[destination][k]]);
            const double d = problem.demand[origin][destination];
            if (d == 0.0) continue;
            if (std::isinf(result.journey_cost[origin][destination])) {
                result.unserved_demand += d;
            } else {
                served += d;
                result.passenger_cost += d * result.journey_cost[origin][destination];
            }
        }
    }
    result.unserved_demand = std::max(0.0, 1.0 - served);
    if (result.unserved_demand > 1e-12) result.passenger_cost = infinity;
    return result;
}

} // namespace tndp
