/*
 Navicat Premium Dump SQL

 Source Server         : traffic_admin
 Source Server Type    : PostgreSQL
 Source Server Version : 170009 (170009)
 Source Host           : localhost:5432
 Source Catalog        : traffic_db
 Source Schema         : traffic

 Target Server Type    : PostgreSQL
 Target Server Version : 170009 (170009)
 File Encoding         : 65001

 Date: 19/04/2026 21:40:11
*/


-- ----------------------------
-- Sequence structure for trajectory_points_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "traffic"."trajectory_points_id_seq";
CREATE SEQUENCE "traffic"."trajectory_points_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 9223372036854775807
START 1
CACHE 1;
ALTER SEQUENCE "traffic"."trajectory_points_id_seq" OWNER TO "rango";

-- ----------------------------
-- Sequence structure for trip_matched_edges_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "traffic"."trip_matched_edges_id_seq";
CREATE SEQUENCE "traffic"."trip_matched_edges_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 9223372036854775807
START 1
CACHE 1;
ALTER SEQUENCE "traffic"."trip_matched_edges_id_seq" OWNER TO "rango";

-- ----------------------------
-- Sequence structure for trip_matched_points_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "traffic"."trip_matched_points_id_seq";
CREATE SEQUENCE "traffic"."trip_matched_points_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 9223372036854775807
START 1
CACHE 1;
ALTER SEQUENCE "traffic"."trip_matched_points_id_seq" OWNER TO "rango";

-- ----------------------------
-- Table structure for road_edges
-- ----------------------------
DROP TABLE IF EXISTS "traffic"."road_edges";
CREATE TABLE "traffic"."road_edges" (
  "edge_id" text COLLATE "pg_catalog"."default" NOT NULL,
  "osm_way_id" int8 NOT NULL,
  "seq_no" int4 NOT NULL,
  "source" int8 NOT NULL,
  "target" int8 NOT NULL,
  "name" text COLLATE "pg_catalog"."default",
  "road_type" text COLLATE "pg_catalog"."default",
  "oneway" bool NOT NULL DEFAULT false,
  "maxspeed" text COLLATE "pg_catalog"."default",
  "length_m" float8,
  "geom" geometry(LINESTRING, 4326) NOT NULL,
  "tags" jsonb NOT NULL DEFAULT '{}'::jsonb,
  "updated_at" timestamptz(6) NOT NULL DEFAULT now()
)
;
ALTER TABLE "traffic"."road_edges" OWNER TO "rango";

-- ----------------------------
-- Table structure for road_nodes
-- ----------------------------
DROP TABLE IF EXISTS "traffic"."road_nodes";
CREATE TABLE "traffic"."road_nodes" (
  "osm_node_id" int8 NOT NULL,
  "lon" float8 NOT NULL,
  "lat" float8 NOT NULL,
  "geom" geometry(POINT, 4326) NOT NULL,
  "tags" jsonb NOT NULL DEFAULT '{}'::jsonb,
  "updated_at" timestamptz(6) NOT NULL DEFAULT now()
)
;
ALTER TABLE "traffic"."road_nodes" OWNER TO "rango";

-- ----------------------------
-- Table structure for trajectories
-- ----------------------------
DROP TABLE IF EXISTS "traffic"."trajectories";
CREATE TABLE "traffic"."trajectories" (
  "trip_id" int8 NOT NULL,
  "devid" int8,
  "start_time" int8,
  "end_time" int8,
  "point_count" int4,
  "start_geom" geometry(POINT, 4326),
  "end_geom" geometry(POINT, 4326)
)
;
ALTER TABLE "traffic"."trajectories" OWNER TO "rango";

-- ----------------------------
-- Table structure for trajectory_points
-- ----------------------------
DROP TABLE IF EXISTS "traffic"."trajectory_points";
CREATE TABLE "traffic"."trajectory_points" (
  "id" int8 NOT NULL DEFAULT nextval('"traffic".trajectory_points_id_seq'::regclass),
  "trip_id" int8 NOT NULL,
  "devid" int8,
  "tms" int8 NOT NULL,
  "lat" float8 NOT NULL,
  "lon" float8 NOT NULL,
  "speed" float8,
  "geom" geometry(POINT, 4326),
  "ts" timestamp(6) GENERATED ALWAYS AS (
to_timestamp((tms)::double precision)
) STORED
)
;
ALTER TABLE "traffic"."trajectory_points" OWNER TO "rango";

