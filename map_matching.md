如果你现在还没做 map matching，也可以先做一个简化版：

```
原始轨迹点
   ↓
轨迹简化 / 分桶
   ↓
几何相似度 / embedding
   ↓
聚类
   ↓
模式提取
```

但长期一定建议走“**路段序列化**”路线。

## **一、先定目标：你要什么输出**

不要只停留在“把点吸附到路上”。

建议你的 map matching 输出至少有 3 层：

### **1. 点级结果**

每个 GPS 点匹配到哪条路段、偏移多远。

例如：

* `trip_id`
* `seq_no`
* `raw_geom`
* `matched_edge_id`
* `matched_geom`
* `distance_to_edge_m`
* `confidence`

### **2. 轨迹级结果**

整条轨迹对应的**路段序列**。

例如：

* `trip_id`
* `edge_sequence = [12, 35, 41, 88]`
* `matched_length_m`
* `matched_time_s`
* `match_status`

### **3. 路径级结果**

轨迹变成可分析的路网行为。

例如：

* 经过了哪些街道
* 每段停留多久
* 哪些点被判为异常点
* 轨迹是否被拆成多个子段

OSRM 的 Match service 本身就会把 GPS 点匹配到最合理的路网上，并且在时间跨度过大或转移不合理时可能拆成多个子轨迹；无法成功匹配的离群点也可能被移除。

## **二、总体设计：建议分 4 层**

### **第 1 层：原始轨迹层**

你已经有了：

* `trajectories`
* `trajectory_points`

这里要补两个动作：

#### **1. 轨迹清洗**

* 删除重复点
* 删除速度明显异常点
* 删除时间倒序点
* 删除经纬度越界点
* 点太少的轨迹直接丢弃

#### **2. 轨迹切分**

有些轨迹虽然同属一个 trip，但中间可能：

* 长时间停车
* 断点太久
* GPS 丢失太久

建议按阈值切段，例如：

* 相邻点时间差 > 5 分钟，切段
* 相邻点直线跳变 > 2 km，切段

OSRM 文档也提到，时间戳的大跳变和不合理转移会导致 trace split。

### **第 2 层：候选路段层**

这是 map matching 的第一步，不是直接算整条路，而是先给每个点找一小撮“可能的路段”。

#### **设计思路**

对每个 GPS 点，用空间索引召回半径内的候选路段：

* 半径可先设 30m / 50m / 100m
* 候选数控制在 3~10 条

如果你自己做候选召回，PostGIS 很适合干这件事。`ST_DWithin()` 是典型的“范围内候选召回”函数，而且官方文档明确说它是 index-aware，和 GiST 空间索引一起用时能显著减少扫描量。** **

#### **候选表建议**

可以建：

```
traffic.mm_candidates
```

字段例如：

* `trip_id`
* `seq_no`
* `edge_id`
* `distance_m`
* `fraction_on_edge`
* `heading_diff`
* `candidate_rank`

这里的 `fraction_on_edge` 可以用 `ST_LineLocatePoint` 一类函数辅助算点在线段上的投影位置。

### **第 3 层：序列级匹配层**

这才是 map matching 的核心。

#### **最重要的原则**

**不要把每个点单独吸附到最近路段。**

因为最近路段不一定是对的。

真正要找的是：

一整串 GPS 点，对应哪一串道路最可能。

现代 map matching 通常用 **HMM（隐马尔可夫模型）+ Viterbi**。Valhalla 的 Meili 文档明确说明它就是基于 Newson & Krumm 2009 的 HMM 思路：每个 GPS 点对应若干候选路段，最后求最可能的候选序列。** **

#### **这层会综合两类概率**

##### **1. 发射概率**

“这个点属于这条路段的可能性”

常见特征：

* 点到路段距离越近越好
* 航向越接近越好
* 速度和道路类型是否合理

##### **2. 转移概率**

“从上一个点匹配到的路段，转到当前候选路段是否合理”

常见特征：

* 路网上最短路径长度 vs GPS 直线位移是否接近
* 所需速度是否合理
* 时间间隔内是否走得到
* 是否违反单行/禁转/道路方向

### **第 4 层：结果层**

最终把匹配结果回写数据库，供后续：

* 街道利用率统计
* 路径聚类
* 路径模式融合
* 轨迹 embedding
* LLM/RAG 检索

建议至少建两张表。

#### **表 1：点级匹配结果**

```
traffic.trip_matched_points
```

字段建议：

* `trip_id`
* `seq_no`
* `edge_id`
* `distance_to_edge_m`
* `fraction_on_edge`
* `is_outlier`
* `confidence`

#### **表 2：路段序列结果**

```
traffic.trip_matched_edges
```

字段建议：

