#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Download Harbin OSM highway data from Overpass and import street edges into PostGIS.

Default output tables:
- traffic.road_nodes
- traffic.road_edges
"""

from __future__ import annotations

import argparse
import json
import os
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import re

import psycopg2
from psycopg2.extras import Json, execute_values


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = BASE_DIR / "data" / "osm" / "harbin_highways.overpass.json"

DEFAULT_OVERPASS_URL = "https://overpass-api.de/api/interpreter"
DEFAULT_SCHEMA = "traffic"
DEFAULT_NODES_TABLE = "road_nodes"
DEFAULT_EDGES_TABLE = "road_edges"
IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

DEFAULT_ROAD_TYPES = {
    "motorway",
    "motorway_link",
    "trunk",
    "trunk_link",
    "primary",
    "primary_link",
    "secondary",
    "secondary_link",
    "tertiary",
    "tertiary_link",
    "unclassified",
    "residential",
    "living_street",
    "service",
}


@dataclass(frozen=True)
class DbConfig:
    host: str
    port: int
    dbname: str
    user: str
    password: str

    @classmethod
    def from_env(cls) -> "DbConfig":
        return cls(
            host=os.getenv("DB_HOST", "127.0.0.1"),
            port=int(os.getenv("DB_PORT", "5432")),
            dbname=os.getenv("DB_NAME", "traffic_db"),
            user=os.getenv("DB_USER", "rango"),
            password=os.getenv("DB_PASSWORD", "123456"),
        )


def build_overpass_query(
    include_footways: bool = False,
    bbox: tuple[float, float, float, float] | None = None,
) -> str:
    road_filter = '["highway"]' if include_footways else _motor_road_filter()
    if bbox:
        south, west, north, east = bbox
        return f"""
[out:json][timeout:900];
(
  way{road_filter}({south},{west},{north},{east});
);
out body;
>;
out body qt;
"""

    return f"""
