from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_TABLE_NAME_RE = re.compile(r"^[a-zA-Z_][\w]*(\.[a-zA-Z_][\w]*)?$")


@dataclass(frozen=True)
class CandidateSearchOptions:
    search_radius_m: float = 50.0
    max_candidates: int = 5
    points_table: str = "traffic.trajectory_points"
    edges_table: str = "traffic.road_edges"

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> "CandidateSearchOptions":
        data = data or {}
        return cls(
            search_radius_m=float(data.get("search_radius_m", 50.0)),
            max_candidates=int(data.get("max_candidates", 5)),
            points_table=str(data.get("points_table", "traffic.trajectory_points")),
            edges_table=str(data.get("edges_table", "traffic.road_edges")),
        )


def build_candidate_sql(options: CandidateSearchOptions | None = None) -> str:
    """
    Build PostGIS candidate road-edge recall SQL for one trip.

    Parameters expected by the returned SQL:
    1. trip_id
    2. search radius in meters
    3. max candidate count per point
    """

    options = options or CandidateSearchOptions()
    _validate_table_name(options.points_table)
    _validate_table_name(options.edges_table)

    return f"""
        WITH ranked_candidates AS (
            SELECT
                p.trip_id,
                ROW_NUMBER() OVER (PARTITION BY p.trip_id ORDER BY p.tms) - 1 AS seq_no,
                e.edge_id,
                ST_Distance(p.geom::geography, e.geom::geography) AS distance_m,
                ST_LineLocatePoint(e.geom, p.geom) AS fraction_on_edge,
                ROW_NUMBER() OVER (
                    PARTITION BY p.trip_id, p.tms
                    ORDER BY ST_Distance(p.geom::geography, e.geom::geography)
                ) AS candidate_rank
            FROM {options.points_table} p
            JOIN {options.edges_table} e
              ON ST_DWithin(p.geom::geography, e.geom::geography, %s)
            WHERE p.trip_id = %s
        )
        SELECT
            trip_id,
            seq_no,
            edge_id,
            distance_m,
            fraction_on_edge,
            candidate_rank
        FROM ranked_candidates
        WHERE candidate_rank <= %s
        ORDER BY seq_no, candidate_rank
    """


def fetch_candidates(
    conn: Any,
    trip_id: str | int,
    options: CandidateSearchOptions | None = None,
) -> list[dict[str, Any]]:
    options = options or CandidateSearchOptions()
    sql = build_candidate_sql(options)
    with conn.cursor() as cur:
        cur.execute(sql, (options.search_radius_m, trip_id, options.max_candidates))
        rows = cur.fetchall()

    return [
        {
            "trip_id": row[0],
            "seq_no": row[1],
            "edge_id": row[2],
            "distance_m": float(row[3]) if row[3] is not None else None,
            "fraction_on_edge": float(row[4]) if row[4] is not None else None,
            "candidate_rank": row[5],
        }
        for row in rows
    ]


def _validate_table_name(table_name: str) -> None:
    if not _TABLE_NAME_RE.match(table_name):
        raise ValueError(f"Unsafe table name: {table_name}")