* `trip_id`
* `seq_no`
* `edge_id`
* `enter_time`
* `leave_time`
* `length_m`
* `travel_time_s`

你后面做“哪条街利用率高”，主要就是基于这张表统计。

## **三、到底选什么实现方案**

我建议你按“三阶段”推进。

### **方案 A：先接现成引擎，最快落地**

这是我最推荐的第一版。

#### **优先推荐**

* **OSRM Match service**
* **Valhalla Meili**

OSRM 的 Match service 就是专门做 map matching 的，能处理 outlier、trace split、时间戳信息。

Valhalla 的 map matching 也很成熟，而且文档把底层 HMM 思路讲得更清楚。** **

#### **对你怎么用**

做一个 `matching_service` 模块：

* 从 PG 取一条轨迹点列
* 调 OSRM/Valhalla API
* 把返回的 matched geometry / edge sequence 写回 PG

这样你先不自己造轮子。

## **四、你的项目里推荐的数据库设计**

建议新增这几张表。

### **1. 路网表**

```
traffic.road_edges
traffic.road_nodes
```

`road_edges` 至少包括：

* `edge_id`
* `source`
* `target`
* `name`
* `road_type`
* `oneway`
* `maxspeed`
* `length_m`
* `geom`

### **2. 匹配点表**

```
traffic.trip_matched_points
```

### **3. 匹配边表**

```
traffic.trip_matched_edges
```

### **4. 匹配任务表**

```
traffic.match_jobs
```

记录：

* `trip_id`
* `status`
* `engine`
* `created_at`
* `finished_at`
* `error_message`

这样你后面批处理和失败重试都方便。

## **五、工程实现框架**

推荐你做成这几个模块：

```
matching/
├── fetch_trips.py         # 从 PG 取轨迹
├── preprocess.py         # 清洗、切段
├── osrm_client.py        # 调 OSRM match
├── valhalla_client.py    # 调 Valhalla match
├── parser.py             # 解析返回结果
├── writer.py             # 写回 PG
└── evaluator.py          # 质量评估
```

主流程：

```
读取 trip
→ 清洗
→ 切段
→ 调 matching engine
→ 解析 edge sequence
→ 写 trip_matched_points / trip_matched_edges
→ 标记任务状态
```

## **六、匹配质量怎么评估**

这一步别省。

建议定义几类指标：

### **1. 匹配成功率**

* 成功匹配的 trip 数 / 总 trip 数

### **2. 点保留率**

* 被成功匹配的点数 / 原始点数

### **3. 平均点到路距离**

* 越小越好

### **4. 子轨迹分裂率**

* 被拆成多段的比例

### **5. 人工抽样检查（暂时忽略）**

挑几十条轨迹在地图上看：

* 是否跳路
* 是否串到平行路
* 是否错上高架

## **七、当前代码落地情况**

当前已按上面的工程框架实现基础库：

```
libs/map_matching/
├── types.py             # 轨迹点、轨迹、点级匹配、边级匹配、轨迹级匹配结果数据结构
├── geometry.py          # 距离、方位角、RDP 简化、网格分桶
├── fetch_trips.py       # 从 DB-API/PostgreSQL 连接读取 trajectory_points
├── candidates.py        # 基于 ST_DWithin 的候选路段召回 SQL
├── preprocess.py        # 清洗、排序、去重、异常速度过滤、断点切段
├── pipeline.py          # 简化版 geometry/grid/embedding/cluster 流程
├── osrm_client.py       # OSRM Match service HTTP 客户端
├── valhalla_client.py   # Valhalla trace_attributes HTTP 客户端
├── parser.py            # OSRM / Valhalla 返回结果解析
├── evaluator.py         # 匹配质量指标
├── writer.py            # trip_matched_points / trip_matched_edges 写库行构造
└── service.py           # 统一服务编排入口
```

当前 Django 服务入口：

```
GET  /api/processing/map-matching/preprocess/
POST /api/processing/map-matching/preprocess/

GET  /api/processing/map-matching/match/
POST /api/processing/map-matching/match/

GET  /api/processing/map-matching/simplified/
POST /api/processing/map-matching/simplified/
```

### **1. 预处理服务**

`/api/processing/map-matching/preprocess/` 负责：

* 按 `tms` 排序
* 经纬度合法性检查
* 重复点删除
* 异常速度点删除
* 按时间断点和空间跳变切段

请求示例：

```json
{
  "trajectories": [
    {
      "trip_id": 1,
      "points": [
        {"seq_no": 0, "lat": 30.0, "lon": 104.0, "tms": 1},
        {"seq_no": 1, "lat": 30.001, "lon": 104.001, "tms": 61}
      ]
    }
  ],
  "options": {
    "min_points": 2,
    "max_speed_mps": 60.0,
    "max_time_gap_s": 300,
    "max_jump_distance_m": 2000.0
  }
}
```

