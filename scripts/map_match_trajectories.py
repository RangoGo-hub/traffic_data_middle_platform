#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import math
import os
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg2
from psycopg2.extras import execute_values


BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class DbConfig:
    host: str
    port: int
    dbname: str
    user: str
    password: str

    @classmethod
    def from_env(cls) -> "DbConfig":
        load_dotenv(BASE_DIR / ".env")
        return cls(
            host=os.getenv("DB_HOST", "127.0.0.1"),
            port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "traffic_db"),
            user=os.getenv("DB_USER", "rango"),
            password=os.getenv("DB_PASSWORD", "123456"),
        )


@dataclass(frozen=True)
class MatchOptions:
    schema: str = "traffic"
    trip_limit: int = 100
    min_points: int = 10
    max_points: int = 300
    search_radius_m: float = 60.0
    max_candidates: int = 5
    gps_sigma_m: float = 20.0
    transition_scale_m: float = 120.0
    transition_weight: float = 0.7
    outlier_distance_m: float = 80.0
    truncate_results: bool = False


@dataclass(frozen=True)
class Candidate:
    point_id: int
    trip_id: int
    seq_no: int
    tms: int | None
    lat: float
    lon: float
    edge_id: str
    source: int | None
    target: int | None
    edge_length_m: float | None
    distance_m: float
    fraction: float
    matched_lon: float
    matched_lat: float


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def connect_db(config: DbConfig):
    return psycopg2.connect(
        host=config.host,
        port=config.port,
        dbname=config.dbname,
        user=config.user,
        password=config.password,
    )


def ensure_result_tables(conn, schema: str) -> None:
    validate_identifier(schema)
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
        cur.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {schema}.trip_matched_points (
                id BIGSERIAL PRIMARY KEY,
                trip_id BIGINT NOT NULL,
                trajectory_point_id BIGINT,
                seq_no INTEGER NOT NULL,
                edge_id TEXT,
                distance_to_edge_m DOUBLE PRECISION,
                fraction_on_edge DOUBLE PRECISION,
                matched_geom geometry(Point, 4326),
                confidence DOUBLE PRECISION,
                is_outlier BOOLEAN NOT NULL DEFAULT FALSE,
                matched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (trip_id, seq_no)
            );
            """
        )
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {schema}.trip_matched_edges (
                id BIGSERIAL PRIMARY KEY,
                trip_id BIGINT NOT NULL,
                seq_no INTEGER NOT NULL,
                edge_id TEXT NOT NULL,
                enter_time BIGINT,
                leave_time BIGINT,
                travel_time_s DOUBLE PRECISION,
                length_m DOUBLE PRECISION,
                point_count INTEGER NOT NULL DEFAULT 0,
                matched_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                UNIQUE (trip_id, seq_no)
            );
            """
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS trip_matched_points_trip_idx "
            f"ON {schema}.trip_matched_points (trip_id);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS trip_matched_points_edge_idx "
            f"ON {schema}.trip_matched_points (edge_id);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS trip_matched_points_geom_gix "
            f"ON {schema}.trip_matched_points USING GIST (matched_geom);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS trip_matched_edges_trip_seq_idx "
            f"ON {schema}.trip_matched_edges (trip_id, seq_no);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS trip_matched_edges_edge_idx "
            f"ON {schema}.trip_matched_edges (edge_id);"
        )
        cur.execute(
            f"""
            DO $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'trip_matched_points_trip_fk'
                      AND connamespace = '{schema}'::regnamespace
                ) THEN
                    ALTER TABLE {schema}.trip_matched_points
                    ADD CONSTRAINT trip_matched_points_trip_fk
                    FOREIGN KEY (trip_id)
                    REFERENCES {schema}.trajectories(trip_id)
                    ON DELETE CASCADE;
                END IF;

                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'trip_matched_points_point_fk'
                      AND connamespace = '{schema}'::regnamespace
                ) THEN
                    ALTER TABLE {schema}.trip_matched_points
                    ADD CONSTRAINT trip_matched_points_point_fk
                    FOREIGN KEY (trajectory_point_id)
                    REFERENCES {schema}.trajectory_points(id)
                    ON DELETE SET NULL;
                END IF;

                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'trip_matched_points_edge_fk'
                      AND connamespace = '{schema}'::regnamespace
                ) THEN
                    ALTER TABLE {schema}.trip_matched_points
                    ADD CONSTRAINT trip_matched_points_edge_fk
                    FOREIGN KEY (edge_id)
                    REFERENCES {schema}.road_edges(edge_id)
                    ON DELETE SET NULL;
                END IF;

                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'trip_matched_edges_trip_fk'
                      AND connamespace = '{schema}'::regnamespace
                ) THEN
                    ALTER TABLE {schema}.trip_matched_edges
                    ADD CONSTRAINT trip_matched_edges_trip_fk
                    FOREIGN KEY (trip_id)
                    REFERENCES {schema}.trajectories(trip_id)
                    ON DELETE CASCADE;
                END IF;

                IF NOT EXISTS (
                    SELECT 1 FROM pg_constraint
                    WHERE conname = 'trip_matched_edges_edge_fk'
                      AND connamespace = '{schema}'::regnamespace
                ) THEN
                    ALTER TABLE {schema}.trip_matched_edges
                    ADD CONSTRAINT trip_matched_edges_edge_fk
                    FOREIGN KEY (edge_id)
                    REFERENCES {schema}.road_edges(edge_id)
                    ON DELETE CASCADE;
                END IF;
            END $$;
            """
        )
    conn.commit()


