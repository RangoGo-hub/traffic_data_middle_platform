from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .geometry import bearing_degrees, compact_grid_sequence, simplify_rdp, trajectory_length_m
from .types import MatchedTrajectory, Trajectory, TrajectoryPoint


@dataclass(frozen=True)
class MapMatchingOptions:
    simplify_epsilon_meters: float = 30.0
    bucket_size_meters: float = 100.0
    cluster_distance_threshold: float = 0.35
    min_cluster_size: int = 2

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> "MapMatchingOptions":
        data = data or {}
        return cls(
            simplify_epsilon_meters=float(data.get("simplify_epsilon_meters", 30.0)),
            bucket_size_meters=float(data.get("bucket_size_meters", 100.0)),
            cluster_distance_threshold=float(data.get("cluster_distance_threshold", 0.35)),
            min_cluster_size=int(data.get("min_cluster_size", 2)),
        )


def run_simplified_map_matching(
    trajectories: list[Trajectory],
    options: MapMatchingOptions | None = None,
) -> dict[str, Any]:
    """
    Run the simplified map-matching preparation pipeline described in map_matching.md.

    This is not road-network matching yet. It produces simplified trajectories, grid
    sequences, numerical embeddings, basic clusters, and cluster-level patterns.
    """

    options = options or MapMatchingOptions()
    matched = [_prepare_trajectory(trajectory, options) for trajectory in trajectories]
    clustered = _assign_clusters(matched, options)

    return {
        "algorithm": "simplified_geometry_grid_clustering",
        "options": {
            "simplify_epsilon_meters": options.simplify_epsilon_meters,
            "bucket_size_meters": options.bucket_size_meters,
            "cluster_distance_threshold": options.cluster_distance_threshold,
            "min_cluster_size": options.min_cluster_size,
        },
        "trajectories": [trajectory.to_dict() for trajectory in clustered],
        "patterns": _extract_patterns(clustered),
    }


def _prepare_trajectory(
    trajectory: Trajectory,
    options: MapMatchingOptions,
) -> MatchedTrajectory:
    _validate_trajectory(trajectory)
    points = _sort_points_by_time_when_available(trajectory.points)
    simplified_points = simplify_rdp(points, options.simplify_epsilon_meters)
    grid_sequence = compact_grid_sequence(simplified_points, options.bucket_size_meters)
    embedding = _build_embedding(points, simplified_points, grid_sequence)

    return MatchedTrajectory(
        trip_id=trajectory.trip_id,
        point_count=len(points),
        simplified_points=simplified_points,
        grid_sequence=grid_sequence,
        embedding=embedding,
    )


def _validate_trajectory(trajectory: Trajectory) -> None:
    if trajectory.trip_id is None:
        raise ValueError("trajectory.trip_id is required")
    if len(trajectory.points) < 2:
        raise ValueError(f"trajectory {trajectory.trip_id} must contain at least 2 points")


def _sort_points_by_time_when_available(points: list[TrajectoryPoint]) -> list[TrajectoryPoint]:
    if all(point.tms is not None for point in points):
        return sorted(points, key=lambda point: point.tms)
    return list(points)


def _build_embedding(
    points: list[TrajectoryPoint],
    simplified_points: list[TrajectoryPoint],
    grid_sequence: list[str],
) -> list[float]:
    start = points[0]
    end = points[-1]
    min_lat = min(point.lat for point in points)
    max_lat = max(point.lat for point in points)
    min_lon = min(point.lon for point in points)
    max_lon = max(point.lon for point in points)
    distance_km = trajectory_length_m(points) / 1000.0

    duration_minutes = 0.0
    if start.tms is not None and end.tms is not None and end.tms >= start.tms:
        duration_minutes = (end.tms - start.tms) / 60.0

    avg_speed = _average_speed(points)

    return [
        round(start.lat, 6),
        round(start.lon, 6),
        round(end.lat, 6),
        round(end.lon, 6),
        round(max_lat - min_lat, 6),
        round(max_lon - min_lon, 6),
        round(distance_km, 6),
        round(duration_minutes, 6),
        round(avg_speed, 6),
        float(len(points)),
        float(len(simplified_points)),
        float(len(grid_sequence)),
        round(bearing_degrees(start, end) / 360.0, 6),
    ]


def _average_speed(points: list[TrajectoryPoint]) -> float:
    speeds = [point.speed for point in points if point.speed is not None]
    if not speeds:
        return 0.0
    return sum(speeds) / len(speeds)


def _assign_clusters(
    trajectories: list[MatchedTrajectory],
    options: MapMatchingOptions,
) -> list[MatchedTrajectory]:
    if not trajectories:
        return []

    normalized = _normalize_embeddings([trajectory.embedding for trajectory in trajectories])
    visited: set[int] = set()
    cluster_id = 0
    assignments: dict[int, int | None] = {index: None for index in range(len(trajectories))}

    for index in range(len(trajectories)):
        if index in visited:
            continue

        neighbors = _neighbors(index, normalized, options.cluster_distance_threshold)
        visited.add(index)

        if len(neighbors) < options.min_cluster_size:
            assignments[index] = None
            continue

        cluster_id += 1
        queue = list(neighbors)
        for neighbor in neighbors:
            assignments[neighbor] = cluster_id

        while queue:
            current = queue.pop(0)
            if current not in visited:
                visited.add(current)
                current_neighbors = _neighbors(
                    current,
                    normalized,
                    options.cluster_distance_threshold,
                )
                if len(current_neighbors) >= options.min_cluster_size:
                    for candidate in current_neighbors:
                        if candidate not in queue:
                            queue.append(candidate)

            if assignments[current] is None:
                assignments[current] = cluster_id

    return [
        MatchedTrajectory(
            trip_id=trajectory.trip_id,
            point_count=trajectory.point_count,
            simplified_points=trajectory.simplified_points,
            grid_sequence=trajectory.grid_sequence,
            embedding=trajectory.embedding,
            cluster_id=assignments[index],
        )
        for index, trajectory in enumerate(trajectories)
    ]


def _normalize_embeddings(embeddings: list[list[float]]) -> list[list[float]]:
    columns = list(zip(*embeddings))
    mins = [min(column) for column in columns]
    maxes = [max(column) for column in columns]

    normalized: list[list[float]] = []
    for embedding in embeddings:
        row = []
        for index, value in enumerate(embedding):
            span = maxes[index] - mins[index]
            row.append(0.0 if span == 0 else (value - mins[index]) / span)
        normalized.append(row)
    return normalized


def _neighbors(index: int, embeddings: list[list[float]], threshold: float) -> list[int]:
    return [
        candidate
        for candidate in range(len(embeddings))
        if _embedding_distance(embeddings[index], embeddings[candidate]) <= threshold
    ]


def _embedding_distance(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return math.inf
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right)) / len(left))


def _extract_patterns(trajectories: list[MatchedTrajectory]) -> list[dict[str, Any]]:
    clusters: dict[int, list[MatchedTrajectory]] = {}
    for trajectory in trajectories:
        if trajectory.cluster_id is None:
            continue
        clusters.setdefault(trajectory.cluster_id, []).append(trajectory)

    patterns = []
    for cluster_id, members in sorted(clusters.items()):
        representative = min(members, key=lambda trajectory: len(trajectory.grid_sequence))
        patterns.append(
            {
                "cluster_id": cluster_id,
                "trajectory_count": len(members),
                "trip_ids": [member.trip_id for member in members],
                "representative_trip_id": representative.trip_id,
                "representative_grid_sequence": representative.grid_sequence,
            }
        )
    return patterns
