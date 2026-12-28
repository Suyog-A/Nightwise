"""Refresh the bounded Bibwewadi OpenStreetMap extract, separately from app runtime."""

import argparse
import json
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


DATA = Path(__file__).resolve().parents[1] / "data" / "osm_snapshot.json"
ENDPOINT = "https://ovp.dresel.systems/api-as/interpreter"
QUERY = """
[out:json][timeout:55];
(
  way[highway](around:1450,18.46418,73.8682);
  nwr[shop](around:1350,18.46418,73.8682);
  nwr[amenity~"^(restaurant|cafe|fast_food|pharmacy|marketplace|police|bank|hospital|clinic|fuel|bus_station|place_of_worship|college)$"](around:1350,18.46418,73.8682);
  node[highway~"^(street_lamp|bus_stop|crossing|traffic_signals)$"](around:1400,18.46418,73.8682);
  nwr[leisure~"^(park|garden|playground)$"](around:1450,18.46418,73.8682);
  way[building](around:1350,18.46418,73.8682);
  way[natural~"^(water|wood)$"](around:1450,18.46418,73.8682);
  node[entrance](around:200,18.46418,73.8682);
  node[barrier](around:1450,18.46418,73.8682);
);
out body geom;
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", default=ENDPOINT)
    parser.add_argument("--output", type=Path, default=DATA)
    args = parser.parse_args()
    request = Request(
        args.endpoint + "?" + urlencode({"data": QUERY}),
        headers={"User-Agent": "Nightwise-Bibwewadi/1.0 (one-time civic map snapshot)"},
    )
    with urlopen(request, timeout=90) as reply:
        snapshot = json.load(reply)
    ways = sum(item["type"] == "way" and "highway" in item.get("tags", {})
               for item in snapshot.get("elements", []))
    if ways < 300 or not snapshot.get("osm3s", {}).get("timestamp_osm_base") or snapshot.get("remark"):
        raise SystemExit("Incomplete map response. The existing snapshot was kept.")
    snapshot["nightwise_source"] = args.endpoint
    pending = args.output.with_suffix(".tmp")
    pending.write_text(json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    pending.replace(args.output)
    print(f"Saved {len(snapshot['elements']):,} OpenStreetMap features to {args.output}")


if __name__ == "__main__":
    main()
