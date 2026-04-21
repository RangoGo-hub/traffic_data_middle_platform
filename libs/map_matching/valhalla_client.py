from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.request import Request, urlopen

from .types import Trajectory


@dataclass(frozen=True)
class ValhallaClient:
    base_url: str
    costing: str = "auto"
    timeout_s: float = 10.0

    def trace_attributes(self, trajectory: Trajectory) -> dict[str, Any]:
        if len(trajectory.points) < 2:
            raise ValueError("Valhalla trace_attributes requires at least 2 points")

        shape = []
        for point in trajectory.points:
            item = {"lat": point.lat, "lon": point.lon}
            if point.tms is not None:
                item["time"] = point.tms
            shape.append(item)

        payload = {
            "shape": shape,
            "costing": self.costing,
            "shape_match": "map_snap",
            "filters": {
                "attributes": [
                    "matched.point",
                    "matched.edge_index",
                    "matched.distance_along_edge",
                    "edge.id",
                    "edge.length",
                    "edge.names",
                    "shape",
                ],
                "action": "include",
            },
        }

        request = Request(
            f"{self.base_url.rstrip('/')}/trace_attributes",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=self.timeout_s) as response:
            return json.loads(response.read().decode("utf-8"))