-- ----------------------------
-- Table structure for trip_matched_edges
-- ----------------------------
DROP TABLE IF EXISTS "traffic"."trip_matched_edges";
CREATE TABLE "traffic"."trip_matched_edges" (
  "id" int8 NOT NULL DEFAULT nextval('"traffic".trip_matched_edges_id_seq'::regclass),
  "trip_id" int8 NOT NULL,
  "seq_no" int4 NOT NULL,
  "edge_id" text COLLATE "pg_catalog"."default" NOT NULL,
  "enter_time" int8,
  "leave_time" int8,
  "travel_time_s" float8,
  "length_m" float8,
  "point_count" int4 NOT NULL DEFAULT 0,
  "matched_at" timestamptz(6) NOT NULL DEFAULT now()
)
;
ALTER TABLE "traffic"."trip_matched_edges" OWNER TO "rango";

-- ----------------------------
-- Table structure for trip_matched_points
-- ----------------------------
DROP TABLE IF EXISTS "traffic"."trip_matched_points";
CREATE TABLE "traffic"."trip_matched_points" (
  "id" int8 NOT NULL DEFAULT nextval('"traffic".trip_matched_points_id_seq'::regclass),
  "trip_id" int8 NOT NULL,
  "trajectory_point_id" int8,
  "seq_no" int4 NOT NULL,
  "edge_id" text COLLATE "pg_catalog"."default",
  "distance_to_edge_m" float8,
  "fraction_on_edge" float8,
  "matched_geom" geometry(POINT, 4326),
  "confidence" float8,
  "is_outlier" bool NOT NULL DEFAULT false,
  "matched_at" timestamptz(6) NOT NULL DEFAULT now()
)
;
ALTER TABLE "traffic"."trip_matched_points" OWNER TO "rango";

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "traffic"."trajectory_points_id_seq"
OWNED BY "traffic"."trajectory_points"."id";
SELECT setval('"traffic"."trajectory_points_id_seq"', 195723878, true);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "traffic"."trip_matched_edges_id_seq"
OWNED BY "traffic"."trip_matched_edges"."id";
SELECT setval('"traffic"."trip_matched_edges_id_seq"', 5429, true);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "traffic"."trip_matched_points_id_seq"
OWNED BY "traffic"."trip_matched_points"."id";
SELECT setval('"traffic"."trip_matched_points_id_seq"', 6641, true);