def select_trip_ids(conn, options: MatchOptions) -> list[int]:
    with conn.cursor() as cur:
        cur.execute(
            f"""
            SELECT trip_id
            FROM {options.schema}.trajectories
            WHERE point_count >= %s
              AND point_count <= %s
            ORDER BY trip_id
            LIMIT %s
            """,
            (options.min_points, options.max_points, options.trip_limit),
        )
        return [int(row[0]) for row in cur.fetchall()]


def fetch_candidates_for_trip(
    conn,
    trip_id: int,
    options: MatchOptions,
) -> tuple[list[dict[str, Any]], dict[int, list[Candidate]]]:
    radius_degrees = options.search_radius_m / 111_320.0
    with conn.cursor() as cur:
        cur.execute(
            f"""
            WITH ordered_points AS (
                SELECT
                    id,
                    trip_id,
                    ROW_NUMBER() OVER (ORDER BY tms, id) - 1 AS seq_no,
                    tms,
                    lat,
                    lon,
                    geom
                FROM {options.schema}.trajectory_points
                WHERE trip_id = %s
            )
            SELECT
                p.id,
                p.trip_id,
                p.seq_no,
                p.tms,
                p.lat,
                p.lon,
                c.edge_id,
                c.source,
                c.target,
                c.length_m,
                c.distance_m,
                c.fraction_on_edge,
                ST_X(c.matched_geom) AS matched_lon,
                ST_Y(c.matched_geom) AS matched_lat
            FROM ordered_points p
            LEFT JOIN LATERAL (
                SELECT
                    e.edge_id,
                    e.source,
                    e.target,
                    e.length_m,
                    ST_Distance(p.geom::geography, e.geom::geography) AS distance_m,
                    ST_LineLocatePoint(e.geom, p.geom) AS fraction_on_edge,
                    ST_LineInterpolatePoint(
                        e.geom,
                        ST_LineLocatePoint(e.geom, p.geom)
                    ) AS matched_geom
                FROM {options.schema}.road_edges e
                WHERE e.geom && ST_Expand(p.geom, %s)
                  AND ST_DWithin(p.geom::geography, e.geom::geography, %s)
                ORDER BY distance_m
                LIMIT %s
            ) c ON TRUE
            ORDER BY p.seq_no, c.distance_m NULLS LAST
            """,
            (trip_id, radius_degrees, options.search_radius_m, options.max_candidates),
        )
        rows = cur.fetchall()

    points: list[dict[str, Any]] = []
    points_seen: set[int] = set()
    candidates_by_seq: dict[int, list[Candidate]] = defaultdict(list)
    for row in rows:
        point_id = int(row[0])
        seq_no = int(row[2])
        if point_id not in points_seen:
            points_seen.add(point_id)
            points.append(
                {
                    "point_id": point_id,
                    "trip_id": int(row[1]),
                    "seq_no": seq_no,
                    "tms": int(row[3]) if row[3] is not None else None,
                    "lat": float(row[4]),
                    "lon": float(row[5]),
                }
            )
        if row[6] is None:
            continue
        candidates_by_seq[seq_no].append(
            Candidate(
                point_id=point_id,
                trip_id=int(row[1]),
                seq_no=seq_no,
                tms=int(row[3]) if row[3] is not None else None,
                lat=float(row[4]),
                lon=float(row[5]),
                edge_id=str(row[6]),
                source=int(row[7]) if row[7] is not None else None,
                target=int(row[8]) if row[8] is not None else None,
                edge_length_m=float(row[9]) if row[9] is not None else None,
                distance_m=float(row[10]),
                fraction=float(row[11]),
                matched_lon=float(row[12]),
                matched_lat=float(row[13]),
            )
        )
    return points, candidates_by_seq


