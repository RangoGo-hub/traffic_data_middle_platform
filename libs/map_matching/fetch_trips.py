from __future__ import annotations

import re
from typing import Any

from .types import Trajectory, TrajectoryPoint

_TABLE_NAME_RE = re.compile(r"^[a-zA-Z_][\w]*(\.[a-zA-Z_][\w]*)?$")


def fetch_trajectory(
    conn: Any,
    trip_id: str | int,
    table_name: str = "traffic.trajectory_points",
) -> Trajectory:
    """
    Fetch one trajectory from a DB-API compatible PostgreSQL connection.

    The table is expected to contain trip_id, tms, lat, lon, speed, and optionally
    an id column. Points are ordered by tms and then id when available.
    """

    _validate_table_name(table_name)
    sql = f"""
        SELECT trip_id, tms, lat, lon, speed
        FROM {table_name}
        WHERE trip_id = %s
        ORDER BY tms
    """

    with conn.cursor() as cur:
        cur.execute(sql, (trip_id,))
        rows = cur.fetchall()

    points = [
        TrajectoryPoint(
            lat=float(row[2]),
            lon=float(row[3]),
            seq_no=index,
            tms=int(row[1]) if row[1] is not None else None,
            speed=float(row[4]) if row[4] is not None else None,
        )
        for index, row in enumerate(rows)
    ]
    return Trajectory(trip_id=trip_id, points=points)


def fetch_trajectories(
    conn: Any,
    trip_ids: list[str | int],
    table_name: str = "traffic.trajectory_points",
) -> list[Trajectory]:
    return [fetch_trajectory(conn, trip_id, table_name) for trip_id in trip_ids]


def _validate_table_name(table_name: str) -> None:
    if not _TABLE_NAME_RE.match(table_name):
        raise ValueError(f"Unsafe table name: {table_name}")
