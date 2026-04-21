from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .evaluator import evaluate_matches
from .osrm_client import OSRMClient
from .parser import parse_osrm_match, parse_valhalla_trace_attributes
from .pipeline import MapMatchingOptions, run_simplified_map_matching
from .preprocess import PreprocessOptions, preprocess_trajectory
from .types import RoadMatchedTrajectory, Trajectory
from .valhalla_client import ValhallaClient


@dataclass(frozen=True)
class RoadMatchingOptions:
    engine: str = "simplified"
    engine_base_url: str | None = None
    osrm_profile: str = "driving"
    valhalla_costing: str = "auto"
    timeout_s: float = 10.0
    preprocess: bool = True
    preprocess_options: PreprocessOptions = PreprocessOptions()
    simplified_options: MapMatchingOptions = MapMatchingOptions()

    @classmethod
    def from_mapping(cls, data: dict[str, Any] | None) -> "RoadMatchingOptions":
        data = data or {}
        return cls(
            engine=str(data.get("engine", "simplified")).lower(),
            engine_base_url=data.get("engine_base_url") or data.get("base_url"),
            osrm_profile=str(data.get("osrm_profile", "driving")),
            valhalla_costing=str(data.get("valhalla_costing", "auto")),
            timeout_s=float(data.get("timeout_s", 10.0)),
            preprocess=bool(data.get("preprocess", True)),
            preprocess_options=PreprocessOptions.from_mapping(data.get("preprocess_options")),
            simplified_options=MapMatchingOptions.from_mapping(data.get("simplified_options")),
        )


def run_map_matching_service(
    trajectories: list[Trajectory],
    options: RoadMatchingOptions | None = None,
) -> dict[str, Any]:
    options = options or RoadMatchingOptions()
    prepared, reports = _prepare_input_trajectories(trajectories, options)

    if options.engine == "simplified":
        result = run_simplified_map_matching(prepared, options.simplified_options)
        result["preprocess_reports"] = reports
        result["engine"] = "simplified"
        return result

    if options.engine == "osrm":
        matched = _run_osrm(prepared, options)
    elif options.engine == "valhalla":
        matched = _run_valhalla(prepared, options)
    else:
        raise ValueError("engine must be one of: simplified, osrm, valhalla")

    return {
        "engine": options.engine,
        "preprocess_reports": reports,
        "results": [result.to_dict() for result in matched],
        "quality": evaluate_matches(matched),
    }


def _prepare_input_trajectories(
    trajectories: list[Trajectory],
    options: RoadMatchingOptions,
) -> tuple[list[Trajectory], list[dict[str, Any]]]:
    if not options.preprocess:
        return trajectories, []

    prepared = []
    reports = []
    for trajectory in trajectories:
        segments, report = preprocess_trajectory(trajectory, options.preprocess_options)
        prepared.extend(segments)
        reports.append(report)
    return prepared, reports


def _run_osrm(
    trajectories: list[Trajectory],
    options: RoadMatchingOptions,
) -> list[RoadMatchedTrajectory]:
    if not options.engine_base_url:
        raise ValueError("engine_base_url is required for OSRM matching")

    client = OSRMClient(
        base_url=options.engine_base_url,
        profile=options.osrm_profile,
        timeout_s=options.timeout_s,
    )
    results = []
    for trajectory in trajectories:
        response = client.match(trajectory)
        results.append(parse_osrm_match(trajectory.trip_id, trajectory, response))
    return results


def _run_valhalla(
    trajectories: list[Trajectory],
    options: RoadMatchingOptions,
) -> list[RoadMatchedTrajectory]:
    if not options.engine_base_url:
        raise ValueError("engine_base_url is required for Valhalla matching")

    client = ValhallaClient(
        base_url=options.engine_base_url,
        costing=options.valhalla_costing,
        timeout_s=options.timeout_s,
    )
    results = []
    for trajectory in trajectories:
        response = client.trace_attributes(trajectory)
        results.append(parse_valhalla_trace_attributes(trajectory.trip_id, trajectory, response))
    return results
