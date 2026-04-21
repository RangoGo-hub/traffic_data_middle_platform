# 路网地图匹配说明

本文档说明当前项目中已经初步实现的路网 map matching 流程，对应代码：

```text
scripts/map_match_trajectories.py
```

## 1. 目标

把原始 GPS 轨迹点匹配到 OSM 路网中，形成两类结果：

1. 点级匹配结果：每个原始轨迹点匹配到哪条道路边。
2. 路径级匹配结果：一条轨迹最终经过哪些道路边。

最终写入：

```text
traffic.trip_matched_points
traffic.trip_matched_edges
```

这两张表后续可以支撑：

- 道路利用率统计。
- 高频路径分析。
- 相似路径融合。
- OD 路径模式挖掘。
- 轨迹质量评估。

## 2. 输入表

### traffic.trajectories

轨迹主表，一条 trip 一行。

当前 map matching 脚本从这里选择测试轨迹：

```sql
SELECT trip_id
FROM traffic.trajectories
WHERE point_count >= :min_points
  AND point_count <= :max_points
ORDER BY trip_id
LIMIT :trip_limit;
```

默认参数：

```text
trip_limit = 100
min_points = 10
max_points = 300
```

### traffic.trajectory_points

轨迹点明细表。

主要使用字段：

- `id`
- `trip_id`
- `tms`
- `lat`
- `lon`
- `speed`
- `geom`

脚本会按 `tms, id` 重新生成当前 trip 内部的 `seq_no`。

### traffic.road_edges

OSM 路网边表。

主要使用字段：

- `edge_id`
- `source`
- `target`
- `length_m`
- `geom`

当前项目里的 `edge_id` 是 `TEXT`，格式类似：

```text
osm_way_id:seq_no
```

例如：

```text
1082024677:8
```

## 3. 输出表

### traffic.trip_matched_points

每个原始轨迹点的匹配结果。

建表逻辑位于：

```text
ensure_result_tables(...)
```

核心字段：

| 字段 | 含义 |
|---|---|
| `id` | 自增主键 |
| `trip_id` | 轨迹 ID |
| `trajectory_point_id` | 原始轨迹点 ID |
| `seq_no` | 当前 trip 内的点序号 |
| `edge_id` | 匹配到的 road edge |
| `distance_to_edge_m` | GPS 点到 road edge 的距离，单位米 |
| `fraction_on_edge` | 匹配点在 edge 上的位置比例，范围约为 0 到 1 |
| `matched_geom` | 投影到道路边上的点 |
| `confidence` | 简单置信度 |
| `is_outlier` | 是否离道路过远或没有匹配候选 |
| `matched_at` | 写入时间 |

约束：

- `UNIQUE (trip_id, seq_no)`
- `trip_id` 外键到 `traffic.trajectories(trip_id)`
- `trajectory_point_id` 外键到 `traffic.trajectory_points(id)`
- `edge_id` 外键到 `traffic.road_edges(edge_id)`

### traffic.trip_matched_edges

轨迹最终形成的道路边序列。

核心字段：

| 字段 | 含义 |
|---|---|
| `id` | 自增主键 |
| `trip_id` | 轨迹 ID |
| `seq_no` | 当前 trip 内的 edge 序号 |
| `edge_id` | 道路边 ID |
| `enter_time` | 第一次进入该 edge 的时间戳 |
| `leave_time` | 离开该 edge 的时间戳 |
| `travel_time_s` | 在该 edge run 上的时间 |
| `length_m` | road edge 长度 |
| `point_count` | 当前连续 edge run 覆盖的轨迹点数 |
| `matched_at` | 写入时间 |

约束：

- `UNIQUE (trip_id, seq_no)`
- `trip_id` 外键到 `traffic.trajectories(trip_id)`
- `edge_id` 外键到 `traffic.road_edges(edge_id)`

## 4. 当前算法流程

### 4.1 创建结果表

脚本启动后先执行：

```python
ensure_result_tables(conn, options.schema)
```

这一步会：

1. 创建 PostGIS 扩展。
2. 创建 `traffic.trip_matched_points`。
3. 创建 `traffic.trip_matched_edges`。
4. 创建普通索引和空间索引。
5. 创建外键约束。

如果指定：

```bash
--truncate-results
```

会先清空两张结果表。

### 4.2 选择测试轨迹

默认从 `traffic.trajectories` 里选 100 条轨迹：

```python
select_trip_ids(conn, options)
```

