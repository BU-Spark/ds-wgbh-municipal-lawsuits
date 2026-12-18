"""Extract municipality geometry already embedded in the original statewide map."""

import json
from pathlib import Path

BASE = Path(__file__).parent
SOURCE = BASE / "maps" / "municipal_defendant_counts.html"
TARGET = BASE / "municipalities.geojson"


def round_coordinates(value):
    if isinstance(value, list):
        return [round_coordinates(item) for item in value]
    return round(value, 4)


def build():
    html = SOURCE.read_bytes().decode("utf-8", "replace")
    position = html.rfind('"FeatureCollection"')
    start = html.rfind('"geojson":', 0, position)
    if start < 0:
        raise ValueError("No embedded GeoJSON found in original statewide map")
    data, _ = json.JSONDecoder().raw_decode(html[start + len('"geojson":') :])
    features = []
    for feature in data["features"]:
        properties = feature["properties"]
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": feature["geometry"]["type"],
                    "coordinates": round_coordinates(feature["geometry"]["coordinates"]),
                },
                "properties": {
                    "municipality": properties["municipality"],
                    "dor_code": properties["dor_code"],
                },
            }
        )
    if len(features) != 351:
        raise ValueError(f"Expected 351 municipalities, found {len(features)}")
    TARGET.write_text(
        json.dumps({"type": "FeatureCollection", "features": features}, separators=(",", ":"))
    )
    print("Generated", TARGET)


if __name__ == "__main__":
    build()
