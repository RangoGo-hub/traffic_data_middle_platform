# 哈尔滨 OSM 道路下载与入库流程

脚本位置：

```bash
scripts/osm_preprocess/download_harbin_osm_roads.py
```

## 问题原因

之前 `road_edges.tags` 有值，而 `road_nodes.tags` 基本为空，主要有两个原因：

1. Overpass 查询先用 `out body` 取道路 `way`，所以 `way.tags` 会完整返回，脚本把它直接写入 `road_edges.tags`。
2. 查询道路子节点时使用的是 `out skel qt`，只返回 node 的骨架字段，例如 `id`、`lat`、`lon`，不会返回 node 自身 tags。
3. 即使改成返回 node body，OSM 中大多数道路形状点也没有自己的 tags；道路属性通常挂在 `way` 上，而不是挂在每一个 node 上。

因此，原逻辑中的 `road_nodes.tags = node.get("tags", {})` 很容易得到 `{}`。

## 本次修改

脚本已做两处修改：

1. Overpass 子节点查询从 `out skel qt` 改为 `out body qt`，保留 node 自身 tags。
2. 解析道路时，把每个 node 关联到的道路 way 摘要写入 `road_nodes.tags`：

```json
{
  "_road_refs": [
    {
      "osm_way_id": 350525502,
      "highway": "secondary",
      "junction": "roundabout"
    }
  ],
  "_road_types": ["secondary"],
  "_road_names": ["示例路名"],
  "_incident_way_count": 1
}
```

如果 node 自身原本有 OSM tags，也会保留在同一个 JSON 对象中。

## 流程

1. 生成 Overpass 查询。

   默认按哈尔滨市行政区查询：

   ```overpass
   area["boundary"="administrative"]["name"="哈尔滨市"]->.harbin;
   way["highway"~"..."](area.harbin);
   out body;
   >;
   out body qt;
   ```

   也可以通过 `--bbox south,west,north,east` 改为矩形范围查询。

2. 下载 Overpass JSON。

   默认保存到：

   ```text
   scripts/data/osm/harbin_highways.overpass.json
   ```

3. 解析 OSM elements。

   - `node` 存入节点字典。
   - 带 `highway` 的 `way` 存入道路列表。
   - 每条 `way` 按相邻 node 拆成多个 edge。
   - 每个 edge 继承该 `way` 的 `tags`。
   - 每个 node 汇总其关联道路摘要，写入 `tags`。

4. 创建 PostGIS 结构。

   默认 schema 和表：

   ```text
   traffic.road_nodes
   traffic.road_edges
   ```

   脚本会自动创建 PostGIS 扩展、schema、表和索引。

5. 写入数据库。

   `road_nodes` 使用 `osm_node_id` upsert。

   `road_edges` 使用 `edge_id = osm_way_id:seq_no` upsert。

## 终点

脚本最终落到两张 PostGIS 表。

### traffic.road_nodes

每一行是一个被道路 edge 使用到的 OSM node。

主要字段：

- `osm_node_id`
- `lon`
- `lat`
- `geom`
- `tags`
- `updated_at`

`tags` 现在包含：

- node 自身 OSM tags。
- `_road_refs`：该 node 关联到的道路 way 摘要。
- `_road_types`：关联道路类型集合。
- `_road_names`：关联道路名称集合，有名称时才出现。
- `_incident_way_count`：关联道路 way 数量。

### traffic.road_edges

每一行是一个相邻 OSM node 之间的道路线段。

主要字段：

- `edge_id`
- `osm_way_id`
- `seq_no`
- `source`
- `target`
- `name`
- `road_type`
- `oneway`
- `maxspeed`
- `length_m`
- `geom`
- `tags`
- `updated_at`

`tags` 仍然保存原始 OSM way tags。

## 常用命令

只下载：

```bash
python3 scripts/osm_preprocess/download_harbin_osm_roads.py --download-only
```

按 bbox 只下载：

```bash
python3 scripts/osm_preprocess/download_harbin_osm_roads.py \
  --download-only \
  --bbox 45.70,126.50,45.82,126.75
```

使用已有 JSON 导入，并清空旧表：

```bash
python3 scripts/osm_preprocess/download_harbin_osm_roads.py \
  --import-only \
  --truncate
```

下载并直接导入：

```bash
python3 scripts/osm_preprocess/download_harbin_osm_roads.py
```