默认会过滤：

```text
10 <= point_count <= 300
```

这样可以避免首轮测试选到太短或太长的轨迹。

### 4.3 候选路段召回

对每个轨迹点，用 PostGIS 召回附近道路边：

```sql
ST_DWithin(p.geom::geography, e.geom::geography, :search_radius_m)
```

默认参数：

```text
search_radius_m = 60
max_candidates = 5
```

每个点最多保留 5 条候选 edge，并计算：

- 点到 edge 的距离：`ST_Distance`
- 点在 edge 上的位置比例：`ST_LineLocatePoint`
- 投影到 edge 上的点：`ST_LineInterpolatePoint`

代码位置：

```python
fetch_candidates_for_trip(...)
```

### 4.4 Viterbi 路径选择

候选召回之后，脚本对每条轨迹运行一个轻量 Viterbi。

代码位置：

```python
run_viterbi(...)
run_viterbi_segment(...)
```

每个 GPS 点是一层候选状态，每个候选 edge 是一个状态。算法目标是选出总代价最低的一条候选序列。

总代价由两部分构成：

```text
总成本 = 观测成本 + 转移成本
```

#### 观测成本

观测成本来自 GPS 点到道路边的距离：

```python
candidate.distance_m / gps_sigma_m
```

默认：

```text
gps_sigma_m = 20
```

距离越近，成本越低。

#### 转移成本

转移成本衡量相邻两个匹配状态是否合理。

当前规则：

1. 如果前后点在同一条 edge 上，成本最低。
2. 如果前一个 edge 的 `target` 等于后一个 edge 的 `source`，说明拓扑方向连续，成本较低。
3. 如果两个 edge 共享任意 road node，说明空间拓扑相邻，成本中等。
4. 如果不相邻，则按两个匹配点之间的球面距离给惩罚。

代码位置：

```python
transition_cost(...)
```

默认参数：

```text
transition_weight = 0.7
transition_scale_m = 120
```

### 4.5 outlier 判断

当前 outlier 逻辑比较简单：

1. 没有召回到任何候选 edge 的点，记为 outlier。
2. 匹配距离大于 `outlier_distance_m` 的点，记为 outlier。

默认：

```text
outlier_distance_m = 80
```

### 4.6 生成 edge 序列

点级匹配完成后，脚本按 `seq_no` 遍历匹配点。

连续匹配到同一条 `edge_id` 的点会合并成一个 edge run，写入：

```text
traffic.trip_matched_edges
```

代码位置：

```python
build_edge_rows(...)
```

当前只合并连续相同 edge，不会自动补齐两个非相邻 edge 之间缺失的路由。

## 5. 使用方法

创建结果表并匹配 100 条轨迹：

```bash
python3 scripts/map_match_trajectories.py \
  --trip-limit 100 \
  --min-points 10 \
  --max-points 300 \
  --truncate-results
```

只追加或更新某批测试结果，不清空旧结果：

```bash
python3 scripts/map_match_trajectories.py \
  --trip-limit 100 \
  --min-points 10 \
  --max-points 300
```

扩大候选搜索半径：

```bash
python3 scripts/map_match_trajectories.py \
  --search-radius-m 100 \
  --max-candidates 8
```

## 6. 当前测试结果

本次已经在本地数据库执行：

```bash
python3 scripts/map_match_trajectories.py \
  --trip-limit 100 \
  --min-points 10 \
  --max-points 300 \
  --truncate-results
```

结果：

```text
selected_trips: 100
points: 6641
matched_points: 6570
outliers: 71
matched_edges: 5429
```

落表统计：

```text
traffic.trip_matched_points: 6641 rows, 100 trips
traffic.trip_matched_edges: 5429 rows, 100 trips
avg distance_to_edge_m: 7.49
```

示例点级结果：

```text
trip_id=103000001 seq_no=0 edge_id=1082024677:8 distance=3.84m confidence=0.825
trip_id=103000001 seq_no=1 edge_id=1082024676:24 distance=2.03m confidence=0.903
trip_id=103000001 seq_no=2 edge_id=573770459:1 distance=7.54m confidence=0.686
```

## 7. 当前实现的局限

当前实现是“初版可用”的路网匹配，不是完整导航级路径恢复。

主要局限：

