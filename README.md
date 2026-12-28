# Nightwise

Nightwise compares after-dark walking routes around **VIT Pune’s Bibwewadi campus**. The prototype runs against a bundled map and evidence snapshot, so route planning, the basemap, and scoring work offline.

## Run

Use Python 3.11 or newer. From this folder:

```powershell
python app.py
```

Open [Nightwise](http://127.0.0.1:5000). The opening trip is VIT Pune to Indira Nagar Bus Stop at 8 p.m. IST. The fourth walk via Shelar Road is marked **Low overlap**. Shared mapped walking edges account for at most about 13% of the shorter route in each comparison with the other options. Choose any two different landmarks, or use **Pick on map** to set custom points. Every route the graph returns receives a score. Custom points can yield fewer than three options when the mapped network has no third sufficiently distinct route. Compare a different time to see the effect of business schedules.

Click a route to see the evidence behind it. **Data & scoring method** links the source audit and explains the limits. The prototype binds to localhost by default and needs no API keys or Python packages beyond the standard library.

## Deploy on Render

Connect this repository as a [Render Blueprint](https://render.com/docs/blueprint) using the root `render.yaml`. The Blueprint creates a free Python web service, runs the test suite during the build, and starts Nightwise on Render's assigned port. Render checks `/api/health` before sending traffic to the app. The free service can take a moment to wake up after being idle.

## Data inventory

| File | Contents |
| --- | --- |
| [data/osm_snapshot.json](data/osm_snapshot.json) | OpenStreetMap’s 14 December 2026 UTC snapshot for a 1,450 m discovery radius around Bibwewadi campus. Includes stable OSM IDs, highway and access tags, geometry, surface, lamp and crossing queries, buildings, and businesses. [© OpenStreetMap contributors, ODbL](https://www.openstreetmap.org/copyright). |
| [data/street_frontages.json](data/street_frontages.json) | Building-to-building street gaps estimated for 364 mapped ways. Records store the snapshot timestamp, OSM way IDs, building IDs, and accepted and attempted sample counts. |
| [data/evidence.json](data/evidence.json) | Pilot landmarks, dated business listings, historical corridor lighting and lux readings, selected incident reports, and the research audit. |
| [data/panoramax_catalog.json](data/panoramax_catalog.json) | Metadata and links from the open imagery catalog search. Its two results share a camera location. The imagery review produced no reliable fixture record. |

The lighting investigation found six OSM ways tagged as lit and zero mapped lamp points in the loaded extract. The 2018 mobility plan reports corridor-level footpath and carriageway readings. The Bibvewadi complete-street project documents historical lighting installation on Swami Vivekanand Road, and July 2026 reporting cites the PMC’s disclosure that 100 decorative LEDs had been stolen on that road. The score uses route-linked tags or eligible geolocated fixture observations. Current placement, coverage and operating status remain unknown where those inputs are missing. [2018 mobility plan, tables 4-69 and 4-70](https://www.scribd.com/document/617059752/1-CMP) · [NIUA project case study](https://niua.in/intranet/sites/default/files/2349.pdf#page=81) · [July 2026 report quoting PMC](https://www.freepressjournal.in/pune/pune-crime-100-led-streetlights-worth-1575-lakh-stolen-pmc-police-yet-to-crack-case)

The two original Swami Vivekanand Marg walks match two streetlight locations in 2017 Mapillary photographs. The Shelar Road walk matches three February 2026 fixtures and one November 2022 fixture at a location without newer confirming imagery. The app shows approximate pins via **Show evidence points** and links the photographs in **Street lighting**. A route-matched historical photo counts at the same weight as another fixture record where the matched segment lacks a lighting tag and there is no newer fixture record within 25 m. The photo date is always shown. Current presence and operation remain unknown. [2017 northern fixture](https://www.mapillary.com/app/?pKey=525440658473216&focus=photo) · [2017 southern fixture](https://www.mapillary.com/app/?pKey=325113305796928&focus=photo) · [Shelar Road fixture](https://www.google.com/maps/@?api=1&map_action=pano&pano=Pl9mdZj_hfgQMM8jn9gEXA&heading=265&pitch=5) · [2022 PMT Colony fixture](https://www.google.com/maps/@?api=1&map_action=pano&pano=pj_3mfvHfftHqp7F32WvdA&heading=252&pitch=54)

The width estimator uses OSM width tags when present, then a source-linked estimate or a mapped lane count where available. The Shelar Road and PMT Colony Road overhead-image ranges apply to the sampled map edges. For other streets the estimator uses a low-confidence road-class range. On ways with enough mapped frontage samples, it can cap the range using the perpendicular building-to-building gap. The gap includes setbacks and may include sidewalks. The bundled snapshot has zero explicit width tags and 28 lane-count tags. [Shelar Road sample](https://www.google.com/maps/@18.471367,73.86551,81m/data=!3m1!1e3) · [PMT Colony Road sample](https://www.google.com/maps/@18.4681757,73.8705618,81m/data=!3m1!1e3) · [PMC carriageway design bands](https://adc-ecos.enlightcloud.com/1133pmcwebsitev2/s3fs-public/2025-03/pmcGoodStreetDevelopmentPractices2024.pdf#page=17)

The pilot uses public sources only. Shop schedules are posted hours, and the app evaluates each at estimated passing time in IST. Incident reports with an identifiable location may apply a small distance- and age-limited adjustment. Broader reports are displayed as neighbourhood context. The incident sample does not establish a crime rate. No personal names or private residential addresses are stored from the reports.

## Scoring and routing

- The index weights lighting (32), road width (18), shops and activity (25), footways and crossings (15), and walking surface (10). Unknown inputs start from 32/100 and evidence moves the index up or down. The incident adjustment is capped at eight points. The API includes per-factor contributions and weighted evidence strength so similar ranks with sparse evidence are easy to interpret.
- Wider road bands can raise the width factor, with a cap on major roads if foot separation is missing. Only mapped sidewalks, paths, steps, or marked crossings affect the walking infrastructure factor.
- The routing engine snaps points to mapped public walking segments, uses mapped intersections and foot restrictions, and prefers distinct alternatives without unreasonable detours. The shortest option remains in the comparison. The shortest route uses estimated walking effort with a modest steps penalty.
- This score compares conditions supported by available evidence. It is not an estimate of the chance that a particular walk will be safe. Field checks, measured widths, operating status, public-space activity, and continuous pedestrian accessibility remain data gaps.

## Verification and refresh

```powershell
python -m unittest discover -s tests -v
node --check static/app.js
```

To refresh the public OSM extract and regenerate the corresponding frontage estimates:

```powershell
python scripts/collect_osm.py
python scripts/estimate_frontages.py
```

Restart the server after changing data. The OSM refresh can alter network connectivity and counts. Re-run the landmark tests and review any way IDs used in curated observations.
