#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
将 HDF5 轨迹数据导入 PostgreSQL / PostGIS

适用的 H5 结构大致如下：
/trip/100001/devid
/trip/100001/lat
/trip/100001/lon
/trip/100001/speed
/trip/100001/tms

目标表：
traffic.trajectory_points
"""

import time
# 导入操作系统相关模块，用于处理文件路径、环境变量等
import os
import re
from pathlib import Path
# 导入日志模块，便于打印导入进度和错误信息
import logging
import environ
# 导入 h5py，用于读取 .h5 / HDF5 文件
import h5py
# 导入 numpy，用于处理 HDF5 中常见的 numpy 数值类型
import numpy as np
# 导入 psycopg2，用于连接 PostgreSQL
import psycopg2
# 导入 execute_values，用于高性能批量插入
from psycopg2.extras import execute_values


# ----------------------------
# 1. 基础配置
# ----------------------------

BASE_DIR = Path(__file__).resolve().parent

# PostgreSQL 连接参数，从项目根目录 .env 读取
env = environ.Env(
    DB_HOST=(str, "127.0.0.1"),
    DB_PORT=(int, 5432),
    DB_NAME=(str, "traffic_db"),
    DB_USER=(str, "rango"),
    DB_PASSWORD=(str, "123456"),
)
environ.Env.read_env(BASE_DIR / ".env")

DB_CONFIG = {
    "host": env("DB_HOST"),
    "port": env("DB_PORT"),
    "dbname": env("DB_NAME"),
    "user": env("DB_USER"),
    "password": env("DB_PASSWORD"),
}

# 每批插入多少条数据
# 数值太小会慢，太大可能内存占用偏高
BATCH_SIZE = 5000

# 是否在导入前清空目标表
TRUNCATE_BEFORE_IMPORT = False

# 目标表名
TARGET_TABLE_POINTS = "traffic.trajectory_points"
TARGET_TABLE_TRAJECTORIES  = "traffic.trajectories"

# deepgtt 每个文件内的 trip_id 会从 1 重新编号。
# 写库时用 MMDD 前缀 + 原始 trip_id 生成全局唯一 trip_id，避免多天数据互相冲突。
# 例如 trips_150103.h5 里的 trip_id=1 会写成 103000001。
TRIP_ID_MULTIPLIER = 1_000_000

# ----------------------------
# 2. 日志配置
# ----------------------------

# 配置日志格式，方便观察执行进度
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)


# ----------------------------
# 3. 工具函数
# ----------------------------

def to_python_scalar(value):
    """
    将 numpy 标量转换为 Python 原生类型

    例如：
    np.int64(1) -> 1
    np.float64(1.2) -> 1.2
    bytes -> 尝试转字符串
    """

    # 如果是 numpy 的标量类型，则调用 item() 转成 Python 原生值
    if isinstance(value, np.generic):
        return value.item()

    # 如果是字节串，则尝试解码为 utf-8 字符串
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="ignore")

    # 其他类型原样返回
    return value


def normalize_devid(devid_dataset, idx):
    """
    统一读取 devid

    你的数据里 devid 可能有两种情况：
    1. 这个 trip 下 devid 是单个值
    2. devid 是和 lat/lon 等长的数组

    这个函数负责统一取出当前点对应的 devid
    """

    # 先取整个 dataset 的内容
    devid_value = devid_dataset[()]

    # 如果是 numpy 标量，直接返回
    if np.isscalar(devid_value) or isinstance(devid_value, np.generic):
        return int(to_python_scalar(devid_value))

    # 如果是数组，则取当前位置 idx 的值
    if hasattr(devid_value, "__len__"):
        return int(to_python_scalar(devid_value[idx]))

    # 如果都不满足，返回 None
    return None


def validate_lengths(trip_id, lat, lon, speed, tms):
    """
    校验同一个 trip 下各字段长度是否一致

    因为轨迹点是一一对应的：
    lat[i] <-> lon[i] <-> speed[i] <-> tms[i]

    如果长度不一致，说明这条轨迹数据有问题
    """

    lengths = {
        "lat": len(lat),
        "lon": len(lon),
        "speed": len(speed),
        "tms": len(tms),
    }

    unique_lengths = set(lengths.values())

    # 如果长度集合不止一个值，说明长度不一致
    if len(unique_lengths) != 1:
        raise ValueError(f"Trip {trip_id} 字段长度不一致: {lengths}")


def parse_service_date_from_filename(h5_file_path):
    """
    从 trips_150103.h5 这类文件名中提取日期编号 150103。
    """

    filename = os.path.basename(h5_file_path)
    match = re.search(r"(\d{6})", filename)
    if not match: 
        raise ValueError(f"无法从文件名中提取日期编号: {filename}")
    return int(match.group(1))


def build_global_trip_id(service_date, raw_trip_id):
    """
    将文件日期和文件内 trip_id 合成为跨文件唯一的 trip_id。
    """

    date_prefix = service_date % 10000
    return date_prefix * TRIP_ID_MULTIPLIER + int(raw_trip_id)


def read_trip_data(raw_trip_id, grp):
    """
    读取并校验单个 trip 的基础数组。
    """

    required_fields = ("devid", "lat", "lon", "speed", "tms")
    missing_fields = [field for field in required_fields if field not in grp]
    if missing_fields:
        raise KeyError(f"Trip {raw_trip_id} 缺少字段: {missing_fields}")

    lat = grp["lat"][:]
    lon = grp["lon"][:]
    speed = grp["speed"][:]
    tms = grp["tms"][:]
    devid_dataset = grp["devid"]

    validate_lengths(raw_trip_id, lat, lon, speed, tms)
    if len(tms) == 0:
        raise ValueError(f"Trip {raw_trip_id} 没有轨迹点")

    return lat, lon, speed, tms, devid_dataset


def generate_rows_from_trip(trip_id, lat, lon, speed, tms, devid_dataset):
    """
    从单个 trip 分组中生成待插入的记录列表

    返回值是一个列表，每个元素对应一条轨迹点记录：
    (trip_id, devid, tms, lat, lon, speed)
    """

    # 初始化结果列表
    rows = []

    # 遍历当前 trip 的所有点
    for i in range(len(lat)):
        # 读取 devid，兼容标量/数组两种形式
        devid = normalize_devid(devid_dataset, i)

        # 将 numpy 类型转换为 Python 原生类型，并做基础转换
        row = (
            int(trip_id),                      # 轨迹 ID
            devid,                             # 设备 ID
            int(to_python_scalar(tms[i])),     # 时间戳
            float(to_python_scalar(lat[i])),    # 纬度
            float(to_python_scalar(lon[i])),    # 经度
            float(to_python_scalar(speed[i]))   # 速度
        )

        # 加入结果列表
        rows.append(row)

    return rows


def build_trajectory_header(trip_id, devid, tms, lat, lon):
    """
    生成 trajectories 主表的一行数据。
    """

    start_idx = int(np.argmin(tms))
    end_idx = int(np.argmax(tms))

    start_time = int(tms[start_idx])
    end_time = int(tms[end_idx])
    point_count = len(tms)

    start_lat = float(lat[start_idx])
    start_lon = float(lon[start_idx])
    end_lat = float(lat[end_idx])
    end_lon = float(lon[end_idx])

    return (
        int(trip_id),
        int(devid) if devid is not None else None,
        start_time,
        end_time,
        point_count,
        start_lon,
        start_lat,
        end_lon,
        end_lat,
    )


def insert_point_batch(conn, rows):
    """
    批量插入一批数据到 PostgreSQL / PostGIS

    这里使用 execute_values 提升插入性能。
    geom 字段在 SQL 内部通过 ST_MakePoint 自动生成。
    """

    # 如果这一批没有数据，直接返回
    if not rows:
        return

    # 定义批量插入 SQL
    # 注意：经纬度生成 Point 时，顺序必须是 (lon, lat)
    sql = f"""
        INSERT INTO {TARGET_TABLE_POINTS}
        (trip_id, devid, tms, lat, lon, speed, geom)
        VALUES %s
        ON CONFLICT DO NOTHING
    """

    # 将普通字段行转换为包含 geom 的 SQL 片段
    # 这里不直接把 geom 放到 Python tuple 里，而是在模板中生成
    template = """
        (
            %s, %s, %s, %s, %s, %s,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)
        )
    """

    # execute_values 需要的 values 数据
    # 每一行补充两列，用于生成 geom 的 lon / lat
    values = []
    for trip_id, devid, tms, lat, lon, speed in rows:
        values.append((trip_id, devid, tms, lat, lon, speed, lon, lat))

    # 获取游标对象
    with conn.cursor() as cur:
        # 执行批量插入
        execute_values(cur, sql, values, template=template, page_size=len(values))


def insert_trajectory_headers(conn, rows):
    """
    批量插入轨迹主表 trajectories。
    """

    if not rows:
        return

    sql = f"""
        INSERT INTO {TARGET_TABLE_TRAJECTORIES}
        (trip_id, devid, start_time, end_time, point_count, start_geom, end_geom)
        VALUES %s
        ON CONFLICT (trip_id) DO NOTHING
    """

    template = """
        (
            %s, %s, %s, %s, %s,
            ST_SetSRID(ST_MakePoint(%s, %s), 4326),
            ST_SetSRID(ST_MakePoint(%s, %s), 4326)
        )
    """

    with conn.cursor() as cur:
        execute_values(cur, sql, rows, template=template, page_size=len(rows))


def flush_batches(conn, trajectory_rows, point_rows):
    """
    同一个事务中写入主表和点表，避免两张表状态不一致。
    """

    if not trajectory_rows and not point_rows:
        return 0

    try:
        insert_trajectory_headers(conn, trajectory_rows)
        insert_point_batch(conn, point_rows)
        conn.commit()
        return len(point_rows)
    except Exception:
        conn.rollback()
        raise


# ----------------------------
# 4. 主导入逻辑
# ----------------------------

def import_h5_to_pg(conn, h5_file_path):
    """
    主函数：读取 H5 并导入 PostgreSQL
    """

    # 先检查 H5 文件是否存在
    if not os.path.exists(h5_file_path):
        raise FileNotFoundError(f"H5 文件不存在: {h5_file_path}")

    service_date = parse_service_date_from_filename(h5_file_path)

    # 打开 H5 文件
    with h5py.File(h5_file_path, "r") as f:

        # 检查是否存在 trip 根组
        if "trip" not in f:
            raise KeyError("H5 文件中不存在 /trip 组")

        # 获取 /trip 分组
        trip_group = f["trip"]

        # 统计总写入条数
        total_inserted = 0

        # 当前累计批次
        trajectory_rows = []
        point_rows = []

        # 遍历所有 trip_id
        for idx, raw_trip_id in enumerate(trip_group.keys(), start=1):
            grp = trip_group[raw_trip_id]

            try:
                trip_id = build_global_trip_id(service_date, raw_trip_id)
                lat, lon, speed, tms, devid_dataset = read_trip_data(raw_trip_id, grp)

                # 取一个 devid 作为轨迹主表的设备号
                devid = normalize_devid(devid_dataset, 0)

                trajectory_row = build_trajectory_header(trip_id, devid, tms, lat, lon)
                point_row_batch = generate_rows_from_trip(trip_id, lat, lon, speed, tms, devid_dataset)

                trajectory_rows.append(trajectory_row)
                point_rows.extend(point_row_batch)

            except Exception as e:
                # 单个 trip 的读取/转换问题可以跳过；已入批的数据不受影响。
                logging.exception("处理 trip=%s 失败，已跳过。错误: %s", raw_trip_id, e)
                continue

            # 如果达到批量阈值，则写库。数据库错误必须中断导入，避免继续写出不一致数据。
            if len(point_rows) >= BATCH_SIZE:
                inserted_count = flush_batches(conn, trajectory_rows, point_rows)

                total_inserted += inserted_count
                logging.info("已导入 %d 条记录，最近处理 trip=%s", total_inserted, trip_id)

                # 清空批次缓存
                trajectory_rows = []
                point_rows = []
        # 把最后不足一批的数据也写进去
        if point_rows:
            inserted_count = flush_batches(conn, trajectory_rows, point_rows)
            total_inserted += inserted_count
            logging.info("已导入最后一批 %d 条记录", inserted_count)

        # 最终日志
        logging.info("文件 %s 导入完成，总记录数: %d", os.path.basename(h5_file_path), total_inserted)


def truncate_tables(conn):
    """
    同时清空主表和点表，避免重复导入时旧点数据残留。
    """

    logging.warning("准备清空目标表: %s, %s", TARGET_TABLE_POINTS, TARGET_TABLE_TRAJECTORIES)
    with conn.cursor() as cur:
        cur.execute(
            f"TRUNCATE TABLE {TARGET_TABLE_POINTS}, {TARGET_TABLE_TRAJECTORIES} "
            "RESTART IDENTITY CASCADE;"
        )
    conn.commit()


def import_folder_to_pg(folder):
    """
    导入目录下所有 H5 文件。
    """

    if not os.path.isdir(folder):
        raise NotADirectoryError(f"H5 文件夹不存在: {folder}")

    files = sorted(f for f in os.listdir(folder) if f.endswith(".h5"))
    if not files:
        raise FileNotFoundError(f"目录中没有 H5 文件: {folder}")

    conn = psycopg2.connect(**DB_CONFIG)
    try:
        conn.autocommit = False

        if TRUNCATE_BEFORE_IMPORT:
            truncate_tables(conn)

        for filename in files:
            h5_file_path = os.path.join(folder, filename)
            logging.info("开始导入 H5 文件: %s", filename)
            import_h5_to_pg(conn, h5_file_path)
            print(filename)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ----------------------------
# 5. 程序入口
# ----------------------------

if __name__ == "__main__":
    folder = "./deepgtt-h5"  # 你存放 H5 文件的目录
    start = time.perf_counter()

    import_folder_to_pg(folder)

    # 打印结束信息
    logging.info("脚本执行结束")
    end = time.perf_counter()

    print(f"耗时: {end - start:.6f} 秒")
