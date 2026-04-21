from pathlib import Path
import requests
from tqdm import tqdm

def download_file(url: str, output_path: str, chunk_size: int = 1024 * 1024) -> None:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)

    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))

        with open(output, "wb") as f, tqdm(
            total=total,
            unit="B",
            unit_scale=True,
            unit_divisor=1024,
            desc=output.name
        ) as pbar:
            for chunk in r.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    pbar.update(len(chunk))


if __name__ == "__main__":
    url = "https://download.geofabrik.de/asia/china/heilongjiang-260417.osm.pbf"
    download_file(url, "./osm/heilongjiang.osm.pbf")