[out:json][timeout:900];
area["boundary"="administrative"]["name"="哈尔滨市"]->.harbin;
(
  way{road_filter}(area.harbin);
);
out body;
>;
out body qt;
"""


def _motor_road_filter() -> str:
    values = "|".join(sorted(DEFAULT_ROAD_TYPES))
    return f'["highway"~"^({values})$"]'


def download_overpass_json(
    overpass_url: str,
    output_path: Path,
    include_footways: bool,
    bbox: tuple[float, float, float, float] | None,
) -> dict[str, Any]:
    query = build_overpass_query(include_footways=include_footways, bbox=bbox)
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")
    request = urllib.request.Request(
        overpass_url,
        data=payload,
        headers={
            "Content-Type": "application/x-www-form-urlencoded; charset=utf-8",
            "User-Agent": "traffic-data-middle-platform/harbin-osm-import",
        },
        method="POST",
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    with urllib.request.urlopen(request, timeout=1_000) as response:
        data = json.loads(response.read().decode("utf-8"))
    output_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    elapsed = time.perf_counter() - start
    print(f"Downloaded Overpass JSON to {output_path} in {elapsed:.2f}s")
    return data


def load_overpass_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def parse_road_rows(data: dict[str, Any]) -> tuple[list[tuple], list[tuple]]:
    nodes: dict[int, dict[str, Any]] = {}
    ways = []

    for element in data.get("elements", []):
        element_type = element.get("type")
        if element_type == "node":
            nodes[int(element["id"])] = element
        elif element_type == "way" and "highway" in element.get("tags", {}):
            ways.append(element)

    used_node_ids = set()
    node_way_refs: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    edge_rows = []
    for way in ways:
        way_id = int(way["id"])
        way_nodes = [int(node_id) for node_id in way.get("nodes", [])]
        tags = way.get("tags", {})
        road_type = tags.get("highway")
        name = tags.get("name") or tags.get("name:zh") or tags.get("name:en")
        oneway = _parse_oneway(tags.get("oneway"))
        maxspeed = tags.get("maxspeed")

        seq_no = 0
        for source, target in zip(way_nodes, way_nodes[1:]):
            source_node = nodes.get(source)
            target_node = nodes.get(target)
            if not source_node or not target_node:
                continue

            used_node_ids.add(source)
            used_node_ids.add(target)
            node_way_refs[source][way_id] = _road_ref(way_id, tags)
            node_way_refs[target][way_id] = _road_ref(way_id, tags)
            geom_wkt = _line_wkt(source_node, target_node)
            edge_rows.append(
                (
                    f"{way_id}:{seq_no}",
                    way_id,
                    seq_no,
                    source,
                    target,
                    name,
                    road_type,
                    oneway,
                    maxspeed,
                    geom_wkt,
                    Json(tags),
                    geom_wkt,
                )
            )
            seq_no += 1

    node_rows = []
    for node_id in sorted(used_node_ids):
        node = nodes[node_id]
        lon = float(node["lon"])
        lat = float(node["lat"])
        node_rows.append(
            (
                node_id,
                lon,
                lat,
                f"POINT({lon} {lat})",
                Json(_build_node_tags(node.get("tags", {}), node_way_refs[node_id])),
            )
        )

    return node_rows, edge_rows


def _road_ref(way_id: int, tags: dict[str, Any]) -> dict[str, Any]:
    ref = {"osm_way_id": way_id}
    for key in (
        "highway",
        "name",
        "name:zh",
        "name:en",
        "ref",
        "oneway",
        "maxspeed",
        "lanes",
        "bridge",
        "tunnel",
        "junction",
    ):
        value = tags.get(key)
        if value is not None:
            ref[key] = value
    return ref


def _build_node_tags(
    node_tags: dict[str, Any],
    road_refs_by_way: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    tags = dict(node_tags or {})
    road_refs = [road_refs_by_way[way_id] for way_id in sorted(road_refs_by_way)]
    if not road_refs:
        return tags

    tags["_road_refs"] = road_refs
    tags["_road_types"] = sorted(
        {str(ref["highway"]) for ref in road_refs if ref.get("highway")}
    )
    road_names = {
        str(ref.get("name") or ref.get("name:zh") or ref.get("name:en"))
        for ref in road_refs
        if ref.get("name") or ref.get("name:zh") or ref.get("name:en")
    }
    if road_names:
        tags["_road_names"] = sorted(road_names)
    tags["_incident_way_count"] = len(road_refs)
    return tags


def _line_wkt(source_node: dict[str, Any], target_node: dict[str, Any]) -> str:
    source_lon = float(source_node["lon"])
    source_lat = float(source_node["lat"])
    target_lon = float(target_node["lon"])
    target_lat = float(target_node["lat"])
    return f"LINESTRING({source_lon} {source_lat}, {target_lon} {target_lat})"


def _parse_oneway(value: str | None) -> bool:
    return str(value).lower() in {"yes", "true", "1", "-1"}


def connect_db(config: DbConfig):
    return psycopg2.connect(
        host=config.host,
        port=config.port,
        dbname=config.dbname,
        user=config.user,
        password=config.password,
    )


def ensure_schema(conn, schema: str, nodes_table: str, edges_table: str) -> None:
    validate_identifier(schema)
    validate_identifier(nodes_table)
    validate_identifier(edges_table)
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS postgis;")
        cur.execute(f"CREATE SCHEMA IF NOT EXISTS {schema};")
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {schema}.{nodes_table} (
                osm_node_id BIGINT PRIMARY KEY,
                lon DOUBLE PRECISION NOT NULL,
                lat DOUBLE PRECISION NOT NULL,
                geom geometry(Point, 4326) NOT NULL,
                tags JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            """
        )
        cur.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {schema}.{edges_table} (
                edge_id TEXT PRIMARY KEY,
                osm_way_id BIGINT NOT NULL,
                seq_no INTEGER NOT NULL,
                source BIGINT NOT NULL,
                target BIGINT NOT NULL,
                name TEXT,
                road_type TEXT,
                oneway BOOLEAN NOT NULL DEFAULT FALSE,
                maxspeed TEXT,
                length_m DOUBLE PRECISION,
                geom geometry(LineString, 4326) NOT NULL,
                tags JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            """
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS {nodes_table}_geom_gix "
            f"ON {schema}.{nodes_table} USING GIST (geom);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS {edges_table}_geom_gix "
            f"ON {schema}.{edges_table} USING GIST (geom);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS {edges_table}_source_idx "
            f"ON {schema}.{edges_table} (source);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS {edges_table}_target_idx "
            f"ON {schema}.{edges_table} (target);"
        )
        cur.execute(
            f"CREATE INDEX IF NOT EXISTS {edges_table}_road_type_idx "
            f"ON {schema}.{edges_table} (road_type);"
        )
    conn.commit()


def truncate_tables(conn, schema: str, nodes_table: str, edges_table: str) -> None:
    validate_identifier(schema)
    validate_identifier(nodes_table)
    validate_identifier(edges_table)
    with conn.cursor() as cur:
        cur.execute(f"TRUNCATE TABLE {schema}.{edges_table}, {schema}.{nodes_table};")
    conn.commit()


def import_rows(
    conn,
    node_rows: list[tuple],
    edge_rows: list[tuple],
    schema: str,
    nodes_table: str,
    edges_table: str,
) -> None:
    validate_identifier(schema)
    validate_identifier(nodes_table)
    validate_identifier(edges_table)
    with conn.cursor() as cur:
        execute_values(
            cur,
            f"""
            INSERT INTO {schema}.{nodes_table}
            (osm_node_id, lon, lat, geom, tags)
            VALUES %s
            ON CONFLICT (osm_node_id) DO UPDATE SET
                lon = EXCLUDED.lon,
                lat = EXCLUDED.lat,
                geom = EXCLUDED.geom,
                tags = EXCLUDED.tags,
                updated_at = now()
            """,
            node_rows,
            template="(%s, %s, %s, ST_SetSRID(ST_GeomFromText(%s), 4326), %s)",
            page_size=5_000,
        )
        execute_values(
            cur,
            f"""
            INSERT INTO {schema}.{edges_table}
            (edge_id, osm_way_id, seq_no, source, target, name, road_type,
             oneway, maxspeed, geom, tags, length_m)
            VALUES %s
            ON CONFLICT (edge_id) DO UPDATE SET
                osm_way_id = EXCLUDED.osm_way_id,
                seq_no = EXCLUDED.seq_no,
                source = EXCLUDED.source,
                target = EXCLUDED.target,
                name = EXCLUDED.name,
                road_type = EXCLUDED.road_type,
                oneway = EXCLUDED.oneway,
                maxspeed = EXCLUDED.maxspeed,
                geom = EXCLUDED.geom,
                tags = EXCLUDED.tags,
                length_m = EXCLUDED.length_m,
                updated_at = now()
            """,
            edge_rows,
            template="""
                (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    ST_SetSRID(ST_GeomFromText(%s), 4326),
                    %s,
                    ST_Length(ST_SetSRID(ST_GeomFromText(%s), 4326)::geography)
                )
            """,
            page_size=5_000,
        )
    conn.commit()


def validate_identifier(value: str) -> None:
    if not IDENTIFIER_RE.match(value):
        raise ValueError(f"Unsafe SQL identifier: {value}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--overpass-url", default=DEFAULT_OVERPASS_URL)
    parser.add_argument("--include-footways", action="store_true")
    parser.add_argument(
        "--bbox",
        help="Optional south,west,north,east bbox. Example: 45.60,126.35,45.90,127.00",
    )
    parser.add_argument("--download-only", action="store_true")
    parser.add_argument("--import-only", action="store_true")
    parser.add_argument("--truncate", action="store_true")
    parser.add_argument("--schema", default=DEFAULT_SCHEMA)
    parser.add_argument("--nodes-table", default=DEFAULT_NODES_TABLE)
    parser.add_argument("--edges-table", default=DEFAULT_EDGES_TABLE)
    return parser.parse_args()


def parse_bbox(value: str | None) -> tuple[float, float, float, float] | None:
    if not value:
        return None
    parts = [float(part.strip()) for part in value.split(",")]
    if len(parts) != 4:
        raise ValueError("--bbox must be south,west,north,east")
    south, west, north, east = parts
    if south >= north or west >= east:
        raise ValueError("--bbox must satisfy south < north and west < east")
    return south, west, north, east


def main() -> None:
    args = parse_args()

    if args.import_only:
        data = load_overpass_json(args.output)
    else:
        data = download_overpass_json(
            args.overpass_url,
            args.output,
            include_footways=args.include_footways,
            bbox=parse_bbox(args.bbox),
        )

    if args.download_only:
        return

    node_rows, edge_rows = parse_road_rows(data)
    print(f"Parsed {len(node_rows)} road nodes and {len(edge_rows)} road edges")

    config = DbConfig.from_env()
    conn = connect_db(config)
    try:
        ensure_schema(conn, args.schema, args.nodes_table, args.edges_table)
        if args.truncate:
            truncate_tables(conn, args.schema, args.nodes_table, args.edges_table)
        import_rows(conn, node_rows, edge_rows, args.schema, args.nodes_table, args.edges_table)
        print(f"Imported rows into {args.schema}.{args.nodes_table} and {args.schema}.{args.edges_table}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