返回内容包括：

* `segments`：清洗和切分后的轨迹段
* `reports`：每条原始轨迹的清洗报告

### **2. 统一匹配服务**

`/api/processing/map-matching/match/` 是推荐入口，支持三种 engine：

* `simplified`：本地简化版，不依赖外部服务
* `osrm`：调用外部 OSRM Match service
* `valhalla`：调用外部 Valhalla trace_attributes

本地简化版请求：

```json
{
  "trajectories": [
    {
      "trip_id": 1,
      "points": [
        {"lat": 30.0, "lon": 104.0, "tms": 1},
        {"lat": 30.001, "lon": 104.001, "tms": 61}
      ]
    }
  ],
  "options": {
    "engine": "simplified",
    "preprocess": true
  }
}
```

OSRM 请求需要传入已部署的 OSRM 服务地址：

```json
{
  "trajectories": [
    {
      "trip_id": 1,
      "points": [
        {"lat": 30.0, "lon": 104.0, "tms": 1},
        {"lat": 30.001, "lon": 104.001, "tms": 61}
      ]
    }
  ],
  "options": {
    "engine": "osrm",
    "engine_base_url": "http://127.0.0.1:5000",
    "osrm_profile": "driving",
    "preprocess": true
  }
}
```

Valhalla 请求需要传入已部署的 Valhalla 服务地址：

```json
{
  "trajectories": [
    {
      "trip_id": 1,
      "points": [
        {"lat": 30.0, "lon": 104.0, "tms": 1},
        {"lat": 30.001, "lon": 104.001, "tms": 61}
      ]
    }
  ],
  "options": {
    "engine": "valhalla",
    "engine_base_url": "http://127.0.0.1:8002",
    "valhalla_costing": "auto",
    "preprocess": true
  }
}
```

### **3. 当前限制**

* `simplified` engine 仍然不是严格路网 map matching，只输出简化点、网格序列、embedding、聚类和模式。
* `osrm` / `valhalla` engine 已封装客户端和解析器，但需要你本地或服务器上先部署对应路网服务。
* 当前 `writer.py` 先提供写库 SQL 和行构造函数，还没有直接绑定 Django ORM 或指定 PostgreSQL 连接。
* `traffic.match_jobs` 任务表和批处理重试机制还没有落库实现，下一步可以继续补 Django model 或独立 PostgreSQL writer。

## **八、哈尔滨 OSM 街道路网入库**

当前新增独立脚本：

```text
scripts/download_harbin_osm_roads.py
```

脚本能力：

* 从 Overpass API 下载哈尔滨 OSM `highway` 数据。
* 支持行政区查询，也支持 `bbox` 分块查询。
* 解析 OSM node / way。
* 将道路 way 拆成相邻节点之间的 edge。
* 自动创建 PostGIS 表和空间索引。
* 写入：
  * `traffic.road_nodes`
  * `traffic.road_edges`

默认写入字段：

`traffic.road_nodes`：

* `osm_node_id`
* `lon`
* `lat`
* `geom`
* `tags`
* `updated_at`

`traffic.road_edges`：

* `edge_id`
* `osm_way_id`
* `seq_no`
* `source`
* `target`
* `name`
* `road_type`
* `oneway`
* `maxspeed`
* `length_m`
* `geom`
* `tags`
* `updated_at`

本次已成功下载并导入哈尔滨市中心 bbox：

```bash
python3 scripts/download_harbin_osm_roads.py \
  --download-only \
  --bbox 45.70,126.50,45.82,126.75

python3 scripts/download_harbin_osm_roads.py \
  --import-only \
  --truncate
```

导入结果：

```text
traffic.road_nodes: 35442
traffic.road_edges: 41829
```

如果要继续覆盖更大的哈尔滨范围，建议使用多个 bbox 分块导入，避免公共 Overpass API 对大范围查询返回 504 或连接中断。

后续如果要接 OSRM / Valhalla：

* Geofabrik 提供黑龙江 `.osm.pbf`，适合用于 OSRM / Valhalla 建图。
* OSRM 可基于 `.osm.pbf` 执行 `osrm-extract`、`osrm-partition`、`osrm-customize`，然后启动 `osrm-routed`。
* Valhalla 可基于 OSM PBF 构建 tiles，再通过 `trace_attributes` 或 `trace_route` 做路网级 map matching。
* 当前脚本入库的 `traffic.road_edges` 可用于候选路段召回、可视化、基础空间分析，以及后续和 OSRM / Valhalla 匹配结果做关联。