1. 没有真正做道路网络最短路。
2. 两个不相邻 edge 之间不会自动补齐中间缺失路段。
3. 单行道方向只通过 `source -> target` 的轻量规则间接体现，没有严格约束。
4. 没有结合车辆速度、时间间隔、转弯惩罚、道路等级偏好。
5. 没有按 GPS 点质量动态调整搜索半径。
6. 当前 `trip_matched_edges` 是连续匹配 edge run，不等价于完整可行驶路径。

## 8. 后续优化方向

### 8.1 引入真正的路由距离

当前转移成本主要看 edge 是否相邻，以及匹配点之间的直线距离。

后续应改为：

```text
转移成本 = abs(路网最短路距离 - GPS 观测距离)
```

可选实现：

- 使用 PostGIS + pgRouting。
- 使用 OSRM。
- 使用 Valhalla。
- 在 Python 中构建 NetworkX 路网图，仅用于中小范围实验。

这一步会显著提升复杂路口、高架桥、平行道路场景下的准确率。

### 8.2 补齐缺失路段

当前 `trip_matched_edges` 只记录 GPS 点实际命中的 edge。

如果两个连续匹配点分别落在 edge A 和 edge D，中间真实经过 B、C，当前不会自动补齐。

后续应在相邻匹配点之间执行路径恢复：

```text
edge A -> edge B -> edge C -> edge D
```

然后把完整边序列写入 `trip_matched_edges`。

### 8.3 严格处理单行和转向限制

目前 `oneway` 字段没有被严格应用。

后续应：

- 对单行道禁止反向转移。
- 对 `oneway = true` 的 edge 只允许 `source -> target`。
- 处理 `junction=roundabout`。
- 如果路网数据补充了 turn restriction，可以加入转向限制。

### 8.4 融合速度和时间

当前算法主要依赖几何距离。

后续可以加入速度约束：

```text
可行速度 = 路网距离 / 时间间隔
```

如果可行速度明显超过合理上限，例如城市道路 120 km/h，则降低该转移概率。

可以使用：

- GPS 点自带 `speed`。
- OSM `maxspeed`。
- 道路类型默认速度，例如 primary、secondary、residential。

### 8.5 更完整的 HMM 参数化

当前实现是轻量 Viterbi。

后续可以升级为标准 HMM map matching：

- emission probability：GPS 误差服从高斯分布。
- transition probability：路网距离和观测距离的差值服从指数分布。
- Viterbi：求最大后验路径。

这样参数更容易解释，也更接近 OSRM / Valhalla / Barefoot 的思路。

### 8.6 分块和并行

当前脚本是单进程逐 trip 处理。

后续处理百万级轨迹时，需要：

- 按 trip_id 分批。
- 多进程并行。
- 每批提交事务。
- 失败 trip 单独记录。
- 支持断点续跑。

建议新增运行批次表：

```text
traffic.map_matching_runs
```

记录参数、开始时间、结束时间、成功 trip 数、失败 trip 数和质量指标。

### 8.7 质量评估表

当前只打印简单汇总。

后续可新增：

```text
traffic.trip_matching_quality
```

建议字段：

- `trip_id`
- `point_count`
- `matched_point_count`
- `outlier_count`
- `avg_distance_to_edge_m`
- `p95_distance_to_edge_m`
- `matched_edge_count`
- `matched_length_m`
- `status`
- `error_message`

这样可以筛掉低质量匹配结果，避免污染后续路径聚类。

### 8.8 和 OSRM / Valhalla 对接

如果要达到生产级路径恢复，建议接入 OSRM 或 Valhalla。

推荐路径：

1. 使用黑龙江或哈尔滨 OSM PBF 建图。
2. 启动 OSRM / Valhalla 服务。
3. 对抽样轨迹调用 map matching API。
4. 将外部引擎返回的 edge / geometry 和本地 `traffic.road_edges` 做关联。
5. 对比当前轻量算法和外部引擎结果，评估差异。

当前脚本仍然有价值：

- 可以作为本地 baseline。
- 可以在没有外部服务时快速生成初版结果。
- 可以为后续路径聚类提供第一版输入。

## 9. 推荐下一步

建议下一阶段按这个顺序推进：

1. 新增 `traffic.trip_matching_quality`，把每条 trip 的匹配质量落表。
2. 为 `trip_matched_edges` 增加完整路径补齐逻辑。
3. 引入 pgRouting 或 OSRM，替换当前直线距离转移成本。
4. 抽样可视化 20 条轨迹，对比原始点、匹配点和匹配 edge。
5. 再扩大到 1 万条轨迹，观察性能和质量分布。

