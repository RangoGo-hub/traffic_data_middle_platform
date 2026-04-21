#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
将本地 OSM PBF 文件中的道路数据提取为：
1. traffic.road_nodes
2. traffic.road_edges

依赖：
    pip install quackosm geopandas shapely sqlalchemy psycopg2-binary pandas python-dotenv

说明：
1. 仅提取 highway=* 的道路对象
2. 生成基础版 road_nodes / road_edges
3. 适合做：
   - 道路展示
   - 最近道路查询
   - 起终点归属道路
   - 基础 map matching 候选召回

注意：
- 这是“分析友好版”路网，不是严格意义上最细粒度 routing graph
- 但对你当前项目已经足够作为第一版使用
"""

import logging
import os
import time
from pathlib import Path

import geopandas as gpd
import pandas as pd
from dotenv import load_dotenv
from quackosm import convert_pbf_to_geodataframe
from shapely.geometry import Point
from sqlalchemy import create_engine, text


# ----------------------------
# 1. 配置与日志
# ----------------------------

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DB_HOST = os.getenv("DB_HOST", "127.0.0.1")
DB_PORT = int(os.getenv("DB_PORT", "5432"))
DB_NAME = os.getenv("DB_NAME", "traffic_db")
DB_USER = os.getenv("DB_USER", "rango")
DB_PASSWORD = os.getenv("DB_PASSWORD", "123456")
DB_SCHEMA = os.getenv("DB_SCHEMA", "traffic")
PBF_PATH = os.getenv("PBF_PATH", "./osm/heilongjiang.osm.pbf")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

DB_URL = (
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)


# ----------------------------
# 2. 工具函数
# ----------------------------

def timed_step(name, func):
    """
    统计某一步耗时并打印日志
    """
    start = time.perf_counter()
    logging.info("开始: %s", name)
    result = func()
    end = time.perf_counter()
    logging.info("完成: %s，耗时 %.2f 秒", name, end - start)
    return result


def ensure_pbf_exists(pbf_path: str) -> None:
    """
    检查 PBF 文件是否存在
    """
    if not os.path.exists(pbf_path):
        raise FileNotFoundError(f"PBF 文件不存在: {pbf_path}")


def ensure_schema_and_postgis(engine, schema: str) -> None:
    """
    确保 PostGIS 扩展和 schema 存在
    """
    sqls = [
        "CREATE EXTENSION IF NOT EXISTS postgis;",
        f"CREATE SCHEMA IF NOT EXISTS {schema};"
    ]
    with engine.begin() as conn:
        for sql in sqls:
            conn.execute(text(sql))


def extract_highway_geodataframe(pbf_path: str) -> gpd.GeoDataFrame:
    """
    从 PBF 中提取带 highway 标签的对象
    """
    gdf = convert_pbf_to_geodataframe(
        pbf_path,
        tags_filter={"highway": True}
    )

    if gdf.empty:
        raise ValueError("未从 PBF 中提取到任何 highway 数据")

    # 只保留线对象
    gdf = gdf[gdf.geometry.notnull()].copy()
    gdf = gdf[gdf.geometry.geom_type.isin(["LineString", "MultiLineString"])].copy()

    if gdf.empty:
        raise ValueError("提取结果中没有可用的道路线几何")

    # MultiLineString 拆开
    gdf = gdf.explode(index_parts=False).reset_index(drop=True)

    return gdf


def build_road_edges(roads_gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    从道路 GeoDataFrame 生成 road_edges
    """
    roads = roads_gdf.copy()

    # 长度按米计算，先投影到 Web Mercator
    roads_metric = roads.to_crs(epsg=3857)
    roads["length_m"] = roads_metric.geometry.length

    # 提取起点和终点坐标
    roads["source_x"] = roads.geometry.apply(lambda geom: geom.coords[0][0])
    roads["source_y"] = roads.geometry.apply(lambda geom: geom.coords[0][1])
    roads["target_x"] = roads.geometry.apply(lambda geom: geom.coords[-1][0])
    roads["target_y"] = roads.geometry.apply(lambda geom: geom.coords[-1][1])

    # 生成 edge_id
    roads["edge_id"] = range(1, len(roads) + 1)

    # 某些字段可能不存在，统一补齐
    for col in ["osm_id", "name", "highway", "oneway", "maxspeed", "ref"]:
        if col not in roads.columns:
            roads[col] = None

    road_edges = roads[
        [
            "edge_id",
            "osm_id",
            "name",
            "highway",
            "oneway",
            "maxspeed",
            "ref",
            "length_m",
            "source_x",
            "source_y",
            "target_x",
            "target_y",
            "geometry",
        ]
    ].copy()

    return road_edges


