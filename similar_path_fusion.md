# **一、总体实现架构**

整个模块建议拆成这几个阶段：

```
原始轨迹点
   ↓
地图匹配（Map Matching）
   ↓
路段序列生成
   ↓
按场景分桶（OD / 时间 / 车型）
   ↓
相似度计算
   ↓
路径聚类
   ↓
原型路径提取
   ↓
统计摘要生成
   ↓
路径模式表 / 向量表 / 检索服务
```

# **二、数据库表设计**

建议至少有这 6 张表。

## **1. 原始轨迹表**

你已经有了。

### **`traffic.trajectories`**

```
CREATE TABLE IF NOT EXISTS traffic.trajectories (
    trip_id BIGINT PRIMARY KEY,
    devid BIGINT,
    start_time BIGINT,
    end_time BIGINT,
    point_count INT,
    start_geom geometry(Point, 4326),
    end_geom geometry(Point, 4326)
);
```

### **`traffic.trajectory_points`**

```
CREATE TABLE IF NOT EXISTS traffic.trajectory_points (
    id BIGSERIAL PRIMARY KEY,
    trip_id BIGINT NOT NULL,
    devid BIGINT,
    tms BIGINT NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    speed DOUBLE PRECISION,
    geom geometry(Point, 4326)
);
```

## **2. 地图匹配结果表**

### **`traffic.trip_matched_edges`**

一条轨迹会映射成多个路段。

```
CREATE TABLE IF NOT EXISTS traffic.trip_matched_edges (
    id BIGSERIAL PRIMARY KEY,
    trip_id BIGINT NOT NULL,
    seq_no INT NOT NULL,
    edge_id BIGINT NOT NULL,
    enter_time BIGINT,
    leave_time BIGINT,
    length_m DOUBLE PRECISION,
    travel_time_s DOUBLE PRECISION
);
```

索引建议：

```
CREATE INDEX IF NOT EXISTS idx_tme_trip_id
ON traffic.trip_matched_edges(trip_id);

CREATE INDEX IF NOT EXISTS idx_tme_trip_seq
ON traffic.trip_matched_edges(trip_id, seq_no);

CREATE INDEX IF NOT EXISTS idx_tme_edge_id
ON traffic.trip_matched_edges(edge_id);
```

## **3. 轨迹场景分桶表**

### **`traffic.trip_buckets`**

用于记录一条轨迹属于哪个 OD / 时间桶。

```
CREATE TABLE IF NOT EXISTS traffic.trip_buckets (
    trip_id BIGINT PRIMARY KEY,
    origin_zone TEXT,
    destination_zone TEXT,
    time_bucket TEXT,
    vehicle_type TEXT,
    weekday_flag BOOLEAN
);
```

## **4. 路径模式表**

这是最关键的一张。

### **`traffic.path_patterns`**

```
CREATE TABLE IF NOT EXISTS traffic.path_patterns (
    pattern_id BIGSERIAL PRIMARY KEY,
    origin_zone TEXT,
    destination_zone TEXT,
    time_bucket TEXT,
    vehicle_type TEXT,

    trajectory_count INT NOT NULL,
    share DOUBLE PRECISION,

    avg_time DOUBLE PRECISION,
    time_std DOUBLE PRECISION,
    avg_distance DOUBLE PRECISION,
    distance_std DOUBLE PRECISION,

    prototype_trip_id BIGINT,
    prototype_edges JSONB,
    consensus_edges JSONB,

    label TEXT,
    summary TEXT,

    created_at TIMESTAMP DEFAULT NOW()
);
```

## **5. 轨迹到模式映射表**

### **`traffic.trip_pattern_map`**

```
CREATE TABLE IF NOT EXISTS traffic.trip_pattern_map (
    trip_id BIGINT PRIMARY KEY,
    pattern_id BIGINT NOT NULL REFERENCES traffic.path_patterns(pattern_id),
    similarity_score DOUBLE PRECISION
);
```

## **6. 模式向量表（可选，但强烈推荐）**

如果后面要做相似路径检索 / LLM RAG，可以加。

