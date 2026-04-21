# **一、整体关系图（核心版）**

```
┌──────────────────────┐
│   traffic.road_nodes │
├──────────────────────┤
│ node_id (PK)         │
│ geom                 │
│ ...                  │
└─────────┬────────────┘
          │
          │ source / target
          │
┌─────────▼────────────┐
│   traffic.road_edges │
├──────────────────────┤
│ edge_id (PK)         │
│ source (FK->node_id) │
│ target (FK->node_id) │
│ name                 │
│ highway              │
│ oneway               │
│ length_m             │
│ geom(LineString)     │
└─────────┬────────────┘
          │
          │ 被匹配到
          │
┌─────────▼────────────────────┐
│ traffic.trip_matched_points  │
├──────────────────────────────┤
│ id (PK)                      │
│ trip_id (FK)                 │
│ seq_no                       │
│ edge_id (FK->road_edges)     │
│ distance_to_edge_m           │
│ fraction_on_edge             │
│ confidence                   │
│ is_outlier                   │
└─────────┬────────────────────┘
          │
          │ 聚合形成
          │
┌─────────▼────────────────────┐
│ traffic.trip_matched_edges   │
├──────────────────────────────┤
│ id (PK)                      │
│ trip_id (FK)                 │
│ seq_no                       │
│ edge_id (FK->road_edges)     │
│ enter_time                   │
│ leave_time                   │
│ travel_time_s                │
│ length_m                     │
└──────────────────────────────┘


┌──────────────────────┐
│  traffic.trajectories│
├──────────────────────┤
│ trip_id (PK)         │
│ devid                │
│ start_time           │
│ end_time             │
│ point_count          │
│ start_geom           │
│ end_geom             │
│ ...                  │
└─────────┬────────────┘
          │
          │ 1:N
          │
┌─────────▼────────────┐
│traffic.trajectory_points│
├──────────────────────┤
│ id (PK)              │
│ trip_id (FK)         │
│ seq_no               │
│ devid                │
│ tms                  │
│ lat/lon              │
│ speed                │
│ geom(Point)          │
└──────────────────────┘
```

# **二、每张表的职责**

## **1. `road_nodes`**

### **含义**

路网拓扑节点。

### **它不是：**

* POI 点
* 出租车轨迹点
* 道路名字点

### **它是：**

* 道路的连接点
* 路网图中的 node

### **作用**

* 路由图
* 边连接关系
* 后续最短路 / 转移计算

## **2. `road_edges`**

### **含义**

道路边，也就是你真正的“街道片段”。

### **它保存：**

* 街道名
* 道路等级
* 单行属性
* 几何形状

### **这是你后面最重要的一张表之一**

因为它直接支撑：

* 哪条街利用率高
* 起终点在哪条路上
* map matching 候选召回
* 路径恢复

## **3. `trajectories`**

### **含义**

轨迹主表，一条 trip 一行。

### **用处**

* 管理轨迹级元数据
* 快速过滤轨迹
* 起终点/时间检索
* 后面做聚类、pattern 建模的输入入口

## **4. `trajectory_points`**

### **含义**

原始轨迹点表。

### **这是事实明细表**

所有精细分析都从它开始：

* 地图匹配
* 停留点检测
* 速度分析
* 时空回放

## **5. `trip_matched_points`**

### **含义**

每个原始轨迹点匹配到哪条道路边。

### **它的意义**

这是“观测点 → 路网”的桥梁。

例如：

```
trajectory_point(seq=10) -> edge_id=2356
```

这个设计很关键，因为它能让你：

* 判断点到底落在哪条路上
* 统计偏差距离
* 评估 map matching 质量

## **6. `trip_matched_edges`**

### **含义**

一条轨迹最终被还原成的道路边序列。

例如：

```
trip_id=1001
[edge_12, edge_35, edge_41, edge_88]
```

### **这张表是你后面所有“路径级分析”的核心**

比如：

* 哪些街道利用率高
* 高频路径
* 相似路径融合
* 轨迹 embedding
* 路径推荐
