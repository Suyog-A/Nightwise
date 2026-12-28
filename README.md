# Nightwise

Nightwise is a walking-route planner for the area around VIT Pune’s Bibwewadi campus. Pick two places and a departure time to compare routes by distance, walking time, and the evidence behind each safety score.

[Try Nightwise](https://nightwise-isqo.onrender.com/). The free Render instance may take about a minute to wake up after being idle.

![Live Nightwise comparison of three walking routes from VIT Pune to VIT Girls Hostel at 8 p.m. IST](docs/nightwise-hostel-comparison.jpg)

## Try a route

The app opens with **VIT Pune → Indira Nagar Bus Stop** at 8 p.m. IST. You can choose another landmark, including **VIT Girls Hostel (Laxmi Narayan)**, or set either endpoint with **Pick on map**.

Click a route to see its evidence. The table under **What shapes the score** compares the two highest-scoring routes. If an incident affects the score, **Show on map** zooms to the approximate reported location, its match radius, and the closest points on the routes.

## Run locally

You’ll need Python 3.11 or newer. The app uses the standard library and comes with its map and evidence files, so it can run offline.

```bash
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

## How the score works

| Factor | Points available |
| --- | ---: |
| Street lighting | 32 |
| Road width | 18 |
| Shops and activity | 25 |
| Footways and crossings | 15 |
| Walking surface | 10 |

Nightwise estimates when you’ll pass each business and checks its posted hours. Its lighting evidence comes from mapped tags and dated photos. Road widths can also come from imagery, lane counts, or estimates based on road type and building setbacks.

A dated incident near a route can reduce its score. The adjustment gets smaller as the report ages and as the route passes farther from the reported location. Deductions are capped at eight points per route.

The score is a way to compare routes using the evidence we have. Conditions may change, and a photo of a streetlight can only show whether it was present when the image was taken. Check the evidence coverage and source links alongside the score.

## Data and maintenance

- [Map snapshot](data/osm_snapshot.json) contains the walking network and map features. [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright)
- [Evidence records](data/evidence.json) contain pilot locations, business hours, lighting and width observations, incident reports, and source links.
- [Street frontages](data/street_frontages.json) contains estimates of the space between buildings along sampled streets.
- [Panoramax catalog](data/panoramax_catalog.json) records the imagery search results.

Run the test suite and the JavaScript syntax check:

```bash
python -m unittest discover -s tests -v
node --check static/app.js
```

To update the map, run `python scripts/collect_osm.py` followed by `python scripts/estimate_frontages.py`. Restart the app, rerun the tests, and check that curated observations still point to the right mapped streets.

## Deploy on Render

The root [render.yaml](render.yaml) defines the free Python web service. It runs the tests during the build and uses `/api/health` to check that the app is ready. Connect the repository as a [Render Blueprint](https://render.com/docs/blueprint) to deploy your own copy.
