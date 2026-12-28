"""Local pedestrian graph and distinct, loopless alternatives over OSM ways."""

from collections import defaultdict
from dataclasses import dataclass
from functools import lru_cache
from heapq import heappop, heappush
from itertools import pairwise
from math import hypot


LAT_M = 111195
LON_M = 105465
WALK_M_PER_MINUTE = 75
ROAD_CLASSES = set(("primary secondary tertiary unclassified residential living_street service "
                    "footway pedestrian path steps track cycleway road primary_link secondary_link "
                    "tertiary_link trunk trunk_link").split())
WALK_ONLY = {"footway", "pedestrian", "path", "steps", "cycleway"}
RESTRICTED = {"no", "private", "customers", "delivery", "permit"}
VEHICLES_FIRST = {"trunk", "trunk_link", "primary", "primary_link"}


def metres(a, b):
    return hypot((a[0] - b[0]) * LAT_M, (a[1] - b[1]) * LON_M)


def projection(point, a, b):
    x, y = (point[0] - a[0]) * LAT_M, (point[1] - a[1]) * LON_M
    vx, vy = (b[0] - a[0]) * LAT_M, (b[1] - a[1]) * LON_M
    if vx == vy == 0:
        return a
    fraction = max(0, min(1, (x * vx + y * vy) / (vx * vx + vy * vy)))
    return (a[0] + fraction * (b[0] - a[0]), a[1] + fraction * (b[1] - a[1]))


def walkable(tags):
    if tags.get("highway") not in ROAD_CLASSES:
        return False
    if tags.get("area") == "yes" or tags.get("indoor") == "yes" or tags.get("foot") in RESTRICTED:
        return False
    if tags.get("foot") in {"yes", "designated", "permissive", "official"}:
        return True
    return (tags.get("access") not in RESTRICTED
            and tags.get("service") not in {"driveway", "parking_aisle", "drive-through"}
            and tags["highway"] not in {"trunk", "trunk_link"}
            and tags.get("motorroad") != "yes"
            and "foot:conditional" not in tags and "access:conditional" not in tags)


@dataclass(frozen=True)
class Edge:
    way: int
    start: int
    end: int
    length: float
    cost: float

    @property
    def key(self):
        return self.way, min(self.start, self.end), max(self.start, self.end)


