from __future__ import annotations

import math

from .types import TrajectoryPoint

EARTH_RADIUS_M = 6_371_000.0
METERS_PER_DEGREE_LAT = 111_320.0


def haversine_m(a: TrajectoryPoint, b: TrajectoryPoint) -> float:
    lat1 = math.radians(a.lat)
    lat2 = math.radians(b.lat)
    dlat = lat2 - lat1
    dlon = math.radians(b.lon - a.lon)

    sin_dlat = math.sin(dlat / 2.0)
    sin_dlon = math.sin(dlon / 2.0)
    h = sin_dlat * sin_dlat + math.cos(lat1) * math.cos(lat2) * sin_dlon * sin_dlon
    return 2.0 * EARTH_RADIUS_M * math.asin(math.sqrt(h))


def trajectory_length_m(points: list[TrajectoryPoint]) -> float:
    if len(points) < 2:
        return 0.0
    return sum(haversine_m(a, b) for a, b in zip(points, points[1:]))


def bearing_degrees(a: TrajectoryPoint, b: TrajectoryPoint) -> float:
    lat1 = math.radians(a.lat)
    lat2 = math.radians(b.lat)
    dlon = math.radians(b.lon - a.lon)
    y = math.sin(dlon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(dlon)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def point_to_segment_distance_m(
    point: TrajectoryPoint,
    start: TrajectoryPoint,
    end: TrajectoryPoint,
) -> float:
    if start.lat == end.lat and start.lon == end.lon:
        return haversine_m(point, start)

    ref_lat = math.radians((start.lat + end.lat + point.lat) / 3.0)
    meters_per_degree_lon = METERS_PER_DEGREE_LAT * max(math.cos(ref_lat), 0.000001)

    px = point.lon * meters_per_degree_lon
    py = point.lat * METERS_PER_DEGREE_LAT
    sx = start.lon * meters_per_degree_lon
    sy = start.lat * METERS_PER_DEGREE_LAT
    ex = end.lon * meters_per_degree_lon
    ey = end.lat * METERS_PER_DEGREE_LAT

    dx = ex - sx
    dy = ey - sy
    if dx == 0 and dy == 0:
        return math.hypot(px - sx, py - sy)

    t = ((px - sx) * dx + (py - sy) * dy) / (dx * dx + dy * dy)
    t = max(0.0, min(1.0, t))
    nearest_x = sx + t * dx
    nearest_y = sy + t * dy
    return math.hypot(px - nearest_x, py - nearest_y)


def simplify_rdp(points: list[TrajectoryPoint], epsilon_meters: float) -> list[TrajectoryPoint]:
    if len(points) <= 2 or epsilon_meters <= 0:
        return list(points)

    max_distance = -1.0
    split_index = 0
    start = points[0]
    end = points[-1]

    for index in range(1, len(points) - 1):
        distance = point_to_segment_distance_m(points[index], start, end)
        if distance > max_distance:
            max_distance = distance
            split_index = index

    if max_distance > epsilon_meters:
        left = simplify_rdp(points[: split_index + 1], epsilon_meters)
        right = simplify_rdp(points[split_index:], epsilon_meters)
        return left[:-1] + right

    return [start, end]


def grid_cell_id(point: TrajectoryPoint, bucket_size_meters: float) -> str:
    if bucket_size_meters <= 0:
        raise ValueError("bucket_size_meters must be greater than 0")

    lat_bucket_size = bucket_size_meters / METERS_PER_DEGREE_LAT
    lon_bucket_size = bucket_size_meters / (
        METERS_PER_DEGREE_LAT * max(math.cos(math.radians(point.lat)), 0.000001)
    )

    lat_bucket = math.floor(point.lat / lat_bucket_size)
    lon_bucket = math.floor(point.lon / lon_bucket_size)
    return f"{lat_bucket}:{lon_bucket}"


def compact_grid_sequence(points: list[TrajectoryPoint], bucket_size_meters: float) -> list[str]:
    sequence: list[str] = []
    previous: str | None = None
    for point in points:
        cell_id = grid_cell_id(point, bucket_size_meters)
        if cell_id != previous:
            sequence.append(cell_id)
            previous = cell_id
    return sequence
