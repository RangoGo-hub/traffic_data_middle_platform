import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from libs.map_matching import (
    MapMatchingOptions,
    PreprocessOptions,
    RoadMatchingOptions,
    Trajectory,
    preprocess_trajectories,
    run_map_matching_service,
    run_simplified_map_matching,
)


def overview(request):
    return JsonResponse(
        {
            "domain": "processing",
            "capabilities": [
                "预处理",
                "离线计算",
                "实时分析引擎",
                "Notebook 建模",
                "ODS/DW/TDM/ADS 体系建设",
                "简化版 map matching 基础服务",
                "轨迹清洗与切分",
                "OSRM / Valhalla 路网匹配服务适配",
            ],
        }
    )


@csrf_exempt
def simplified_map_matching(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "service": "simplified_map_matching",
                "method": "POST",
                "request_schema": {
                    "trajectories": [
                        {
                            "trip_id": "required string or integer",
                            "points": [
                                {
                                    "lat": "required float",
                                    "lon": "required float",
                                    "tms": "optional integer timestamp",
                                    "speed": "optional float",
                                }
                            ],
                        }
                    ],
                    "options": {
                        "simplify_epsilon_meters": "optional float, default 30.0",
                        "bucket_size_meters": "optional float, default 100.0",
                        "cluster_distance_threshold": "optional float, default 0.35",
                        "min_cluster_size": "optional integer, default 2",
                    },
                },
            }
        )

    if request.method != "POST":
        return JsonResponse({"error": "Only GET and POST are supported."}, status=405)

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
        trajectories = [
            Trajectory.from_mapping(item)
            for item in payload.get("trajectories", [])
        ]
        options = MapMatchingOptions.from_mapping(payload.get("options"))
        result = run_simplified_map_matching(trajectories, options)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(result, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
def map_matching_preprocess(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "service": "map_matching_preprocess",
                "method": "POST",
                "request_schema": {
                    "trajectories": [
                        {
                            "trip_id": "required string or integer",
                            "points": [
                                {
                                    "seq_no": "optional integer",
                                    "lat": "required float",
                                    "lon": "required float",
                                    "tms": "optional integer timestamp",
                                    "speed": "optional float",
                                }
                            ],
                        }
                    ],
                    "options": {
                        "min_points": "optional integer, default 2",
                        "max_speed_mps": "optional float, default 60.0",
                        "max_time_gap_s": "optional integer, default 300",
                        "max_jump_distance_m": "optional float, default 2000.0",
                    },
                },
            }
        )

    if request.method != "POST":
        return JsonResponse({"error": "Only GET and POST are supported."}, status=405)

    try:
        payload = _json_payload(request)
        trajectories = _parse_trajectories(payload)
        options = PreprocessOptions.from_mapping(payload.get("options"))
        result = preprocess_trajectories(trajectories, options)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(result, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
def map_matching_match(request):
    if request.method == "GET":
        return JsonResponse(
            {
                "service": "map_matching_match",
                "method": "POST",
                "engines": ["simplified", "osrm", "valhalla"],
                "request_schema": {
                    "trajectories": [
                        {
                            "trip_id": "required string or integer",
                            "points": [
                                {
                                    "seq_no": "optional integer",
                                    "lat": "required float",
                                    "lon": "required float",
                                    "tms": "optional integer timestamp",
                                    "speed": "optional float",
                                }
                            ],
                        }
                    ],
                    "options": {
                        "engine": "simplified | osrm | valhalla, default simplified",
                        "engine_base_url": "required for osrm/valhalla",
                        "preprocess": "optional boolean, default true",
                        "preprocess_options": "optional cleaning/splitting options",
                        "simplified_options": "optional simplified engine options",
                        "osrm_profile": "optional string, default driving",
                        "valhalla_costing": "optional string, default auto",
                        "timeout_s": "optional float, default 10.0",
                    },
                },
            }
        )

    if request.method != "POST":
        return JsonResponse({"error": "Only GET and POST are supported."}, status=405)

    try:
        payload = _json_payload(request)
        trajectories = _parse_trajectories(payload)
        options = RoadMatchingOptions.from_mapping(payload.get("options"))
        result = run_map_matching_service(trajectories, options)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return JsonResponse({"error": str(exc)}, status=400)

    return JsonResponse(result, json_dumps_params={"ensure_ascii": False})


def _json_payload(request):
    return json.loads(request.body.decode("utf-8") or "{}")


def _parse_trajectories(payload):
    return [
        Trajectory.from_mapping(item)
        for item in payload.get("trajectories", [])
    ]
