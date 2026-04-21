from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .types import Trajectory


@dataclass(frozen=True)
class OSRMClient:
    base_url: str
    profile: str = "driving"
    timeout_s: float = 10.0

    def match(self, trajectory: Trajectory) -> dict[str, Any]:
        if len(trajectory.points) < 2:
            raise ValueError("OSRM match requires at least 2 points")

        coordinates = ";".join(f"{point.lon},{point.lat}" for point in trajectory.points)
        params = {
            "overview": "full",
            "geometries": "geojson",
            "annotations": "true",
            "steps": "false",
            "tidy": "true",
        }
        timestamps = [point.tms for point in trajectory.points]
        if all(timestamp is not None for timestamp in timestamps):
            params["timestamps"] = ";".join(str(timestamp) for timestamp in timestamps)

        url = (
            f"{self.base_url.rstrip('/')}/match/v1/{self.profile}/{coordinates}"
            f"?{urlencode(params)}"
        )
        request = Request(url, headers={"Accept": "application/json"})
        with urlopen(request, timeout=self.timeout_s) as response:
            return json.loads(response.read().decode("utf-8"))
