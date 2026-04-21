from __future__ import annotations

from typing import Any

from .types import RoadMatchedTrajectory


def evaluate_matches(results: list[RoadMatchedTrajectory]) -> dict[str, Any]:
    total_trips = len(results)
    matched_trips = sum(1 for result in results if result.match_status == "matched")
    total_points = sum(len(result.matched_points) for result in results)
    retained_points = sum(
        1
        for result in results
        for point in result.matched_points
        if not point.is_outlier
    )
    distances = [
        point.distance_to_edge_m
        for result in results
        for point in result.matched_points
        if point.distance_to_edge_m is not None
    ]
    split_results = [result for result in results if result.sub_trace_count > 1]

    return {
        "trip_match_rate": matched_trips / total_trips if total_trips else 0.0,
        "point_retention_rate": retained_points / total_points if total_points else 0.0,
        "avg_distance_to_edge_m": sum(distances) / len(distances) if distances else None,
        "split_rate": len(split_results) / total_trips if total_trips else 0.0,
        "matched_trips": matched_trips,
        "total_trips": total_trips,
        "retained_points": retained_points,
        "total_points": total_points,
    }
