from __future__ import annotations

from typing import Any

from .types import MatchedEdge, MatchedPoint, RoadMatchedTrajectory, Trajectory, TrajectoryPoint


def parse_osrm_match(
    trip_id: str | int,
    trajectory: Trajectory,
    response: dict[str, Any],
) -> RoadMatchedTrajectory:
    code = response.get("code")
    if code != "Ok":
        return RoadMatchedTrajectory(
            trip_id=trip_id,
            engine="osrm",
            match_status="failed",
            matched_points=[],
            matched_edges=[],
            error_message=response.get("message") or f"OSRM returned {code}",
        )

    tracepoints = response.get("tracepoints") or []
    matched_points = []
    for index, raw_point in enumerate(trajectory.points):
        tracepoint = tracepoints[index] if index < len(tracepoints) else None
        location = tracepoint.get("location") if tracepoint else None
        matched_points.append(
            MatchedPoint(
                trip_id=trip_id,
                seq_no=raw_point.seq_no if raw_point.seq_no is not None else index,
                raw_point=raw_point,
                matched_edge_id=_osrm_trace_edge_id(tracepoint),
                matched_lon=location[0] if location else None,
                matched_lat=location[1] if location else None,
                is_outlier=tracepoint is None,
                confidence=tracepoint.get("confidence") if tracepoint else None,
            )
        )

    matched_edges = []
    edge_seq = 0
    matched_length_m = 0.0
    matched_time_s = 0.0
    for matching in response.get("matchings") or []:
        matched_length_m += float(matching.get("distance") or 0.0)
        matched_time_s += float(matching.get("duration") or 0.0)
        for leg in matching.get("legs") or []:
            annotation = leg.get("annotation") or {}
            nodes = annotation.get("nodes") or []
            distances = annotation.get("distance") or []
            durations = annotation.get("duration") or []
            for index in range(max(0, len(nodes) - 1)):
                edge_seq += 1
                matched_edges.append(
                    MatchedEdge(
                        trip_id=trip_id,
                        seq_no=edge_seq,
                        edge_id=f"{nodes[index]}-{nodes[index + 1]}",
                        length_m=distances[index] if index < len(distances) else None,
                        travel_time_s=durations[index] if index < len(durations) else None,
                    )
                )

    return RoadMatchedTrajectory(
        trip_id=trip_id,
        engine="osrm",
        match_status="matched",
        matched_points=matched_points,
        matched_edges=matched_edges,
        matched_length_m=matched_length_m,
        matched_time_s=matched_time_s,
        sub_trace_count=len(response.get("matchings") or []),
    )


def parse_valhalla_trace_attributes(
    trip_id: str | int,
    trajectory: Trajectory,
    response: dict[str, Any],
) -> RoadMatchedTrajectory:
    matched = response.get("matched_points") or response.get("matched") or []
    edges = response.get("edges") or []

    matched_points = []
    for index, raw_point in enumerate(trajectory.points):
        item = matched[index] if index < len(matched) else {}
        point = item.get("point") or {}
        edge_index = item.get("edge_index")
        edge = edges[edge_index] if isinstance(edge_index, int) and edge_index < len(edges) else {}
        matched_points.append(
            MatchedPoint(
                trip_id=trip_id,
                seq_no=raw_point.seq_no if raw_point.seq_no is not None else index,
                raw_point=raw_point,
                matched_edge_id=edge.get("id") or edge_index,
                matched_lat=point.get("lat"),
                matched_lon=point.get("lon"),
                fraction_on_edge=item.get("distance_along_edge"),
                is_outlier=not bool(item),
            )
        )

    matched_edges = []
    for index, edge in enumerate(edges, start=1):
        edge_id = edge.get("id") or index
        matched_edges.append(
            MatchedEdge(
                trip_id=trip_id,
                seq_no=index,
                edge_id=edge_id,
                length_m=edge.get("length"),
            )
        )

    return RoadMatchedTrajectory(
        trip_id=trip_id,
        engine="valhalla",
        match_status="matched" if matched_edges or matched_points else "failed",
        matched_points=matched_points,
        matched_edges=matched_edges,
        matched_length_m=sum(float(edge.length_m or 0.0) for edge in matched_edges),
        sub_trace_count=1,
    )


def _osrm_trace_edge_id(tracepoint: dict[str, Any] | None) -> str | int | None:
    if not tracepoint:
        return None
    waypoint_index = tracepoint.get("waypoint_index")
    matchings_index = tracepoint.get("matchings_index")
    if waypoint_index is None and matchings_index is None:
        return None
    return f"matching:{matchings_index}:waypoint:{waypoint_index}"
