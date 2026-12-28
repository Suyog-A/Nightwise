from datetime import datetime
from itertools import permutations
import json
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app import IST, Nightwise, create_server
from routing import Edge, Graph, metres
from scoring import ScoreModel, posted_open


def request_body(start="vit", end="indira", time="20:00"):
    return {"start": start, "end": end, "date": "2026-12-16", "time": time}


class NightwiseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Nightwise()

    def test_incident_deduction_is_smaller_on_the_farther_hostel_route(self):
        trip = self.app.routes(request_body(end="vit-girls-hostel") | {"date": "2026-12-28"})
        routes = {route["id"]: route for route in trip["routes"]}
        east, west = (routes[key]["factors"]["incidents"] for key in ("route-2", "route-3"))
        self.assertLess(east["contribution"], west["contribution"])
        for factor in (east, west):
            report, = (row for row in factor["records"] if "calculation" in row)
            calculation = report["calculation"]
            self.assertAlmostEqual(calculation["distance_m"],
                                   metres(report["coords"], calculation["closest_coords"]))
            self.assertAlmostEqual(1 - calculation["distance_m"] / report["radius_m"],
                                   calculation["distance_multiplier"])

    def test_all_directed_landmark_pairs_have_distinct_scored_routes(self):
        for start, end in permutations(self.app.places, 2):
            with self.subTest(start=start, end=end):
                routes = self.app.routes(request_body(start, end))["routes"]
                expected = 4 if (start, end) == ("vit", "indira") else 3
                self.assertEqual(expected, len(routes))
                self.assertEqual(expected, len({tuple(map(tuple, route["geometry"])) for route in routes}))
                self.assertEqual(1, sum(route["shortest"] for route in routes))
                for route in routes:
                    self.assertTrue(0 <= route["score"] <= 100)
                    self.assertTrue(0 <= route["evidence_percent"] <= 100)
                    self.assertEqual(6, len(route["factors"]))
                    self.assertEqual(len(route["geometry"]), len(set(route["geometry"])))

    def test_shelar_road_option_has_low_overlap_and_route_linked_evidence(self):
        paths, _, _ = self.app.graph.alternatives(self.app.location("vit"), self.app.location("indira"),
                                                  include_low_overlap_option=True)
        self.assertEqual(4, len(paths))
        extra_path = paths[-1]
        extra_length = sum(edge.length for edge in extra_path)
        for path in paths[:3]:
            keys = {edge.key for edge in path}
            shared = sum(edge.length for edge in extra_path if edge.key in keys)
            self.assertLessEqual(shared / min(extra_length, sum(edge.length for edge in path)), .25)

        routes = self.app.routes(request_body())["routes"]
        extra, = (route for route in routes if route["low_overlap_option"])
        self.assertIn("Shelar Road", extra["street_names"])
        factors = extra["factors"]
        fixture_records = [row for row in factors["lighting"]["records"] if "coords" in row]
        self.assertEqual(4, len(fixture_records))
        self.assertEqual(1, sum(row.get("historical", False) for row in fixture_records))
        self.assertEqual({"shelar-road-aerial-width", "pmt-colony-aerial-width", "hostel-svm-east-width"},
                         {row["id"] for row in factors["width"]["records"]})
        for key in ("lighting", "width", "business", "walking", "surface"):
            self.assertGreater(factors[key]["evidence_percent"], 0, key)

    def test_updated_lighting_on_matching_routes(self):
        routes = self.app.routes(request_body())["routes"]
        matched = [route["factors"]["lighting"] for route in routes
                   if "Swami Vivekanand Marg" in route["street_names"] and not route["low_overlap_option"]]
        self.assertTrue(matched)
        for factor in matched:
            self.assertEqual("Observed", factor["state"])
            self.assertEqual(3, factor["evidence_percent"])
            self.assertAlmostEqual(factor["contribution"], 10.75, delta=.1)
            self.assertEqual(2, sum(row.get("historical", False) for row in factor["records"]))
            self.assertEqual(2, sum(row.get("observed_on") == "2026-02" for row in factor["records"]))
            self.assertTrue(any(record.get("footpath_lux") == 13 for record in factor["records"]))
            self.assertTrue(any(record.get("reported_fixture_count") == 100 for record in factor["records"]))
        mahesh = next(route["factors"]["lighting"] for route in routes
                       if "Mahesh Society Road" in route["street_names"])
        self.assertEqual("Observed", mahesh["state"])
        self.assertEqual({"upper-market-campus-202602", "hostel-east-connector-202602"},
                         {row["id"] for row in mahesh["records"]})

    def test_all_hostel_routes_use_photo_and_sampled_width_evidence(self):
        routes = self.app.routes(request_body(end="vit-girls-hostel"))["routes"]
        self.assertEqual(3, len(routes))
        for route in routes:
            factors = route["factors"]
            self.assertEqual("Observed", factors["lighting"]["state"])
            self.assertTrue(any(row["id"].startswith("hostel-") for row in factors["width"]["records"]))
        self.assertEqual(1, sum(any(row["id"] == "hostel-east-lane-202205"
                                    for row in route["factors"]["lighting"]["records"])
                                for route in routes))

    def test_newer_fixture_supersedes_nearby_historical_photo(self):
        app = self.app
        paths, points, _ = app.graph.alternatives(app.location("vit"), app.location("indira"))
        earlier, other = (record for record in app.evidence["lighting_observations"]
                          if record["observed_on"] == "2017-11-18")
        newer = earlier | {"historical": False, "observed_on": "2026-12-01"}
        when = datetime(2026, 12, 19, 20, tzinfo=IST)
        results = []
        for photos in ([earlier, other, newer], [other, newer], [earlier, other]):
            records = app.evidence | {"lighting_observations": photos}
            scorer = ScoreModel(app.graph, records, app.inventory, app.frontages)
            results.append(scorer.assess(paths[0], points, when)["factors"]["lighting"])
        self.assertEqual(results[0]["contribution"], results[1]["contribution"])
        self.assertEqual(results[0]["evidence_percent"], results[1]["evidence_percent"])
        self.assertEqual(results[1]["contribution"], results[2]["contribution"])
        self.assertEqual(results[1]["evidence_percent"], results[2]["evidence_percent"])

    def test_mapped_lighting_increases_the_factor(self):
        found = self.app.routes(request_body(end="medical"))["routes"]
        self.assertTrue(any(route["factors"]["lighting"]["state"] == "Mapped" for route in found))
        for route in found:
            self.assertGreater(route["factors"]["lighting"]["contribution"], 32 * .32)

    def test_posted_open_time_changes_business_input(self):
        evening = self.app.routes(request_body())["routes"]
        late = {route["id"]: route for route in self.app.routes(request_body(time="23:55"))["routes"]}
        self.assertTrue(any(
            route["factors"]["business"].get("open", 0) > late[route["id"]]["factors"]["business"].get("open", 0)
            and route["score"] > late[route["id"]]["score"] for route in evening))

    def test_weekday_and_overnight_hours(self):
        saturday = datetime(2026, 12, 19, 0, 15, tzinfo=IST)
        self.assertIs(posted_open("Fr 16:30-00:45", saturday), True)
        self.assertIs(posted_open("Sa 16:30-00:45", saturday), False)
        self.assertIs(posted_open("Mo-Su 10:00-21:00; PH off", saturday), None)
        self.assertIs(posted_open("24/7", saturday), True)

    def test_unknown_evidence_still_returns_a_number(self):
        graph = Graph([])
        graph.ways[1] = {"highway": "cycleway"}
        points = {1: (18.464, 73.868), 2: (18.465, 73.868)}
        scorer = ScoreModel(graph, self.app.evidence, {"crossings": [], "businesses": [], "lamps": []}, {})
        assessed = scorer.assess((Edge(1, 1, 2, 111, 111),), points, datetime(2026, 12, 16, 20, tzinfo=IST))
        self.assertEqual(32, assessed["score"])
        self.assertEqual(0, assessed["evidence_percent"])

    def test_custom_points_snap_and_outside_points_are_rejected(self):
        start = [18.46447, 73.86777]
        result = self.app.routes(request_body(start, "indira"))
        self.assertTrue(result["routes"])
        self.assertLess(result["snap_distance_m"][0], 3)
        with self.assertRaisesRegex(ValueError, "outside"):
            self.app.routes(request_body([0, 0], "indira"))

    def test_generated_frontages_match_snapshot(self):
        self.assertGreater(len(self.app.frontages), 300)
        self.assertTrue(all(row["attempted"] >= row["samples"] >= 2 for row in self.app.frontages.values()))


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = create_server(0)
        cls.thread = Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.root = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()

    def read(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        with urlopen(Request(self.root + path, data=data), timeout=10) as reply:
            return reply.read()

    def test_application_and_data_are_served(self):
        self.assertIn(b"Plan your", self.read("/"))
        self.assertEqual("ok", json.loads(self.read("/api/health"))["status"])
        self.assertEqual("vit", json.loads(self.read("/api/pilot"))["defaults"]["start"])
        map_data = json.loads(self.read("/api/map"))
        self.assertTrue(map_data["layers"]["major"])
        self.assertEqual(4, len(map_data["historical_lamps"]))
        self.assertEqual(7, len(map_data["lamps"]))
        self.assertEqual(4, len(json.loads(self.read("/api/routes", request_body()))["routes"]))

    def test_invalid_route_gets_a_clear_error(self):
        with self.assertRaises(HTTPError) as error:
            self.read("/api/routes", request_body("vit", "vit"))
        with error.exception as reply:
            self.assertEqual(400, reply.code)
            self.assertIn("apart", json.loads(reply.read())["error"])


if __name__ == "__main__":
    unittest.main()
