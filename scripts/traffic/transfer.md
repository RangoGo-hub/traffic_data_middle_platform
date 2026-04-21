# HDF5 轨迹数据转换脚本说明

本文档总结 `tt.py` 脚本的主要功能、目标数据库表字段以及整体导入流程。

## 1. 脚本用途

`tt.py` 用于将 DeepGTT 风格的 HDF5 轨迹数据导入 PostgreSQL / PostGIS 数据库。

脚本读取目录 `./deepgtt-h5` 下的 `.h5` 文件，并将 H5 文件中 `/trip` 分组下的轨迹数据转换后写入两张表：

- `traffic.trajectories`：轨迹主表，每条轨迹一行。
- `traffic.trajectory_points`：轨迹点表，每个 GPS 点一行。

H5 文件中每条轨迹大致包含以下字段：

```text
/trip/{trip_id}/devid
/trip/{trip_id}/lat
/trip/{trip_id}/lon
/trip/{trip_id}/speed
/trip/{trip_id}/tms
```

## 2. 数据库连接与基础配置

脚本通过项目根目录下的 `.env` 读取数据库连接信息，默认值如下：

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `DB_HOST` | `127.0.0.1` | PostgreSQL 主机地址 |
| `DB_PORT` | `5432` | PostgreSQL 端口 |
| `DB_NAME` | `traffic_db` | 数据库名 |
| `DB_USER` | `rango` | 数据库用户名 |
| `DB_PASSWORD` | `123456` | 数据库密码 |

其他关键配置：

| 配置项 | 当前值 | 说明 |
| --- | --- | --- |
| `BATCH_SIZE` | `5000` | 每批累计多少条轨迹点后写入数据库 |
| `TRUNCATE_BEFORE_IMPORT` | `False` | 是否在导入前清空目标表 |
| `TARGET_TABLE_POINTS` | `traffic.trajectory_points` | 轨迹点目标表 |
| `TARGET_TABLE_TRAJECTORIES` | `traffic.trajectories` | 轨迹主表 |
| `TRIP_ID_MULTIPLIER` | `1_000_000` | 用于生成跨文件唯一 `trip_id` |

## 3. 表 `traffic.trajectory_points` 字段说明

轨迹点表保存每条轨迹中的所有点。脚本插入字段如下：

| 字段名 | 来源 / 生成方式 | 说明 |
| --- | --- | --- |
| `trip_id` | 脚本生成 | 全局唯一轨迹 ID，由文件日期和 H5 内原始 `trip_id` 组合生成 |
| `devid` | `/trip/{trip_id}/devid` | 设备 ID；如果 H5 中为数组，则取当前点对应位置的值 |
| `tms` | `/trip/{trip_id}/tms[i]` | 当前轨迹点时间戳 |
| `lat` | `/trip/{trip_id}/lat[i]` | 当前轨迹点纬度 |
| `lon` | `/trip/{trip_id}/lon[i]` | 当前轨迹点经度 |
| `speed` | `/trip/{trip_id}/speed[i]` | 当前轨迹点速度 |
| `geom` | `ST_SetSRID(ST_MakePoint(lon, lat), 4326)` | PostGIS 点几何字段，坐标顺序为经度、纬度 |

插入策略：

- 使用 `execute_values` 批量插入。
- SQL 使用 `ON CONFLICT DO NOTHING`，遇到冲突记录时跳过。
- `geom` 不在 Python 中构造，而是在 SQL 模板中通过 `ST_MakePoint` 生成。

## 4. 表 `traffic.trajectories` 字段说明

轨迹主表保存每条轨迹的汇总信息。脚本插入字段如下：

| 字段名 | 来源 / 生成方式 | 说明 |
| --- | --- | --- |
| `trip_id` | 脚本生成 | 全局唯一轨迹 ID，与轨迹点表中的 `trip_id` 对应 |
| `devid` | 当前 trip 的第一个 `devid` | 轨迹所属设备 ID |
| `start_time` | `tms[np.argmin(tms)]` | 当前轨迹所有 points 中最小的 `tms` |
| `end_time` | `tms[np.argmax(tms)]` | 当前轨迹所有 points 中最大的 `tms` |
| `point_count` | `len(tms)` | 当前轨迹包含的轨迹点数量 |
| `start_geom` | `ST_SetSRID(ST_MakePoint(lon[np.argmin(tms)], lat[np.argmin(tms)]), 4326)` | 原始点序列中最小 `tms` 对应点的 PostGIS 几何 |
| `end_geom` | `ST_SetSRID(ST_MakePoint(lon[np.argmax(tms)], lat[np.argmax(tms)]), 4326)` | 原始点序列中最大 `tms` 对应点的 PostGIS 几何 |

注意：

- `start_time` 和 `end_time` 已按 `tms` 的最小值和最大值生成，不依赖原始点序列是否已经按时间排序。
- `start_geom` 和 `end_geom` 分别取最小 / 最大 `tms` 所在位置的经纬度，不依赖原始点序列首尾位置。
- 主表插入使用 `ON CONFLICT (trip_id) DO NOTHING`，如果同一个 `trip_id` 已存在，则跳过该轨迹主表记录。

## 5. `trip_id` 生成规则

DeepGTT 每个 H5 文件内的原始 `trip_id` 可能从 1 重新编号。为避免多天数据互相冲突，脚本会从文件名中提取日期编号，并与原始 `trip_id` 合成全局唯一 ID。

处理步骤：