class Graph:
    def __init__(self, elements):
        self.points = {}
        self.ways = {}
        blocked = {record["id"] for record in elements if record["type"] == "node"
                   and (record.get("tags", {}).get("foot") in RESTRICTED
                        or (record.get("tags", {}).get("barrier")
                            and record["tags"].get("access") in RESTRICTED
                            and record["tags"].get("foot") not in {"yes", "permissive", "designated"}))}
        self.adjacent = defaultdict(list)
        for element in elements:
            tags = element.get("tags", {})
            if element["type"] != "way" or not walkable(tags):
                continue
            nodes, geometry = element.get("nodes", []), element.get("geometry", [])
            if len(nodes) != len(geometry) or not geometry or any(not point for point in geometry):
                continue
            way = element["id"]
            self.ways[way] = tags
            self.points.update((node, (point["lat"], point["lon"])) for node, point in zip(nodes, geometry))
            cost_factor = 1.25 if tags["highway"] == "steps" else 1.0
            for first, second in pairwise(nodes):
                if first in blocked or second in blocked:
                    continue
                length = metres(self.points[first], self.points[second])
                if length < 0.05:
                    continue
                if tags.get("oneway:foot") not in {"-1", "reverse"}:
                    self.adjacent[first].append(Edge(way, first, second, length, length * cost_factor))
                if tags.get("oneway:foot") not in {"yes", "1", "true"}:
                    self.adjacent[second].append(Edge(way, second, first, length, length * cost_factor))
        self.edges = {edge.key: edge for edges in self.adjacent.values() for edge in edges}
        self.adjacent = dict(self.adjacent)

    def snap(self, point, new_id):
        # Return a virtual node on a segment, retaining both ends and any tagged foot direction.
        def distance(edge):
            return metres(point, projection(point, self.points[edge.start], self.points[edge.end]))

        edge = min(self.edges.values(), key=distance)
        coords = projection(point, self.points[edge.start], self.points[edge.end])
        offset = metres(point, coords)
        if offset > 75:
            raise ValueError("Choose a point within 75 m of a mapped walking street.")
        for node in (edge.start, edge.end):
            if metres(coords, self.points[node]) < 0.2:
                return node, self.points[node], offset, None
        return new_id, coords, offset, edge.key

    def with_endpoints(self, first, second):
        start, a, start_offset, a_key = self.snap(first, -1)
        finish, b, end_offset, b_key = self.snap(second, -2)
        if start == finish or metres(a, b) < 12:
            raise ValueError("Choose two places at least 12 m apart on the walking network.")
        points = self.points | {start: a, finish: b}
        adjacent = self.adjacent.copy()
        for key in {key for key in (a_key, b_key) if key is not None}:
            way, one, two = key
            inserts = [node for node, match in ((start, a_key), (finish, b_key)) if match == key]
            for head, tail in ((one, two), (two, one)):
                original = next((edge for edge in adjacent.get(head, ()) if edge.key == key and edge.end == tail), None)
                if original is None:
                    continue
                nodes = [head, *sorted(inserts, key=lambda node: metres(points[head], points[node])), tail]
                adjacent[head] = [edge for edge in adjacent[head] if edge != original]
                for source, target in pairwise(nodes):
                    length = metres(points[source], points[target])
                    edge = Edge(way, source, target, length, length * original.cost / original.length)
                    adjacent[source] = [*adjacent.get(source, ()), edge]
        return start, finish, points, adjacent, (start_offset, end_offset)

    @lru_cache(maxsize=128)
    def alternatives(self, first, second, *, include_low_overlap_option=False):
        start, finish, points, adjacent, offsets = self.with_endpoints(first, second)

        def shortest(penalties=None, blocked_edge=None):
            penalties = penalties or {}
            best = {start: 0}
            parents = {}
            queue = [(0, 0, start)]
            while queue:
                _, cost, node = heappop(queue)
                if cost != best[node]:
                    continue
                if node == finish:
                    path = []
                    while node != start:
                        edge = parents[node]
                        path.append(edge)
                        node = edge.start
                    return tuple(reversed(path))
                for edge in adjacent.get(node, ()):
                    if edge.key == blocked_edge:
                        continue
                    new_cost = cost + edge.cost * (1 + penalties.get(edge.key, 0))
                    if new_cost < best.get(edge.end, float("inf")):
                        best[edge.end] = new_cost
                        parents[edge.end] = edge
                        heappush(queue, (new_cost + metres(points[edge.end], points[finish]), new_cost, edge.end))
            return ()

        direct = shortest()
        if not direct:
            return [], points, offsets
        length = sum(edge.length for edge in direct)
        limit = max(length * 2.5, length + 550)
        candidates = {tuple(edge.key for edge in direct): direct}

        def collect(path):
            if path and sum(edge.length for edge in path) <= limit:
                candidates.setdefault(tuple(edge.key for edge in path), path)

        penalties = defaultdict(float)
        path = direct
        for index in range(11):
            for edge in path:
                penalties[edge.key] += 0.65
            path = shortest(penalties)
            collect(path)
        step = max(1, len(direct) // 12)
        for edge in direct[::step]:
            collect(shortest(blocked_edge=edge.key))

        lengths = {path: sum(edge.length for edge in path) for path in candidates.values()}
        edge_keys = {path: frozenset(edge.key for edge in path) for path in candidates.values()}

        def similarity(path, previous):
            shared = sum(edge.length for edge in path if edge.key in edge_keys[previous])
            shorter = min(lengths[path], lengths[previous])
            if shorter - shared < max(35, shorter * .10):
                return None
            return shared / shorter

        # Prefer another corridor where it exists, while keeping the extra walk reasonable.
        chosen = [direct]
        while len(chosen) < 3:
            eligible = []
            for path in candidates.values():
                overlap = [similarity(path, previous) for previous in chosen]
                if all(value is not None for value in overlap):
                    longer = (lengths[path] - length) / length
                    eligible.append((max(overlap) + .75 * longer, lengths[path], path))
            if not eligible:
                break
            chosen.append(min(eligible, key=lambda item: item[:2])[2])

        if include_low_overlap_option and len(chosen) == 3:
            distinct = []
            for path in candidates.values():
                overlap = [similarity(path, other) for other in chosen]
                if all(value is not None and value <= .25 for value in overlap):
                    distinct.append((max(overlap), lengths[path], path))
            if distinct:
                chosen.append(min(distinct, key=lambda item: item[:2])[2])
        return chosen, points, offsets
