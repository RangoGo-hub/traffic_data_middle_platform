from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TrajectoryPoint:
    lat: float
    lon: float
    seq_no: int | None = None
    tms: int | None = None
    speed: float | None = None
    point_id: str | int | None = None

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> "TrajectoryPoint":
        return cls(
            lat=float(data["lat"]),
            lon=float(data["lon"]),
            seq_no=int(data["seq_no"]) if data.get("seq_no") is not None else None,
            tms=int(data["tms"]) if data.get("tms") is not None else None,
            speed=float(data["speed"]) if data.get("speed") is not None else None,
            point_id=data.get("point_id") or data.get("id"),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "lat": self.lat,
            "lon": self.lon,
            "seq_no": self.seq_no,
            "tms": self.tms,
            "speed": self.speed,
            "point_id": self.point_id,
        }


@dataclass(frozen=True)
class Trajectory:
    trip_id: str | int
    points: list[TrajectoryPoint]
    metadata: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_mapping(cls, data: dict[str, Any]) -> "Trajectory":
        points = [TrajectoryPoint.from_mapping(point) for point in data.get("points", [])]
        return cls(
            trip_id=data.get("trip_id") or data.get("id"),
            points=points,
            metadata=dict(data.get("metadata") or {}),
        )


@dataclass(frozen=True)
class MatchedTrajectory:
    trip_id: str | int
    point_count: int
    simplified_points: list[TrajectoryPoint]
    grid_sequence: list[str]
    embedding: list[float]
    cluster_id: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trip_id": self.trip_id,
            "point_count": self.point_count,
            "simplified_points": [point.to_dict() for point in self.simplified_points],
            "grid_sequence": self.grid_sequence,
            "embedding": self.embedding,
            "cluster_id": self.cluster_id,
        }


@dataclass(frozen=True)
class MatchedPoint:
    trip_id: str | int
    seq_no: int
    raw_point: TrajectoryPoint
    matched_edge_id: str | int | None = None
    matched_lat: float | None = None
    matched_lon: float | None = None
    distance_to_edge_m: float | None = None
    fraction_on_edge: float | None = None
    is_outlier: bool = False
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trip_id": self.trip_id,
            "seq_no": self.seq_no,
            "raw_point": self.raw_point.to_dict(),
            "matched_edge_id": self.matched_edge_id,
            "matched_geom": (
                {"lat": self.matched_lat, "lon": self.matched_lon}
                if self.matched_lat is not None and self.matched_lon is not None
                else None
            ),
            "distance_to_edge_m": self.distance_to_edge_m,
            "fraction_on_edge": self.fraction_on_edge,
            "is_outlier": self.is_outlier,
            "confidence": self.confidence,
        }


@dataclass(frozen=True)
class MatchedEdge:
    trip_id: str | int
    seq_no: int
    edge_id: str | int
    enter_time: int | None = None
    leave_time: int | None = None
    length_m: float | None = None
    travel_time_s: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trip_id": self.trip_id,
            "seq_no": self.seq_no,
            "edge_id": self.edge_id,
            "enter_time": self.enter_time,
            "leave_time": self.leave_time,
            "length_m": self.length_m,
            "travel_time_s": self.travel_time_s,
        }


@dataclass(frozen=True)
class RoadMatchedTrajectory:
    trip_id: str | int
    engine: str
    match_status: str
    matched_points: list[MatchedPoint]
    matched_edges: list[MatchedEdge]
    matched_length_m: float = 0.0
    matched_time_s: float | None = None
    sub_trace_count: int = 1
    error_message: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "trip_id": self.trip_id,
            "engine": self.engine,
            "match_status": self.match_status,
            "edge_sequence": [edge.edge_id for edge in self.matched_edges],
            "matched_length_m": self.matched_length_m,
            "matched_time_s": self.matched_time_s,
            "sub_trace_count": self.sub_trace_count,
            "matched_points": [point.to_dict() for point in self.matched_points],
            "matched_edges": [edge.to_dict() for edge in self.matched_edges],
            "error_message": self.error_message,
        }