def match_trip(
    points: list[dict[str, Any]],
    candidates_by_seq: dict[int, list[Candidate]],
    options: MatchOptions,
) -> tuple[list[tuple], list[tuple], dict[str, int | float]]:
    selected = run_viterbi(points, candidates_by_seq, options)
    point_rows = build_point_rows(points, selected, options)
    edge_rows = build_edge_rows(selected)
    matched_points = sum(1 for candidate in selected.values() if candidate is not None)
    outliers = len(points) - sum(1 for row in point_rows if row[9] is False)
    return (
        point_rows,
        edge_rows,
        {
            "points": len(points),
            "matched_points": matched_points,
            "outliers": outliers,
            "matched_edges": len(edge_rows),
        },
    )


def run_viterbi(
    points: list[dict[str, Any]],
    candidates_by_seq: dict[int, list[Candidate]],
    options: MatchOptions,
) -> dict[int, Candidate | None]:
    selected: dict[int, Candidate | None] = {point["seq_no"]: None for point in points}
    segment_layers: list[tuple[int, list[Candidate]]] = []

    def flush_segment() -> None:
        if not segment_layers:
            return
        selected.update(run_viterbi_segment(segment_layers, options))
        segment_layers.clear()

    for point in points:
        seq_no = point["seq_no"]
        candidates = candidates_by_seq.get(seq_no, [])
        if not candidates:
            flush_segment()
            continue
        segment_layers.append((seq_no, candidates))

    flush_segment()
    return selected


def run_viterbi_segment(
    layers: list[tuple[int, list[Candidate]]],
    options: MatchOptions,
) -> dict[int, Candidate]:
    costs: dict[tuple[int, int], float] = {}
    parents: dict[tuple[int, int], int | None] = {}

    for layer_index, (seq_no, candidates) in enumerate(layers):
        if layer_index == 0:
            for index, candidate in enumerate(candidates):
                costs[(seq_no, index)] = emission_cost(candidate, options)
                parents[(seq_no, index)] = None
            continue

        prev_seq_no, prev_candidates = layers[layer_index - 1]
        for index, candidate in enumerate(candidates):
            best_parent = None
            best_cost = math.inf
            for prev_index, prev_candidate in enumerate(prev_candidates):
                prev_cost = costs[(prev_seq_no, prev_index)]
                total_cost = (
                    prev_cost
                    + emission_cost(candidate, options)
                    + options.transition_weight
                    * transition_cost(prev_candidate, candidate, options)
                )
                if total_cost < best_cost:
                    best_cost = total_cost
                    best_parent = prev_index
            costs[(seq_no, index)] = best_cost
            parents[(seq_no, index)] = best_parent

    selected: dict[int, Candidate] = {}
    seq_no, candidates = layers[-1]
    current_index: int | None = min(
        range(len(candidates)),
        key=lambda index: costs.get((seq_no, index), math.inf),
    )
    for layer_index in range(len(layers) - 1, -1, -1):
        current_seq_no, current_candidates = layers[layer_index]
        if current_index is None:
            break
        selected[current_seq_no] = current_candidates[current_index]
        current_index = parents.get((current_seq_no, current_index))
    return selected


def emission_cost(candidate: Candidate, options: MatchOptions) -> float:
    return candidate.distance_m / max(options.gps_sigma_m, 1.0)


def transition_cost(prev: Candidate, candidate: Candidate, options: MatchOptions) -> float:
    if prev.edge_id == candidate.edge_id:
        backward_penalty = 0.5 if candidate.fraction + 0.02 < prev.fraction else 0.0
        return backward_penalty

    prev_nodes = {prev.source, prev.target} - {None}
    current_nodes = {candidate.source, candidate.target} - {None}
    if prev.target is not None and prev.target == candidate.source:
        return 0.2
    if prev_nodes & current_nodes:
        return 0.6

    gap_m = haversine_m(
        prev.matched_lat,
        prev.matched_lon,
        candidate.matched_lat,
        candidate.matched_lon,
    )
    return min(5.0, gap_m / max(options.transition_scale_m, 1.0))