### **`traffic.path_pattern_embeddings`**

如果你用 `pgvector`：

```
CREATE EXTENSION IF NOT EXISTS vector;
```

```
CREATE TABLE IF NOT EXISTS traffic.path_pattern_embeddings (
    pattern_id BIGINT PRIMARY KEY REFERENCES traffic.path_patterns(pattern_id),
    embedding vector(128)
);
```

# **三、算法流程设计**

## **阶段 1：轨迹预处理**

输入：

* `trajectory_points`

输出：

* 清洗后的轨迹
* 每条轨迹的时间、长度、起终点

### **任务**

1. 过滤点数太少的轨迹
2. 过滤跨度太短的轨迹
3. 去掉异常速度点
4. 计算总距离、总时间

## **阶段 2：地图匹配**

输入：

* 原始轨迹点

输出：

* `trip_matched_edges`

### **推荐做法**

* 优先接 OSRM / Valhalla map matching
* **输出每条轨迹的 **`edge_id` 序列

例如：

```
trip_id=1001
[12, 35, 41, 88, 102]
```

## **阶段 3：场景分桶**

输入：

* `trajectories`
* `trip_matched_edges`

输出：

* `trip_buckets`

### **分桶维度**

1. `origin_zone`
2. `destination_zone`
3. `time_bucket`
4. `vehicle_type (暂时没有)`

```
origin_zone = grid_102
destination_zone = grid_355
time_bucket = weekday_morning_peak
vehicle_type = car
```

这样你后续在每个桶里聚类，不会把不相关路径混在一起。

## **阶段 4：相似度计算**

这里建议“两阶段”。

### **第一阶段：粗筛**

目标：从大量轨迹里快速找到候选相似路径。

可选方法：

1. 路段集合 Jaccard
2. 路径 embedding cosine similarity
3. MinHash / LSH（超大规模时）

### **第二阶段：精判**

目标：真正判断两条路径是否足够相似。

可选方法：

1. 路段序列编辑距离
2. LCS（最长公共子序列）
3. DTW（如果还是原始点序列）

## **阶段 5：聚类**

### **推荐方案**

优先：

* `HDBSCAN`
* `DBSCAN`

备选：

* 层次聚类

如果用 embedding 空间，可先做：

* `UMAP` 降维（可选）
* `HDBSCAN` 聚类

输出结果是：

```
trip_id -> cluster_id
```

## **阶段 6：模式提取**

对每个 cluster，提取：

### **1. 原型路径**

推荐：

* **medoid**：簇内最能代表大家的一条真实轨迹
* **consensus_edges**：高频公共路段

### **2. 统计信息**

* 轨迹数
* 占比
* 平均耗时
* 耗时波动
* 平均距离
* 稳定性

### **3. 标签**

例如：

* stable_commute_route
* detour_route
* highway_preferred_route

## **阶段 7：入库与服务化**

把结果写入：

* `path_patterns`
* `trip_pattern_map`
* `path_pattern_embeddings`

然后上层系统可用来做：

1. 相似路径检索
2. 路径推荐
3. 路径解释
4. LLM RAG

# **四、Python 工程骨架**

下面给你一版推荐目录结构。

```
traffic_path_fusion/
├── config/
│   └── settings.py
├── db/
│   ├── pg.py
│   └── sql/
├── preprocess/
│   ├── clean.py
│   ├── bucket.py
│   └── stats.py
├── matching/
│   ├── osrm_client.py
│   └── edge_sequence.py
├── similarity/
│   ├── jaccard.py
│   ├── lcs.py
│   ├── edit_distance.py
│   └── embedding.py
├── clustering/
│   ├── hdbscan_cluster.py
│   └── assign.py
├── pattern/
│   ├── prototype.py
│   ├── consensus.py
│   ├── summarize.py
│   └── label.py
├── pipeline/
│   ├── run_matching.py
│   ├── run_bucketing.py
│   ├── run_clustering.py
│   └── run_pattern_build.py
└── main.py
```

## **1. 读取某个桶内轨迹**

