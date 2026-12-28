"""Nightwise's offline Bibwewadi walking prototype. Run with Python 3.11+."""

import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import cached_property
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import ceil, isfinite
from os import environ
from pathlib import Path
from urllib.parse import urlsplit

from routing import Graph, WALK_M_PER_MINUTE, WALK_ONLY, metres
from scoring import ScoreModel, WEIGHTS, osm_url


ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
SHOP_AMENITIES = {"restaurant", "cafe", "fast_food", "pharmacy", "marketplace", "fuel"}
OSM_COPYRIGHT = "https://www.openstreetmap.org/copyright"
BOUNDARY = [18.4510, 73.8544, 18.4774, 73.8821]
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/nightwise-logo.png": ("nightwise-logo.png", "image/png"),
}


def load_json(name):
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


def coords_for(item):
    if item["type"] == "node":
        return [item["lat"], item["lon"]]
    geometry = item.get("geometry")
    if geometry:
        geometry = geometry[:-1] if geometry[0] == geometry[-1] and len(geometry) > 2 else geometry
        return [sum(point[axis] for point in geometry) / len(geometry) for axis in ("lat", "lon")]
    return None


def public(tags):
    return tags.get("access") not in {"private", "no", "delivery", "permit"}


def item_record(item, coords, **attrs):
    return {"id": f"{item['type']}/{item['id']}", "coords": coords, "url": osm_url(item),
            "source_label": f"OSM · {attrs.get('name') or item['type'] + ' ' + str(item['id'])}", **attrs}