def build_point_rows(
    points: list[dict[str, Any]],
    selected: dict[int, Candidate | None],
    options: MatchOptions,
) -> list[tuple]:
    rows = []
    for point in points:
        candidate = selected.get(point["seq_no"])
        if candidate is None:
            rows.append(
                (
                    point["trip_id"],
                    point["point_id"],
                    point["seq_no"],
                    None,
                    None,
                    None,
                    None,
                    None,
                    0.0,
                    True,
                )
            )
            continue

        is_outlier = candidate.distance_m > options.outlier_distance_m
        confidence = math.exp(-candidate.distance_m / max(options.gps_sigma_m, 1.0))
        rows.append(
            (
                point["trip_id"],
                point["point_id"],
                point["seq_no"],
                candidate.edge_id,
                candidate.distance_m,
                candidate.fraction,
                candidate.matched_lon,
                candidate.matched_lat,
                confidence,
                is_outlier,
            )
        )
    return rows


def build_edge_rows(selected: dict[int, Candidate | None]) -> list[tuple]:
    edge_runs = []
    current: dict[str, Any] | None = None
    for seq_no in sorted(selected):
        candidate = selected[seq_no]
        if candidate is None:
            current = None
            continue
        if current and current["edge_id"] == candidate.edge_id:
            current["leave_time"] = candidate.tms
            current["point_count"] += 1
            continue
        current = {
            "trip_id": candidate.trip_id,
            "edge_id": candidate.edge_id,
            "enter_time": candidate.tms,
            "leave_time": candidate.tms,
            "length_m": candidate.edge_length_m,
            "point_count": 1,
        }
        edge_runs.append(current)

    rows = []
    for seq_no, run in enumerate(edge_runs):
        enter_time = run["enter_time"]
        leave_time = run["leave_time"]
        travel_time_s = (
            float(leave_time - enter_time)
            if enter_time is not None and leave_time is not None and leave_time >= enter_time
            else None
        )
        rows.append(
            (
                run["trip_id"],
                seq_no,
                run["edge_id"],
                enter_time,
                leave_time,
                travel_time_s,
                run["length_m"],
                run["point_count"],
            )
        )
    return rows


def write_results(
    conn,
    trip_ids: list[int],
    point_rows: list[tuple],
    edge_rows: list[tuple],
    schema: str,
) -> None:
    if not trip_ids:
        return
    with conn.cursor() as cur:
        cur.execute(
            f"DELETE FROM {schema}.trip_matched_points WHERE trip_id = ANY(%s)",
            (trip_ids,),
        )
        cur.execute(
            f"DELETE FROM {schema}.trip_matched_edges WHERE trip_id = ANY(%s)",
            (trip_ids,),
        )
        if point_rows:
            point_values = [
                (
                    trip_id,
                    trajectory_point_id,
                    seq_no,
                    edge_id,
                    distance_to_edge_m,
                    fraction_on_edge,
                    matched_lon,
                    matched_lat,
                    matched_lon,
                    matched_lat,
                    confidence,
                    is_outlier,
                )
                for (
                    trip_id,
                    trajectory_point_id,
                    seq_no,
                    edge_id,
                    distance_to_edge_m,
                    fraction_on_edge,
                    matched_lon,
                    matched_lat,
                    confidence,
                    is_outlier,
                ) in point_rows
            ]
            execute_values(
                cur,
                f"""
                INSERT INTO {schema}.trip_matched_points
                (trip_id, trajectory_point_id, seq_no, edge_id, distance_to_edge_m,
                 fraction_on_edge, matched_geom, confidence, is_outlier)
                VALUES %s
                ON CONFLICT (trip_id, seq_no) DO UPDATE SET
                    trajectory_point_id = EXCLUDED.trajectory_point_id,
                    edge_id = EXCLUDED.edge_id,
                    distance_to_edge_m = EXCLUDED.distance_to_edge_m,
                    fraction_on_edge = EXCLUDED.fraction_on_edge,
                    matched_geom = EXCLUDED.matched_geom,
                    confidence = EXCLUDED.confidence,
                    is_outlier = EXCLUDED.is_outlier,
                    matched_at = now()
                """,
                point_values,
                template="""
                (
                    %s, %s, %s, %s, %s, %s,
                    CASE
                        WHEN %s IS NULL OR %s IS NULL THEN NULL
                        ELSE ST_SetSRID(ST_MakePoint(%s, %s), 4326)
                    END,
                    %s, %s
                )
                """,
                page_size=5_000,
            )
        if edge_rows:
            execute_values(
                cur,
                f"""
                INSERT INTO {schema}.trip_matched_edges
                (trip_id, seq_no, edge_id, enter_time, leave_time, travel_time_s,
                 length_m, point_count)
                VALUES %s
                ON CONFLICT (trip_id, seq_no) DO UPDATE SET
                    edge_id = EXCLUDED.edge_id,
                    enter_time = EXCLUDED.enter_time,
                    leave_time = EXCLUDED.leave_time,
                    travel_time_s = EXCLUDED.travel_time_s,
                    length_m = EXCLUDED.length_m,
                    point_count = EXCLUDED.point_count,
                    matched_at = now()
                """,
                edge_rows,
                page_size=5_000,
            )
    conn.commit()


