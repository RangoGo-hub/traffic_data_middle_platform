from __future__ import annotations

from .types import RoadMatchedTrajectory


MATCHED_POINTS_INSERT_SQL = """
INSERT INTO traffic.trip_matched_points
(trip_id, seq_no, edge_id, distance_to_edge_m, fraction_on_edge, is_outlier, confidence)
VALUES %s
"""

MATCHED_EDGES_INSERT_SQL = """
INSERT INTO traffic.trip_matched_edges
(trip_id, seq_no, edge_id, enter_time, leave_time, length_m, travel_time_s)
VALUES %s
"""


def build_matched_point_rows(result: RoadMatchedTrajectory) -> list[tuple]:
    return [
        (
            point.trip_id,
            point.seq_no,
            point.matched_edge_id,
            point.distance_to_edge_m,
            point.fraction_on_edge,
            point.is_outlier,
            point.confidence,
        )
        for point in result.matched_points
    ]


def build_matched_edge_rows(result: RoadMatchedTrajectory) -> list[tuple]:
    return [
        (
            edge.trip_id,
            edge.seq_no,
            edge.edge_id,
            edge.enter_time,
            edge.leave_time,
            edge.length_m,
            edge.travel_time_s,
        )
        for edge in result.matched_edges
    ]
