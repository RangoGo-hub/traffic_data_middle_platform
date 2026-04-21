from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .geometry import haversine_m
from .types import Trajectory, TrajectoryPoint


@dataclass(frozen=True)
class PreprocessOptions:
    min_points: int = 2
    max_speed_mps: float = 60.0
    max_time_gap_s: int = 300
    max_jump_distance_m: float = 2000.0

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> "PreprocessOptions":
        data = data or {}
        return cls(
            min_points=int(data.get("min_points", 2)),
            max_speed_mps=float(data.get("max_speed_mps", 60.0)),
            max_time_gap_s=int(data.get("max_time_gap_s", 300)),
            max_jump_distance_m=float(data.get("max_jump_distance_m", 2000.0)),
        )


def preprocess_trajectories(
    trajectories: list[Trajectory],
    options: PreprocessOptions | None = None,
) -> dict[str, Any]:
    options = options or PreprocessOptions()
    all_segments = []
    reports = []

    for trajectory in trajectories:
        segments, report = preprocess_trajectory(trajectory, options)
        all_segments.extend(segments)
        reports.append(report)

    return {
        "options": {
            "min_points": options.min_points,
            "max_speed_mps": options.max_speed_mps,
            "max_time_gap_s": options.max_time_gap_s,
            "max_jump_distance_m": options.max_jump_distance_m,
        },
        "segments": [
            {
                "trip_id": segment.trip_id,
                "metadata": segment.metadata,
                "points": [point.to_dict() for point in segment.points],
            }
            for segment in all_segments
        ],
        "reports": reports,
    }


def preprocess_trajectory(
    trajectory: Trajectory,
    options: PreprocessOptions,
) -> tuple[list[Trajectory], dict[str, Any]]:
    sorted_points = _sort_points(trajectory.points)
    cleaned_points, dropped = _clean_points(sorted_points, options)
    raw_segments = _split_points(cleaned_points, options)

    segments = []
    for index, points in enumerate(raw_segments, start=1):
        if len(points) < options.min_points:
            dropped["short_segments"] += 1
            continue
        segments.append(
            Trajectory(
                trip_id=f"{trajectory.trip_id}:{index}",
                points=points,
                metadata={
                    **trajectory.metadata,
                    "parent_trip_id": trajectory.trip_id,
                    "segment_index": index,
                },
            )
        )

    report = {
        "trip_id": trajectory.trip_id,
        "input_points": len(trajectory.points),
        "cleaned_points": len(cleaned_points),
        "segments": len(segments),
        "dropped": dropped,
    }
    return segments, report


def _sort_points(points: list[TrajectoryPoint]) -> list[TrajectoryPoint]:
    if all(point.tms is not None for point in points):
        return sorted(points, key=lambda point: point.tms)
    return list(points)


def _clean_points(
    points: list[TrajectoryPoint],
    options: PreprocessOptions,
) -> tuple[list[TrajectoryPoint], dict[str, int]]:
    cleaned = []
    seen = set()
    dropped = {
        "invalid_coord": 0,
        "duplicate": 0,
        "speed_outlier": 0,
        "short_segments": 0,
    }

    previous: TrajectoryPoint | None = None
    for index, point in enumerate(points):
        if not _is_valid_coordinate(point):
            dropped["invalid_coord"] += 1
            continue

        point = _with_seq_no(point, index)
        key = (round(point.lat, 7), round(point.lon, 7), point.tms)
        if key in seen:
            dropped["duplicate"] += 1
            continue

        if previous and _is_speed_outlier(previous, point, options.max_speed_mps):
            dropped["speed_outlier"] += 1
            continue

        cleaned.append(point)
        seen.add(key)
        previous = point

    return cleaned, dropped


def _with_seq_no(point: TrajectoryPoint, fallback: int) -> TrajectoryPoint:
    if point.seq_no is not None:
        return point
    return TrajectoryPoint(
        lat=point.lat,
        lon=point.lon,
        seq_no=fallback,
        tms=point.tms,
        speed=point.speed,
        point_id=point.point_id,
    )


def _is_valid_coordinate(point: TrajectoryPoint) -> bool:
    return -90.0 <= point.lat <= 90.0 and -180.0 <= point.lon <= 180.0


def _is_speed_outlier(
    previous: TrajectoryPoint,
    current: TrajectoryPoint,
    max_speed_mps: float,
) -> bool:
    if previous.tms is None or current.tms is None:
        return False
    delta_t = current.tms - previous.tms
    if delta_t <= 0:
        return False
    return haversine_m(previous, current) / delta_t > max_speed_mps


def _split_points(
    points: list[TrajectoryPoint],
    options: PreprocessOptions,
) -> list[list[TrajectoryPoint]]:
    if not points:
        return []

    segments = [[points[0]]]
    for previous, current in zip(points, points[1:]):
        should_split = False
        if previous.tms is not None and current.tms is not None:
            should_split = current.tms - previous.tms > options.max_time_gap_s
        if haversine_m(previous, current) > options.max_jump_distance_m:
            should_split = True

        if should_split:
            segments.append([current])
        else:
            segments[-1].append(current)

    return segments