def truncate_result_tables(conn, schema: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            f"TRUNCATE TABLE {schema}.trip_matched_points, "
            f"{schema}.trip_matched_edges RESTART IDENTITY;"
        )
    conn.commit()


def run(options: MatchOptions) -> dict[str, Any]:
    validate_identifier(options.schema)
    conn = connect_db(DbConfig.from_env())
    try:
        ensure_result_tables(conn, options.schema)
        if options.truncate_results:
            truncate_result_tables(conn, options.schema)

        trip_ids = select_trip_ids(conn, options)
        all_point_rows: list[tuple] = []
        all_edge_rows: list[tuple] = []
        summary = {
            "selected_trips": len(trip_ids),
            "points": 0,
            "matched_points": 0,
            "outliers": 0,
            "matched_edges": 0,
        }

        for index, trip_id in enumerate(trip_ids, start=1):
            points, candidates_by_seq = fetch_candidates_for_trip(conn, trip_id, options)
            point_rows, edge_rows, report = match_trip(points, candidates_by_seq, options)
            all_point_rows.extend(point_rows)
            all_edge_rows.extend(edge_rows)
            for key in ("points", "matched_points", "outliers", "matched_edges"):
                summary[key] += int(report[key])
            print(
                f"[{index}/{len(trip_ids)}] trip={trip_id} "
                f"points={report['points']} matched_points={report['matched_points']} "
                f"edges={report['matched_edges']} outliers={report['outliers']}"
            )

        write_results(conn, trip_ids, all_point_rows, all_edge_rows, options.schema)
        return summary
    finally:
        conn.close()


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius_m = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    h = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * radius_m * math.asin(math.sqrt(h))


def validate_identifier(value: str) -> None:
    if not value.replace("_", "").isalnum() or value[0].isdigit():
        raise ValueError(f"Unsafe SQL identifier: {value}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create map-matching tables and match sample trajectories to road_edges."
    )
    parser.add_argument("--schema", default="traffic")
    parser.add_argument("--trip-limit", type=int, default=100)
    parser.add_argument("--min-points", type=int, default=10)
    parser.add_argument("--max-points", type=int, default=300)
    parser.add_argument("--search-radius-m", type=float, default=60.0)
    parser.add_argument("--max-candidates", type=int, default=5)
    parser.add_argument("--gps-sigma-m", type=float, default=20.0)
    parser.add_argument("--transition-scale-m", type=float, default=120.0)
    parser.add_argument("--transition-weight", type=float, default=0.7)
    parser.add_argument("--outlier-distance-m", type=float, default=80.0)
    parser.add_argument("--truncate-results", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    summary = run(
        MatchOptions(
            schema=args.schema,
            trip_limit=args.trip_limit,
            min_points=args.min_points,
            max_points=args.max_points,
            search_radius_m=args.search_radius_m,
            max_candidates=args.max_candidates,
            gps_sigma_m=args.gps_sigma_m,
            transition_scale_m=args.transition_scale_m,
            transition_weight=args.transition_weight,
            outlier_distance_m=args.outlier_distance_m,
            truncate_results=args.truncate_results,
        )
    )
    print("Map matching summary:", summary)


if __name__ == "__main__":
    main()