class Nightwise:
    def __init__(self):
        self.snapshot = load_json("osm_snapshot.json")
        self.evidence = load_json("evidence.json")
        self.graph = Graph(self.snapshot["elements"])
        widths = load_json("street_frontages.json")
        self.frontages = (widths["ways"] if widths["osm_timestamp"] == self.snapshot["osm3s"]["timestamp_osm_base"]
                          else {})
        self.places = {place["id"]: place for place in self.evidence["places"]}
        self.scorer = ScoreModel(self.graph, self.evidence, self.inventory, self.frontages)

    @cached_property
    def inventory(self):
        result = {"businesses": list(self.evidence["businesses"]), "lamps": [], "crossings": []}
        reviewed_hours = self.evidence.get("business_hours", {})
        for item in self.snapshot["elements"]:
            tags = item.get("tags", {})
            if not public(tags):
                continue
            highway, amenity, shop = tags.get("highway"), tags.get("amenity"), tags.get("shop")
            if highway not in {"street_lamp", "crossing", "traffic_signals"} and not shop and amenity not in SHOP_AMENITIES:
                continue
            coords = coords_for(item)
            if coords is None:
                continue
            if highway == "street_lamp":
                result["lamps"].append(item_record(item, coords, name="Mapped streetlamp"))
            if highway in {"crossing", "traffic_signals"} and item["type"] == "node":
                controlled = (tags.get("crossing") in {"marked", "zebra", "traffic_signals", "pelican"}
                              or tags.get("crossing:markings") not in {None, "no"}
                              or tags.get("crossing:signals") == "yes"
                              or highway == "traffic_signals")
                result["crossings"].append(item_record(item, coords, controlled=controlled))
            if (shop or amenity in SHOP_AMENITIES) and shop not in {"vacant", "no", "closed"}:
                name = tags.get("name")
                if item["type"] == "way" and not name and not tags.get("opening_hours"):
                    continue
                if name and any(row["name"].casefold() == name.casefold()
                                and metres(coords, row["coords"]) < 40 for row in result["businesses"]):
                    continue
                business = item_record(item, coords,
                    name=name or (shop or amenity).replace("_", " ").capitalize(),
                    hours=tags.get("opening_hours"), method="OpenStreetMap listing")
                business.update(reviewed_hours.get(business["id"], {}))
                result["businesses"].append(business)
        return result

    @cached_property
    def metadata(self):
        all_highways = [item["tags"] for item in self.snapshot["elements"]
                        if item["type"] == "way" and "highway" in item.get("tags", {})]
        return {
            "snapshot": self.snapshot["osm3s"]["timestamp_osm_base"],
            "reviewed_on": self.evidence["reviewed_on"],
            "timezone": "Asia/Kolkata",
            "bounds": BOUNDARY,
            "places": list(self.places.values()),
            "defaults": {"start": "vit", "end": "indira", "date": datetime.now(IST).date().isoformat(), "time": "20:00"},
            "stats": {
                "ways": len(all_highways),
                "walking_ways": len(self.graph.ways),
                "businesses": len(self.inventory["businesses"]),
                "hours": sum(bool(row.get("hours")) for row in self.inventory["businesses"]),
                "lamp_points": len(self.inventory["lamps"]),
                "lit_ways": sum(item.get("lit") == "yes" for item in all_highways),
                "visible_fixture_sites": sum(not row.get("historical") for row in self.evidence["lighting_observations"]),
                "historical_fixture_sites": sum(bool(row.get("historical")) for row in self.evidence["lighting_observations"]),
                "tagged_width_ways": sum("width" in item or "width:carriageway" in item for item in all_highways),
                "tagged_lane_ways": sum("lanes" in item for item in all_highways),
                "frontage_ways": len(self.frontages),
                "incidents": len(self.evidence["incidents"]),
            },
            "sources": self.evidence["research"],
            "weighting": WEIGHTS,
            "osm": {"url": OSM_COPYRIGHT, "endpoint": self.snapshot.get("nightwise_source")},
        }

    @cached_property
    def map_data(self):
        layers = {"building": [], "park": [], "campus": [], "water": [], "major": [], "street": [], "path": []}
        road_names = {}
        for item in self.snapshot["elements"]:
            if item["type"] != "way" or not item.get("geometry"):
                continue
            tags = item.get("tags", {})
            coords = [[round(point["lat"], 6), round(point["lon"], 6)] for point in item["geometry"]]
            kind = None
            if "highway" in tags:
                kind = ("major" if tags["highway"] in {"trunk", "primary", "secondary", "tertiary"}
                        else "path" if tags["highway"] in WALK_ONLY else "street")
                if kind == "major" and tags.get("name"):
                    name = tags["name"]
                    length = sum(metres(a, b) for a, b in zip(coords, coords[1:]))
                    if name not in road_names or road_names[name][0] < length:
                        road_names[name] = length, coords
            elif tags.get("amenity") == "college":
                kind = "campus"
            elif tags.get("natural") == "water":
                kind = "water"
            elif tags.get("natural") == "wood" or tags.get("leisure") in {"park", "garden", "playground"}:
                kind = "park"
            elif "building" in tags and len(coords) >= 4:
                kind = "building"
            if kind:
                layers[kind].append(coords)
        return {
            "layers": layers,
            "road_labels": [[name, values[1]] for name, values in road_names.items() if values[0] > 300],
            "places": list(self.places.values()),
            "businesses": [{"name": row["name"], "coords": row["coords"], "hours": row.get("hours")}
                           for row in self.inventory["businesses"]],
            "lamps": [row["coords"] for row in self.inventory["lamps"] + self.evidence["lighting_observations"]
                      if not row.get("historical")],
            "historical_lamps": [{"name": row["name"], "coords": row["coords"], "observed_on": row["observed_on"]}
                                 for row in self.evidence["lighting_observations"] if row.get("historical")],
        }

    def location(self, value):
        if isinstance(value, str) and value in self.places:
            return tuple(self.places[value]["coords"])
        if not isinstance(value, list) or len(value) != 2 or any(type(part) not in {int, float} for part in value):
            raise ValueError("Choose a pilot location or a point on the map.")
        lat, lon = value
        if (not isfinite(lat) or not isfinite(lon) or
                not (BOUNDARY[0] <= lat <= BOUNDARY[2] and BOUNDARY[1] <= lon <= BOUNDARY[3])):
            raise ValueError("The selected point is outside the Bibwewadi pilot area.")
        return round(lat, 6), round(lon, 6)

    def routes(self, body):
        first, second = self.location(body.get("start")), self.location(body.get("end"))
        calendar, clock = body.get("date"), body.get("time")
        try:
            if not isinstance(calendar, str) or not isinstance(clock, str) or len(calendar) != 10 or len(clock) != 5:
                raise ValueError
            departure = datetime.fromisoformat(calendar + "T" + clock).replace(tzinfo=IST)
        except ValueError:
            raise ValueError("Choose a valid departure date and time in IST.") from None
        include_low_overlap_option = body.get("start") == "vit" and body.get("end") == "indira"
        candidates, points, offsets = self.graph.alternatives(
            first, second, include_low_overlap_option=include_low_overlap_option)
        options = []
        for index, path in enumerate(candidates):
            distance = sum(edge.length for edge in path)
            names = Counter()
            for edge in path:
                tags = self.graph.ways[edge.way]
                if tags.get("name"):
                    names[tags["name"]] += edge.length
            streets = [name for name, length in names.most_common(2) if length >= 35]
            if not streets:
                streets = ["Mapped neighborhood streets"]
            options.append({
                "id": f"route-{index + 1}",
                "distance_m": round(distance),
                "duration_min": max(1, ceil(sum(edge.cost for edge in path) / WALK_M_PER_MINUTE)),
                "street_names": streets,
                "shortest": index == 0,
                "low_overlap_option": index == 3,
                "geometry": [points[path[0].start], *(points[edge.end] for edge in path)],
                "way_ids": list(dict.fromkeys(edge.way for edge in path)),
                **self.scorer.assess(path, points, departure),
            })
        options.sort(key=lambda route: (-route["score"], -route["evidence_percent"], route["distance_m"]))
        return {"routes": options, "departure": departure.isoformat(),
                "snap_distance_m": [round(offset) for offset in offsets]}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(payload)

    def json_reply(self, data, status=HTTPStatus.OK):
        self.reply(status, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
                   "application/json; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in STATIC:
            filename, mime = STATIC[path]
            self.reply(HTTPStatus.OK, (ROOT / "static" / filename).read_bytes(), mime)
        elif path == "/api/pilot":
            self.json_reply(self.server.nightwise.metadata)
        elif path == "/api/map":
            self.json_reply(self.server.nightwise.map_data)
        elif path == "/api/health":
            self.json_reply({"status": "ok", "snapshot": self.server.nightwise.metadata["snapshot"]})
        else:
            self.json_reply({"error": "This page does not exist."}, HTTPStatus.NOT_FOUND)

    def do_POST(self):
        if urlsplit(self.path).path != "/api/routes":
            self.json_reply({"error": "This endpoint does not exist."}, HTTPStatus.NOT_FOUND)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 4096:
                raise ValueError("The route request has an invalid size.")
            try:
                body = json.loads(self.rfile.read(length))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValueError("Send a valid JSON route request.") from None
            if not isinstance(body, dict):
                raise ValueError("Send a JSON object containing the route inputs.")
            self.json_reply(self.server.nightwise.routes(body))
        except ValueError as error:
            self.json_reply({"error": str(error)}, HTTPStatus.BAD_REQUEST)


def create_server(port=5000, host="127.0.0.1"):
    instance = Nightwise()
    server = ThreadingHTTPServer((host, port), Handler)
    server.nightwise = instance
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=environ.get("PORT", "5000"))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    with create_server(args.port, args.host) as server:
        print(f"Nightwise is listening on {args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