def build_road_nodes(road_edges: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """
    从 road_edges 的起终点生成 road_nodes
    """
    source_nodes = road_edges[["source_x", "source_y"]].rename(
        columns={"source_x": "x", "source_y": "y"}
    )
    target_nodes = road_edges[["target_x", "target_y"]].rename(
        columns={"target_x": "x", "target_y": "y"}
    )

    nodes_df = pd.concat([source_nodes, target_nodes], ignore_index=True)
    nodes_df = nodes_df.drop_duplicates().reset_index(drop=True)
    nodes_df["node_id"] = range(1, len(nodes_df) + 1)

    road_nodes = gpd.GeoDataFrame(
        nodes_df,
        geometry=[Point(xy) for xy in zip(nodes_df["x"], nodes_df["y"])],
        crs="EPSG:4326"
    )

    return road_nodes


def attach_source_target_ids(
    road_edges: gpd.GeoDataFrame,
    road_nodes: gpd.GeoDataFrame
) -> gpd.GeoDataFrame:
    """
    把 road_nodes.node_id 回填给 road_edges 的 source / target
    """
    node_lookup = {(row.x, row.y): row.node_id for row in road_nodes.itertuples()}

    road_edges = road_edges.copy()

    road_edges["source"] = road_edges.apply(
        lambda r: node_lookup[(r.source_x, r.source_y)],
        axis=1
    )
    road_edges["target"] = road_edges.apply(
        lambda r: node_lookup[(r.target_x, r.target_y)],
        axis=1
    )

    road_edges = road_edges[
        [
            "edge_id",
            "osm_id",
            "name",
            "highway",
            "oneway",
            "maxspeed",
            "ref",
            "source",
            "target",
            "length_m",
            "geometry",
        ]
    ].copy()

    return road_edges


def write_to_postgis(engine, schema: str, road_nodes: gpd.GeoDataFrame, road_edges: gpd.GeoDataFrame) -> None:
    """
    写入 PostgreSQL/PostGIS
    """
    road_nodes.to_postgis(
        "road_nodes",
        engine,
        schema=schema,
        if_exists="replace",
        index=False
    )

    road_edges.to_postgis(
        "road_edges",
        engine,
        schema=schema,
        if_exists="replace",
        index=False
    )


def create_indexes(engine, schema: str) -> None:
    """
    为 road_nodes / road_edges 创建索引
    """
    sqls = [
        f"ALTER TABLE {schema}.road_nodes ADD PRIMARY KEY (node_id);",
        f"CREATE INDEX IF NOT EXISTS idx_{schema}_road_nodes_geom ON {schema}.road_nodes USING GIST (geometry);",

        f"ALTER TABLE {schema}.road_edges ADD PRIMARY KEY (edge_id);",
        f"CREATE INDEX IF NOT EXISTS idx_{schema}_road_edges_source ON {schema}.road_edges(source);",
        f"CREATE INDEX IF NOT EXISTS idx_{schema}_road_edges_target ON {schema}.road_edges(target);",
        f"CREATE INDEX IF NOT EXISTS idx_{schema}_road_edges_geom ON {schema}.road_edges USING GIST (geometry);",
    ]

    with engine.begin() as conn:
        for sql in sqls:
            conn.execute(text(sql))


# ----------------------------
# 3. 主流程
# ----------------------------

def main():
    ensure_pbf_exists(PBF_PATH)

    engine = create_engine(DB_URL)

    timed_step(
        "初始化 PostGIS 和 schema",
        lambda: ensure_schema_and_postgis(engine, DB_SCHEMA)
    )

    roads_gdf = timed_step(
        "从 PBF 提取 highway 道路数据",
        lambda: extract_highway_geodataframe(PBF_PATH)
    )

    logging.info("提取到道路记录数: %d", len(roads_gdf))
    logging.info("道路字段: %s", list(roads_gdf.columns))

    road_edges = timed_step(
        "生成 road_edges",
        lambda: build_road_edges(roads_gdf)
    )
    logging.info("road_edges 数量: %d", len(road_edges))

    road_nodes = timed_step(
        "生成 road_nodes",
        lambda: build_road_nodes(road_edges)
    )
    logging.info("road_nodes 数量: %d", len(road_nodes))

    road_edges = timed_step(
        "回填 source / target",
        lambda: attach_source_target_ids(road_edges, road_nodes)
    )

    timed_step(
        "写入 PostgreSQL / PostGIS",
        lambda: write_to_postgis(engine, DB_SCHEMA, road_nodes, road_edges)
    )

    timed_step(
        "创建索引",
        lambda: create_indexes(engine, DB_SCHEMA)
    )

    logging.info("全部完成。已写入 %s.road_nodes 和 %s.road_edges", DB_SCHEMA, DB_SCHEMA)


# ----------------------------
# 4. 入口
# ----------------------------

if __name__ == "__main__":
    main()