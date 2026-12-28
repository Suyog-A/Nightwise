"""Evidence joins and a deliberately conservative, non-probabilistic index."""

from collections import Counter
from datetime import date, timedelta
from math import exp
import re

from routing import VEHICLES_FIRST, WALK_M_PER_MINUTE, WALK_ONLY, metres, projection


UNKNOWN = .32
WEIGHTS = {"lighting": 32, "width": 18, "business": 25, "walking": 15, "surface": 10}
DAYS = ("Mo", "Tu", "We", "Th", "Fr", "Sa", "Su")
PAVED = {"asphalt", "concrete", "paved", "paving_stones", "concrete:plates"}
WIDTH_CLASSES = {
    "primary": (7, 13), "secondary": (6, 11), "tertiary": (5, 9),
    "unclassified": (3, 7), "residential": (3, 7), "living_street": (2.5, 5),
    "service": (2.5, 5), "track": (2, 4),
}
LANE_WIDTH_BANDS = {1: (3.5, 3.75), 2: (6, 7.5), 3: (9, 10.5), 4: (12, 14)}


def osm_url(record):
    return f"https://www.openstreetmap.org/{record['type']}/{record['id']}"


def way_source(way):
    return {"label": f"OSM way {way}", "url": f"https://www.openstreetmap.org/way/{way}"}


def point_source(record):
    return {"label": record["source_label"], "url": record["url"]}


def clock_minutes(value):
    hour, minute = map(int, value.split(":"))
    if hour > 24 or minute > 59 or (hour == 24 and minute):
        raise ValueError("Unsupported time")
    return hour * 60 + minute


def day_set(value):
    if not value:
        return set(range(7))
    days = set()
    for part in value.split(","):
        first, sep, last = part.partition("-")
        start, finish = DAYS.index(first), DAYS.index(last if sep else first)
        days.update((start + shift) % 7 for shift in range((finish - start) % 7 + 1))
    return days


def posted_open(schedule, arrival):
    if not schedule:
        return None
    if schedule.strip() == "24/7":
        return True
    result = False
    weekday = arrival.weekday()
    minutes = arrival.hour * 60 + arrival.minute
    for clause in schedule.split(";"):
        match = re.fullmatch(r"(?:(\S+)\s+)?(off|closed|\d{2}:\d{2}-\d{2}:\d{2}(?:,\s*\d{2}:\d{2}-\d{2}:\d{2})*)",
                             clause.strip())
        if not match:
            return None
        weekdays, times = match.groups()
        try:
            days = day_set(weekdays)
            spans = [tuple(map(clock_minutes, span.strip().split("-"))) for span in times.split(",")] if times not in {"off", "closed"} else []
        except ValueError:
            return None
        if not spans and weekday in days:
            result = False
        for start, end in spans:
            if start == end:
                return None
            if end > start and weekday in days and start <= minutes < end:
                result = True
            if end < start and ((weekday in days and minutes >= start)
                                or ((weekday - 1) % 7 in days and minutes < end)):
                result = True
    return result


def width_evidence(tags, observations, frontage):
    if tags["highway"] in WALK_ONLY:
        return None
    raw = tags.get("width:carriageway", tags.get("width", "")).strip()
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:m)?", raw)
    if match and .5 <= float(match[1]) <= 50:
        width = float(match[1])
        return width, width, "OSM width tag", .70, []
    if observations:
        observation = observations[0]
        return *observation["width_m"], observation.get("basis", "Published estimate"), .50, [point_source(observation)]
    lanes = tags.get("lanes", "")
    if lanes.isdigit() and 1 <= int(lanes) <= 8:
        count = int(lanes)
        low, high = LANE_WIDTH_BANDS.get(count, (count * 3, count * 3.5))
        return low, high, "Mapped lane count", .47, []
    bounds = WIDTH_CLASSES.get(tags["highway"])
    if bounds and frontage and bounds[0] + .5 <= frontage["frontage_gap_m"] < bounds[1]:
        return bounds[0], frontage["frontage_gap_m"], "Frontage-constrained estimate", .27, []
    return (*bounds, "Road-class estimate", .22, []) if bounds else None


def length_factor(path, samples, total):
    known = sum(edge.length * samples[edge.way][1] for edge in path if edge.way in samples)
    delta = sum(edge.length * (samples[edge.way][0] - UNKNOWN) * samples[edge.way][1]
                for edge in path if edge.way in samples)
    return UNKNOWN + delta / total, known / total