-- ----------------------------
-- Indexes structure for table road_edges
-- ----------------------------
CREATE INDEX "road_edges_geom_gix" ON "traffic"."road_edges" USING gist (
  "geom" "public"."gist_geometry_ops_2d"
);
CREATE INDEX "road_edges_road_type_idx" ON "traffic"."road_edges" USING btree (
  "road_type" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE INDEX "road_edges_source_idx" ON "traffic"."road_edges" USING btree (
  "source" "pg_catalog"."int8_ops" ASC NULLS LAST
);
CREATE INDEX "road_edges_target_idx" ON "traffic"."road_edges" USING btree (
  "target" "pg_catalog"."int8_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table road_edges
-- ----------------------------
ALTER TABLE "traffic"."road_edges" ADD CONSTRAINT "road_edges_pkey" PRIMARY KEY ("edge_id");

-- ----------------------------
-- Indexes structure for table road_nodes
-- ----------------------------
CREATE INDEX "road_nodes_geom_gix" ON "traffic"."road_nodes" USING gist (
  "geom" "public"."gist_geometry_ops_2d"
);

-- ----------------------------
-- Primary Key structure for table road_nodes
-- ----------------------------
ALTER TABLE "traffic"."road_nodes" ADD CONSTRAINT "road_nodes_pkey" PRIMARY KEY ("osm_node_id");

-- ----------------------------
-- Primary Key structure for table trajectories
-- ----------------------------
ALTER TABLE "traffic"."trajectories" ADD CONSTRAINT "trajectories_pkey" PRIMARY KEY ("trip_id");

-- ----------------------------
-- Indexes structure for table trajectory_points
-- ----------------------------
CREATE INDEX "idx_geom" ON "traffic"."trajectory_points" USING gist (
  "geom" "public"."gist_geometry_ops_2d"
);
CREATE INDEX "idx_tp_geom" ON "traffic"."trajectory_points" USING gist (
  "geom" "public"."gist_geometry_ops_2d"
);
CREATE INDEX "idx_tp_trip_id" ON "traffic"."trajectory_points" USING btree (
  "trip_id" "pg_catalog"."int8_ops" ASC NULLS LAST
);
CREATE INDEX "idx_tp_trip_time" ON "traffic"."trajectory_points" USING btree (
  "trip_id" "pg_catalog"."int8_ops" ASC NULLS LAST,
  "tms" "pg_catalog"."int8_ops" ASC NULLS LAST
);
CREATE INDEX "idx_trip_id" ON "traffic"."trajectory_points" USING btree (
  "trip_id" "pg_catalog"."int8_ops" ASC NULLS LAST
);
CREATE INDEX "idx_trip_time" ON "traffic"."trajectory_points" USING btree (
  "trip_id" "pg_catalog"."int8_ops" ASC NULLS LAST,
  "tms" "pg_catalog"."int8_ops" ASC NULLS LAST
);

-- ----------------------------
-- Primary Key structure for table trajectory_points
-- ----------------------------
ALTER TABLE "traffic"."trajectory_points" ADD CONSTRAINT "trajectory_points_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Indexes structure for table trip_matched_edges
-- ----------------------------
CREATE INDEX "trip_matched_edges_edge_idx" ON "traffic"."trip_matched_edges" USING btree (
  "edge_id" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE INDEX "trip_matched_edges_trip_seq_idx" ON "traffic"."trip_matched_edges" USING btree (
  "trip_id" "pg_catalog"."int8_ops" ASC NULLS LAST,
  "seq_no" "pg_catalog"."int4_ops" ASC NULLS LAST
);

-- ----------------------------
-- Uniques structure for table trip_matched_edges
-- ----------------------------
ALTER TABLE "traffic"."trip_matched_edges" ADD CONSTRAINT "trip_matched_edges_trip_id_seq_no_key" UNIQUE ("trip_id", "seq_no");

-- ----------------------------
-- Primary Key structure for table trip_matched_edges
-- ----------------------------
ALTER TABLE "traffic"."trip_matched_edges" ADD CONSTRAINT "trip_matched_edges_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Indexes structure for table trip_matched_points
-- ----------------------------
CREATE INDEX "trip_matched_points_edge_idx" ON "traffic"."trip_matched_points" USING btree (
  "edge_id" COLLATE "pg_catalog"."default" "pg_catalog"."text_ops" ASC NULLS LAST
);
CREATE INDEX "trip_matched_points_geom_gix" ON "traffic"."trip_matched_points" USING gist (
  "matched_geom" "public"."gist_geometry_ops_2d"
);
CREATE INDEX "trip_matched_points_trip_idx" ON "traffic"."trip_matched_points" USING btree (
  "trip_id" "pg_catalog"."int8_ops" ASC NULLS LAST
);

-- ----------------------------
-- Uniques structure for table trip_matched_points
-- ----------------------------
ALTER TABLE "traffic"."trip_matched_points" ADD CONSTRAINT "trip_matched_points_trip_id_seq_no_key" UNIQUE ("trip_id", "seq_no");

-- ----------------------------
-- Primary Key structure for table trip_matched_points
-- ----------------------------
ALTER TABLE "traffic"."trip_matched_points" ADD CONSTRAINT "trip_matched_points_pkey" PRIMARY KEY ("id");

-- ----------------------------
-- Foreign Keys structure for table trajectory_points
-- ----------------------------
ALTER TABLE "traffic"."trajectory_points" ADD CONSTRAINT "fk_trip" FOREIGN KEY ("trip_id") REFERENCES "traffic"."trajectories" ("trip_id") ON DELETE CASCADE ON UPDATE CASCADE;

-- ----------------------------
-- Foreign Keys structure for table trip_matched_edges
-- ----------------------------
ALTER TABLE "traffic"."trip_matched_edges" ADD CONSTRAINT "trip_matched_edges_edge_fk" FOREIGN KEY ("edge_id") REFERENCES "traffic"."road_edges" ("edge_id") ON DELETE CASCADE ON UPDATE NO ACTION;
ALTER TABLE "traffic"."trip_matched_edges" ADD CONSTRAINT "trip_matched_edges_trip_fk" FOREIGN KEY ("trip_id") REFERENCES "traffic"."trajectories" ("trip_id") ON DELETE CASCADE ON UPDATE NO ACTION;

-- ----------------------------
-- Foreign Keys structure for table trip_matched_points
-- ----------------------------
ALTER TABLE "traffic"."trip_matched_points" ADD CONSTRAINT "trip_matched_points_edge_fk" FOREIGN KEY ("edge_id") REFERENCES "traffic"."road_edges" ("edge_id") ON DELETE SET NULL ON UPDATE NO ACTION;
ALTER TABLE "traffic"."trip_matched_points" ADD CONSTRAINT "trip_matched_points_point_fk" FOREIGN KEY ("trajectory_point_id") REFERENCES "traffic"."trajectory_points" ("id") ON DELETE SET NULL ON UPDATE NO ACTION;
ALTER TABLE "traffic"."trip_matched_points" ADD CONSTRAINT "trip_matched_points_trip_fk" FOREIGN KEY ("trip_id") REFERENCES "traffic"."trajectories" ("trip_id") ON DELETE CASCADE ON UPDATE NO ACTION;