```
def load_trips_in_bucket(conn, origin_zone, destination_zone, time_bucket, vehicle_type):
    """
    从数据库中加载某个场景桶内的轨迹 edge 序列
    返回:
        [
            {"trip_id": 1, "edges": [12, 35, 41, 88], "travel_time": 820, "distance": 10230},
            ...
        ]
    """
    pass
```

## **2. 路径相似度**

```
def jaccard_similarity(edges_a, edges_b):
    set_a = set(edges_a)
    set_b = set(edges_b)
    if not set_a and not set_b:
        return 1.0
    return len(set_a & set_b) / len(set_a | set_b)
```

```
def lcs_length(seq1, seq2):
    n, m = len(seq1), len(seq2)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            if seq1[i - 1] == seq2[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
            else:
                dp[i][j] = max(dp[i - 1][j], dp[i][j - 1])
    return dp[n][m]
```

```
def lcs_similarity(seq1, seq2):
    if not seq1 and not seq2:
        return 1.0
    lcs = lcs_length(seq1, seq2)
    return lcs / max(len(seq1), len(seq2))
```

## **3. 聚类入口**

```
def cluster_trips(trips, similarity_threshold=0.8):
    """
    trips: [{"trip_id": ..., "edges": [...]}, ...]
    返回:
        {trip_id: cluster_id}
    """
    pass
```

第一版你甚至可以不马上上 HDBSCAN，

先用一个简单的“阈值联通聚类”版本跑通。

## **4. 提取原型路径**

```
def select_medoid_trip(trips, sim_func):
    """
    从一个簇中选出 medoid：
    与其他轨迹平均相似度最高的那条
    """
    best_trip = None
    best_score = -1

    for trip_a in trips:
        score = 0.0
        for trip_b in trips:
            if trip_a["trip_id"] == trip_b["trip_id"]:
                continue
            score += sim_func(trip_a["edges"], trip_b["edges"])
        if score > best_score:
            best_score = score
            best_trip = trip_a

    return best_trip
```

## **6. 生成模式摘要**

```
def summarize_pattern(trips, prototype_trip, consensus_edges):
    times = [trip["travel_time"] for trip in trips]
    dists = [trip["distance"] for trip in trips]

    return {
        "trajectory_count": len(trips),
        "avg_time": sum(times) / len(times),
        "avg_distance": sum(dists) / len(dists),
        "prototype_trip_id": prototype_trip["trip_id"],
        "prototype_edges": prototype_trip["edges"],
        "consensus_edges": consensus_edges,
    }
```

# **五、第一版最小可行实现路线**

不要一开始就把所有东西都做满。

建议按下面顺序推进。

## **MVP-1：先做规则版融合**

### **输入**

* 每条轨迹的 edge 序列

### **流程**

1. 按 OD + 时间段分桶
2. 桶内计算 Jaccard / LCS
3. 相似度超过阈值就归到一组
4. 每组提 medoid 和统计值
5. **写入 **`path_patterns`

### **优点**

* 快
* 可解释
* 马上能用

## **MVP-2：再加 embedding**

### **做法**

对每条轨迹做 embedding：

* 简单版：路段 ID 频次向量 / TF-IDF
* 进阶版：Transformer / Node2Vec / route2vec

然后：

1. embedding 检索粗筛
2. LCS 精判
3. 聚类
4. **写 **`path_pattern_embeddings`

## **MVP-3：最后接 LLM / RAG**

检索逻辑变成：

```
用户请求
  ↓
生成场景条件（OD / 时间 / 车型）
  ↓
检索 path_patterns
  ↓
返回主模式 + 备选模式 + 解释
```

# **六、你现在最值得先实现的模块**

如果我帮你排优先级，我会建议你先做这 4 个：


# 1. `trip_matched_edges`生成

没有它，后面都不稳。

### **2. 分桶逻辑**

`origin_zone + destination_zone + time_bucket`

### **3. 相似度函数**

先上 `Jaccard + LCS`

### **4. 模式入库**

`path_patterns`

这 4 个做完，你就已经有一个可用的“相似路径融合系统”了。