def nearby(path, points, coord, radius):
    travelled = 0
    best = (float("inf"), 0, None, None)
    for edge in path:
        a, b = points[edge.start], points[edge.end]
        near = projection(coord, a, b)
        distance = metres(coord, near)
        if distance < best[0]:
            best = (distance, travelled + metres(a, near), edge.way, near)
        travelled += edge.length
    return best if best[0] <= radius else None


def factor(title, state, description, value, coverage, sources=(), records=()):
    unique = {source["url"]: source for source in sources}
    return {"title": title, "state": state, "description": description, "value": value,
            "coverage": coverage, "sources": list(unique.values()), "records": list(records)}


class ScoreModel:
    def __init__(self, graph, records, inventory, frontages):
        self.graph = graph
        self.records = records
        self.inventory = inventory
        self.frontages = frontages

    def assess(self, path, points, departure):
        way_ids = list(dict.fromkeys(edge.way for edge in path))
        tags = {way: self.graph.ways[way] for way in way_ids}
        total = sum(edge.length for edge in path)
        factors = {
            "lighting": self.lighting(path, points, tags, total, departure.date()),
            "width": self.width(path, tags, total),
            "business": self.business(path, points, departure, total),
            "walking": self.walking(path, points, tags, total),
            "surface": self.surface(path, tags, total),
        }
        incidents, caution = self.incidents(path, points, departure.date())
        factors["incidents"] = incidents
        weighted = sum(WEIGHTS[key] * item["value"] for key, item in factors.items() if key in WEIGHTS)
        coverage = round(sum(WEIGHTS[key] * item["coverage"] for key, item in factors.items() if key in WEIGHTS))
        for key, item in factors.items():
            item["evidence_percent"] = round(item.pop("coverage") * 100)
            item["contribution"] = round(item.pop("value") * WEIGHTS.get(key, 0), 2)
        factors["incidents"]["contribution"] = -round(caution, 2)
        return {
            "score": round(max(0, min(100, weighted - caution)), 2),
            "evidence_percent": coverage,
            "confidence": "Limited" if coverage >= 45 else "Low",
            "factors": factors,
        }

    def lighting(self, path, points, tags, total, when):
        samples = {way: (.87 if item["lit"] == "yes" else .08, .65) for way, item in tags.items()
                   if item.get("lit") in {"yes", "no"}}
        mapped_metres = sum(edge.length for edge in path if tags[edge.way].get("lit") == "yes")
        lamps = [record for record in self.inventory["lamps"]
                 if nearby(path, points, record["coords"], 16)]
        matched_photos = [(record, match[2]) for record in self.records["lighting_observations"]
                          if record["observed_on"] <= when.isoformat()
                          and (match := nearby(path, points, record["coords"], 17))
                          and match[2] in record["way_ids"]]
        photos = [record for record, _ in matched_photos]
        visual = [record for record in photos if not record.get("historical")]
        historical = [record for record in photos if record.get("historical")]
        historical_used = sum(
            record.get("historical", False) and way not in samples
            and all(metres(record["coords"], newer["coords"]) > 25 for newer in lamps + visual)
            for record, way in matched_photos
        )
        road_names = {item.get("name") for item in tags.values()}
        corridor = [record for record in self.records["lighting_corridors"]
                    if record["road_name"] in road_names and record["observed_on"] <= when.isoformat()]
        notices = [point_source(record) for record in historical + corridor]
        value, coverage = length_factor(path, samples, total)
        count = len(lamps) + len(visual)
        point_coverage = min(.48, (count + historical_used) * 25 / total * .68)
        value += (.82 - UNKNOWN) * min(1 - coverage, point_coverage)
        coverage = min(1, coverage + point_coverage)
        if not count and not samples:
            if historical:
                description = (f"{len(historical)} approximate fixture locations matched to historical photos. "
                               "The score uses these fixtures at the standard weight. Current presence and operation are unknown.")
                return factor("Street lighting", "Historical fixtures", description, value, coverage, notices, historical + corridor)
            if corridor:
                reported_losses = any(record["status"] == "Reported losses" for record in corridor)
                description = ("Historical lighting is documented and fixtures were later reported stolen on this corridor. Exact fixture locations and current coverage are unknown."
                               if reported_losses else "Historical corridor-level lighting evidence exists. Exact fixture locations and current coverage are unknown.")
                return factor("Street lighting", "Corridor evidence", description, value, coverage, notices, corridor)
            return factor("Street lighting", "Unknown", "No route-linked lighting records available. Streetlight presence is unknown.", value, coverage,
                          [point_source(record) for record in self.records["research"] if record["factor"] == "lighting"])
        detail = f"{round(mapped_metres)} m explicitly mapped as lit. {len(lamps)} mapped lamps and {len(visual)} locations with a visible light fixture."
        if historical:
            detail += f" {len(historical)} historical fixture records, with {historical_used} used at the standard weight."
        return factor("Street lighting", "Observed" if visual else "Mapped",
                      detail + " Operating status is unknown.",
                      value, coverage, [*(way_source(way) for way in samples), *(point_source(record) for record in lamps + visual), *notices],
                      photos + corridor)

    def width(self, path, tags, total):
        methods = Counter()
        records = {}
        source_rows = []
        class_examples = set()
        applicable = low_metres = high_metres = delta = observed_metres = 0.0
        for edge in path:
            way = edge.way
            observations = [record for record in self.records["width_observations"]
                            if way in record["way_ids"]
                            and ("edge_nodes" not in record or list(edge.key[1:]) in record["edge_nodes"])]
            estimate = width_evidence(tags[way], observations, self.frontages.get(str(way)))
            if estimate is None:
                continue
            low, high, method, reliability, sources = estimate
            signal = min(.80, .18 + (low + high) / 36)
            # Width is a modest positive input. Major roads without mapped foot separation receive a cap.
            if tags[way]["highway"] in VEHICLES_FIRST and tags[way].get("sidewalk") not in {"both", "yes", "separate", "left", "right"}:
                signal = min(signal, .50)
            applicable += edge.length
            low_metres += low * edge.length
            high_metres += high * edge.length
            observed_metres += reliability * edge.length
            delta += (signal - UNKNOWN) * reliability * edge.length
            methods[method] += edge.length
            if sources:
                records[observations[0]["id"]] = observations[0]
                source_rows.extend(sources)
            elif method != "Road-class estimate":
                source_rows.append(way_source(way))
            elif way not in class_examples and len(class_examples) < 3:
                class_examples.add(way)
                source_rows.append(way_source(way))
        value, coverage = UNKNOWN + delta / total, observed_metres / total
        if not applicable:
            return factor("Road width", "Unknown", "No road-width evidence applies to this route.", value, coverage)
        if "Mapped lane count" in methods:
            source_rows.extend(point_source(record) for record in self.records["research"]
                               if record["source_label"] == "PMC · carriageway design bands")
        low, high = low_metres / applicable, high_metres / applicable
        detail = f"Approx. {low:.1f}–{high:.1f} m length-weighted road-width band, covering {round(applicable / total * 100)}% of the walk."
        gap_lengths = Counter()
        for edge in path:
            if str(edge.way) in self.frontages and tags[edge.way]["highway"] not in WALK_ONLY:
                gap_lengths[edge.way] += edge.length
        gap_distance = sum(gap_lengths.values())
        if gap_distance:
            average_gap = sum(length * self.frontages[str(way)]["frontage_gap_m"]
                              for way, length in gap_lengths.items()) / gap_distance
            detail += f" Mapped building-to-building gap averaged {average_gap:.1f} m across sampled ways. It includes frontage and setbacks."
            source_rows.extend(way_source(way) for way in gap_lengths)
        basis = ", ".join(f"{method.lower()} {round(length / total * 100)}%" for method, length in methods.most_common())
        return factor("Road width", "Estimated", f"{detail} Basis {basis}. Pedestrian clear width is assessed separately when mapped.",
                      value, coverage, source_rows, records.values())

    def business(self, path, points, departure, total):
        rows = []
        for store in self.inventory["businesses"]:
            match = nearby(path, points, store["coords"], 32)
            if not match:
                continue
            arrival = departure + timedelta(minutes=match[1] / WALK_M_PER_MINUTE)
            is_open = posted_open(store.get("hours"), arrival)
            rows.append({"name": store["name"], "status": {True: "Listed open", False: "Listed closed", None: "Hours unknown"}[is_open],
                         "arrival": arrival.strftime("%H:%M"), "distance": round(match[0]), "hours": store.get("hours"),
                         "source_label": store["source_label"], "url": store["url"], "method": store["method"],
                         "observed_on": store.get("as_of")})
        opened = sum(item["status"] == "Listed open" for item in rows)
        known = sum(item["status"] != "Hours unknown" for item in rows)
        if not rows:
            return factor("Shops & activity", "Unknown", "No eligible shop listings within 32 m of this route. Actual activity is unknown.", UNKNOWN, 0)
        units = max(1, total / 500)
        signal = .15 * (1 - exp(-len(rows) / 2 / units)) + .45 * (1 - exp(-opened / units))
        coverage = min(.72, .12 + .50 * known / len(rows))
        text = f"{len(rows)} listed within 32 m. {opened} listed open at estimated passing time. {len(rows) - known} have unknown hours."
        return factor("Shops & activity", "Posted hours" if known else "Mapped", text,
                      min(.92, UNKNOWN + signal), coverage, map(point_source, rows), rows) | {"places": len(rows), "open": opened}

    def walking(self, path, points, tags, total):
        samples = {}
        for way, item in tags.items():
            street = item["highway"]
            sidewalk = item.get("sidewalk")
            if street == "steps":
                samples[way] = (.13, .75)
            elif street in {"footway", "pedestrian"} or sidewalk in {"yes", "both", "separate", "left", "right"}:
                samples[way] = (.82, .70)
            elif sidewalk in {"no", "none"}:
                samples[way] = (.10, .70)
            elif street in {"path", "living_street"}:
                samples[way] = (.53, .38)
        controlled = [crossing for crossing in self.inventory["crossings"]
                      if crossing["controlled"] and nearby(path, points, crossing["coords"], 9)]
        value, coverage = length_factor(path, samples, total)
        value += min(.08, len(controlled) * .018)
        steps = sum(edge.length for edge in path if tags[edge.way]["highway"] == "steps")
        facilities = sum(edge.length for edge in path if edge.way in samples and samples[edge.way][0] >= .82)
        description = f"{round(facilities)} m of mapped pedestrian way or sidewalk-tagged streets. {round(steps)} m of mapped steps. {len(controlled)} mapped marked or signalized crossings nearby. Continuity and accessibility remain unverified."
        return factor("Footways & crossings", "Mapped" if samples or controlled else "Unknown", description, value,
                      min(1, coverage + min(.1, len(controlled) * .025)),
                      [*(way_source(way) for way in samples), *(point_source(record) for record in controlled)])

    def surface(self, path, tags, total):
        samples = {way: (.78 if item["surface"] in PAVED else .24, .63)
                   for way, item in tags.items() if item.get("surface") in PAVED | {"unpaved", "dirt", "ground", "gravel", "sand", "mud"}}
        value, coverage = length_factor(path, samples, total)
        known = round(100 * sum(edge.length for edge in path if edge.way in samples) / total)
        message = (f"Surface is tagged on {known}% of this route. Tags describe the mapped road or path surface. Current defects and obstructions remain unknown."
                   if samples else "No relevant surface tags along the route. Obstructions and current condition are unknown.")
        return factor("Walking surface", "Mapped" if samples else "Unknown", message, value, coverage, map(way_source, samples))

    def incidents(self, path, points, when):
        nearby_reports = []
        area_reports = []
        caution = 0
        for record in self.records["incidents"]:
            published = date.fromisoformat(record["published"])
            age = (when - published).days
            if age < 0 or age > 730:
                continue
            row = record.copy()
            radius = record.get("radius_m", 0)
            match = nearby(path, points, record["coords"], radius) if record.get("coords") and radius > 0 else None
            if match:
                age_multiplier = exp(-age / 365)
                distance_multiplier = max(0, 1 - match[0] / radius)
                deduction = record["caution"] * age_multiplier * distance_multiplier
                nearby_reports.append(row | {
                    "status": "Approximate route match",
                    "calculation": {"age_days": age, "age_multiplier": age_multiplier,
                                    "distance_m": match[0], "closest_coords": match[3],
                                    "distance_multiplier": distance_multiplier,
                                    "deduction": deduction},
                })
                caution += deduction
            elif not record.get("coords"):
                area_reports.append(row | {"status": "Area context"})
        total = len(nearby_reports)
        report_text = f"{total} nearby dated report{'s' if total != 1 else ''} with an identifiable location. {len(area_reports)} broader area reports."
        state = "News context" if total or area_reports else "Unknown"
        sources = [point_source(record) for record in nearby_reports + area_reports]
        return factor("Reported incidents", state,
                      report_text + " Selective news coverage cannot establish a street-level crime rate.",
                      0, 0, sources, nearby_reports + area_reports), min(8, caution)