1. 从文件名中提取 6 位日期编号，例如 `trips_150103.h5` 提取出 `150103`。
2. 使用 `service_date % 10000` 得到日期前缀，例如 `150103 % 10000 = 103`。
3. 使用公式生成全局 `trip_id`：

```python
global_trip_id = date_prefix * 1_000_000 + raw_trip_id
```

示例：

```text
文件名: trips_150103.h5
原始 trip_id: 1
生成 trip_id: 103000001
```

## 6. Python 脚本工作流程

### 6.1 程序入口

脚本直接运行时从以下入口开始：

```python
if __name__ == "__main__":
    folder = "./deepgtt-h5"
    import_folder_to_pg(folder)
```

脚本会统计整体耗时，并在结束时打印运行时间。

### 6.2 导入目录

`import_folder_to_pg(folder)` 负责导入目录下所有 `.h5` 文件：

1. 检查目录是否存在。
2. 获取目录下所有以 `.h5` 结尾的文件，并按文件名排序。
3. 创建 PostgreSQL 连接，并关闭自动提交。
4. 如果 `TRUNCATE_BEFORE_IMPORT = True`，先清空 `trajectory_points` 和 `trajectories` 两张表。
5. 逐个 H5 文件调用 `import_h5_to_pg(conn, h5_file_path)` 导入。
6. 发生异常时回滚事务。
7. 最后关闭数据库连接。

### 6.3 导入单个 H5 文件

`import_h5_to_pg(conn, h5_file_path)` 负责处理单个 H5 文件：

1. 检查 H5 文件是否存在。
2. 从文件名中解析日期编号。
3. 打开 H5 文件。
4. 检查 H5 文件中是否存在 `/trip` 分组。
5. 遍历 `/trip` 下的每个原始 `trip_id`。
6. 为当前 trip 生成全局唯一 `trip_id`。
7. 读取当前 trip 的 `devid`、`lat`、`lon`、`speed`、`tms`。
8. 校验 `lat`、`lon`、`speed`、`tms` 的长度是否一致。
9. 如果当前 trip 没有轨迹点，则跳过并记录异常日志。
10. 构造一条 `trajectories` 主表记录。
11. 构造当前 trip 的多条 `trajectory_points` 记录。
12. 将记录加入批次缓存。
13. 当轨迹点缓存数量达到 `BATCH_SIZE` 时，批量写入数据库并提交事务。
14. 文件处理结束后，写入最后不足一批的数据。

### 6.4 读取并校验单个 trip

`read_trip_data(raw_trip_id, grp)` 负责读取 H5 中单条轨迹的数据：

1. 检查当前 trip 是否包含 `devid`、`lat`、`lon`、`speed`、`tms` 五个字段。
2. 将 `lat`、`lon`、`speed`、`tms` 读入内存。
3. 校验四个数组长度一致。
4. 检查 `tms` 不为空。
5. 返回读取到的数据。

### 6.5 生成轨迹点记录

`generate_rows_from_trip(...)` 会遍历当前 trip 的所有点，并生成如下结构：

```python
(trip_id, devid, tms, lat, lon, speed)
```

其中：

- `devid` 通过 `normalize_devid` 读取，兼容标量和数组两种形式。
- `tms` 转换为 Python `int`。
- `lat`、`lon`、`speed` 转换为 Python `float`。

### 6.6 生成轨迹主表记录

`build_trajectory_header(...)` 为当前 trip 生成一条轨迹主表记录：

```python
(
    trip_id,
    devid,
    start_time,
    end_time,
    point_count,
    start_lon,
    start_lat,
    end_lon,
    end_lat,
)
```

其中：

- `start_time = tms[np.argmin(tms)]`。
- `end_time = tms[np.argmax(tms)]`。
- `point_count = len(tms)`。
- `start_geom` 所需坐标来自原始序列中最小 `tms` 对应的点。
- `end_geom` 所需坐标来自原始序列中最大 `tms` 对应的点。

### 6.7 批量写入与事务

`flush_batches(conn, trajectory_rows, point_rows)` 在同一个事务中写入主表和点表：

1. 先调用 `insert_trajectory_headers` 写入 `traffic.trajectories`。
2. 再调用 `insert_point_batch` 写入 `traffic.trajectory_points`。
3. 两张表都写入成功后执行 `conn.commit()`。
4. 如果任意一步失败，执行 `conn.rollback()` 并抛出异常。

这种方式可以降低两张表状态不一致的风险。

## 7. 异常处理逻辑

脚本对异常分为两类处理：

| 异常位置 | 处理方式 |
| --- | --- |
| 单个 trip 读取或转换失败 | 记录异常日志，跳过当前 trip，继续处理后续 trip |
| 数据库批量写入失败 | 回滚当前事务，并中断导入 |
| 目录、文件、H5 结构缺失等问题 | 抛出异常，中断导入 |

## 8. 重要注意事项

- H5 中 `lat`、`lon`、`speed`、`tms` 必须长度一致，否则当前 trip 会被跳过。
- H5 中每个 trip 至少要有一个轨迹点，否则当前 trip 会被跳过。
- `start_time` 和 `end_time` 现在一定分别来自当前 trip 所有 points 的最小和最大 `tms`。
- `start_geom` 和 `end_geom` 现在一定分别来自当前 trip 所有 points 中最小和最大 `tms` 对应的点。
- 批量插入时，轨迹主表和轨迹点表在同一事务中提交。
- 如果重复导入相同数据，冲突数据会被跳过，不会覆盖已有记录。
