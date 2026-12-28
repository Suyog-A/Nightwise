"""Estimate building-to-building street gaps from the local OSM snapshot."""

from collections import defaultdict
from itertools import pairwise
from math import ceil, floor, hypot
from pathlib import Path
from statistics import median
import json


DATA = Path(__file__).resolve().parents[1] / "data"
GRID = 25
REACH = 17


def xy(point):
    return (point["lon"] - 73.8682) * 105465, (point["lat"] - 18.46418) * 111195


def cells(x_min, y_min, x_max, y_max):
    for x in range(floor(x_min / GRID), floor(x_max / GRID) + 1):
        for y in range(floor(y_min / GRID), floor(y_max / GRID) + 1):
            yield x, y


def building_index(elements):
    index = defaultdict(list)
    for item in elements:
        if item["type"] != "way" or "building" not in item.get("tags", {}):
            continue
        polygon = list(map(xy, item.get("geometry", [])))
        for a, b in pairwise(polygon):
            wall = (a, b, item["id"])
            for cell in cells(min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])):
                index[cell].append(wall)
    return index


def section(x, y, along_x, along_y, index):
    # Intersect the perpendicular centerline cross section with the closest mapped wall on each side.
    walls = {wall for cell in cells(x - REACH, y - REACH, x + REACH, y + REACH)
             for wall in index.get(cell, ())}
    left, right = (REACH, None), (REACH, None)
    for a, b, way in walls:
        offsets = [(u - x, v - y) for u, v in (a, b)]
        first, second = [u * along_x + v * along_y for u, v in offsets]
        if first * second > 0 or abs(first - second) < 1e-6:
            continue
        start, finish = [-u * along_y + v * along_x for u, v in offsets]
        distance = start + first / (first - second) * (finish - start)
        if 0 < distance < left[0]:
            left = distance, way
        if 0 > distance > -right[0]:
            right = -distance, way
    if left[1] is None or right[1] is None or left[1] == right[1] or min(left[0], right[0]) < 1.2:
        return None
    return left[0] + right[0], left[1], right[1]


def main():
    snapshot = json.loads((DATA / "osm_snapshot.json").read_text(encoding="utf-8"))
    elements = snapshot["elements"]
    index = building_index(elements)
    ways = {}
    road_classes = {"primary", "secondary", "tertiary", "residential", "living_street", "unclassified", "service"}
    for item in elements:
        if item["type"] != "way" or item.get("tags", {}).get("highway") not in road_classes:
            continue
        coords = list(map(xy, item.get("geometry", [])))
        readings = []
        tried = 0
        for a, b in pairwise(coords):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = hypot(dx, dy)
            if length < 8:
                continue
            count = ceil(length / 16)
            for number in range(count):
                ratio = (number + .5) / count
                tried += 1
                estimate = section(a[0] + dx * ratio, a[1] + dy * ratio, dx / length, dy / length, index)
                if estimate:
                    readings.append(estimate)
        if len(readings) >= max(2, ceil(tried / 3)):
            widths = [item[0] for item in readings]
            ways[str(item["id"])] = {"frontage_gap_m": round(median(widths), 1), "samples": len(readings),
                                      "attempted": tried, "building_ids": sorted({way for gap, a, b in readings for way in (a, b)})}
    result = {"osm_timestamp": snapshot["osm3s"]["timestamp_osm_base"], "ways": ways}
    output = DATA / "street_frontages.json"
    pending = output.with_suffix(".tmp")
    pending.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
    pending.replace(output)
    print(f"Saved building-to-building estimates for {len(ways)} OSM ways")


if __name__ == "__main__":
    main()
