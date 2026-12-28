"use strict";

const icons = {
  pin: '<path d="M20 10c0 5.3-8 11-8 11S4 15.3 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
  circle: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="2.3" fill="currentColor"/>',
  map: '<path d="m3 5 6-2 6 2 6-2v16l-6 2-6-2-6 2V5Zm6-2v16m6-14v16"/>',
  swap: '<path d="M4 8h15m-4-4 4 4-4 4M20 16H5m4-4-4 4 4 4"/>',
  chevron: '<path d="m6 9 6 6 6-6"/>',
  arrow: '<path d="M4 12h15m-6-6 6 6-6 6"/>',
  diagonal: '<path d="M6 18 18 6m-9 0h9v9"/>',
  crosshair: '<circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3"/>',
  focus: '<path d="M8 4H4v4m12-4h4v4M4 16v4h4m12-4v4h-4"/><circle cx="12" cy="12" r="3"/>',
  north: '<path d="m12 3 5 16-5-3-5 3 5-16Z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5m0-8h.01"/>',
  walk: '<circle cx="13" cy="4" r="2"/><path d="m10 21 3-6-3-3 2-5 3 4h4m-7-4-5 2-2 4m8 2 3 6"/>',
  signpost: '<path d="M12 2v20M5 5h12l3 3-3 3H5V5Zm14 9H7l-3 3 3 3h12v-6Z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  ruler: '<path d="m3 15 12-12 6 6L9 21l-6-6Zm6-6 2 2m1-5 2 2m-8 5 2 2"/>',
  layers: '<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
  shield: '<path d="m12 3 7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6l7-3Z"/><path d="m9 12 2 2 4-4"/>',
  bulb: '<path d="M9 17v-2a6 6 0 1 1 6 0v2H9Zm1 4h4M9 18h6"/>',
  store: '<path d="M4 11h16v10H4V11Zm-1 0 2-7h14l2 7m-11 9v-5h4v5M8 4l-1 7m9-7 1 7"/>',
  road: '<path d="M7 3 3 21m14-18 4 18M12 3v4m0 3v4m0 3v4"/>',
  surface: '<path d="M3 5h18v14H3zM3 12h18M8 5v7m8 0v7"/>',
  incident: '<path d="M12 3 2 20h20L12 3Zm0 6v4m0 3h.01"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
};

const routeColors = ["#d3f568", "#a0a9ff", "#efbc82", "#81d5cc"];
const factorIcons = {lighting: "bulb", width: "road", business: "store", walking: "walk", surface: "surface", incidents: "incident"};
const ns = "http://www.w3.org/2000/svg";
const byId = id => document.getElementById(id);
const form = byId("route-form");
const start = byId("start");
const end = byId("end");
const dateInput = byId("date");
const timeInput = byId("time");
const results = byId("route-results");
const map = byId("map");
const welcomeScreen = byId("welcome-screen");
const searchScreen = byId("search-screen");
const WELCOME_DURATION = 4000;
const SEARCH_MIN_DURATION = 1150;
const ROUTE_TIMEOUT = 12000;
const placeState = {start: null, end: null};
let pilot;
let mapData;
let response;
let activeRoute;
let picking = null;
let showPoints = false;
let requestNumber = 0;
let view = {x: -500, y: -280, width: 1000, height: 560};

function icon(name) {
  return `<svg xmlns="${ns}" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || ""}</svg>`;
}

function populateIcons(root = document) {
  for (const node of root.querySelectorAll("[data-icon]")) node.innerHTML = icon(node.dataset.icon);
}

function html(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

function svg(tag, attributes, parent) {
  const element = document.createElementNS(ns, tag);
  for (const [key, value] of Object.entries(attributes)) element.setAttribute(key, value);
  if (parent) parent.append(element);
  return element;
}

function symbol(name, className) {
  const element = html("span", className);
  element.innerHTML = icon(name);
  element.style.display = "inline-grid";
  element.style.placeItems = "center";
  return element;
}

function link(label, url) {
  const a = html("a", "", label);
  if (typeof url === "string" && /^https:\/\//.test(url)) a.href = url;
  a.target = "_blank";
  a.rel = "noopener";
  return a;
}

async function api(url, options) {
  const reply = await fetch(url, options);
  const data = await reply.json();
  if (!reply.ok) throw new Error(data.error || "Nightwise could not complete the request.");
  return data;
}

function useMessage(text = "") {
  const message = byId("message");
  message.textContent = text;
  message.hidden = !text;
}

function makeOptions(select, current, kind) {
  const options = pilot.places.map(place => new Option(place.name, place.id));
  if (placeState[kind]) options.push(new Option(placeState[kind].name, "custom"));
  select.replaceChildren(...options);
  select.value = current;
}

function locationValue(kind) {
  const value = byId(kind).value;
  return value === "custom" ? placeState[kind].coords : value;
}

function setPlace(kind, coords, name) {
  placeState[kind] = {coords, name};
  makeOptions(byId(kind), "custom", kind);
}

function shortDistance(metres) {
  return metres >= 1000 ? `${(metres / 1000).toFixed(2)} km` : `${metres} m`;
}

function routeLabel(index) {
  return index === 0 ? "Highest score" : `Alternative ${index}`;
}

function showResults() {
  const routes = response?.routes || [];
  const departure = response ? response.departure.slice(11, 16) : timeInput.value;
  byId("route-count").textContent = routes.length ? `${routes.length} walking option${routes.length === 1 ? "" : "s"} · ${departure} IST` : "No walking routes found";
  results.replaceChildren();
  byId("route-legend").replaceChildren();
  if (!routes.length) results.append(html("p", "empty-panel", "These points don’t connect on the mapped walking network. Try a nearby public street or choose two pilot landmarks."));
  for (const [index, route] of routes.entries()) {
    const color = routeColors[index];
    const selected = route.id === activeRoute;
    const card = html("button", "route-card");
    card.type = "button";
    card.dataset.route = route.id;
    card.style.setProperty("--route-color", color);
    card.setAttribute("aria-pressed", String(selected));
    const copy = html("span", "route-copy");
    const title = html("span", "route-title", routeLabel(index));
    if (route.shortest) title.append(html("span", "route-badge", "Shortest"));
    if (route.low_overlap_option) title.append(html("span", "route-badge", "Low overlap"));
    const street = html("span", "route-via", route.street_names.join(" · "));
    street.style.display = "block";
    street.title = route.street_names.join(" · ");
    const meta = html("span", "route-meta");
    for (const [name, label] of [["clock", `${route.duration_min} min`], ["ruler", shortDistance(route.distance_m)], ["shield", `${route.confidence} confidence`]]) {
      const item = html("span");
      item.append(symbol(name), document.createTextNode(label));
      meta.append(item);
    }
    const panel = html("span", "route-score");
    const score = html("strong", "", route.score.toFixed(2));
    score.append(html("small", "", "/100"));
    panel.append(score, html("span", "", "Safety score"));
    copy.append(title, street, meta);
    card.append(copy, panel);
    card.addEventListener("click", () => selectRoute(route.id));
    results.append(card);
    const legend = html("button", "legend-route");
    legend.type = "button";
    legend.dataset.route = route.id;
    legend.setAttribute("aria-pressed", String(selected));
    legend.style.setProperty("--route-color", color);
    legend.append(html("i"), document.createTextNode(routeLabel(index)));
    legend.addEventListener("click", () => selectRoute(route.id));
    byId("route-legend").append(legend);
  }
}

function selectRoute(id) {
  activeRoute = id;
  for (const button of document.querySelectorAll("button[data-route]")) {
    button.setAttribute("aria-pressed", String(button.dataset.route === id));
  }
  showFactors();
  drawRoutes();
}

function showFactorComparison({start, end} = {}) {
  const container = byId("factor-comparison");
  container.replaceChildren();
  const routes = response?.routes.slice(0, 2);
  if (!routes || routes.length < 2) return;

  const table = html("table");
  table.append(html("caption", "", "Top two routes by score"));
  const header = table.createTHead().insertRow();
  const addHeader = (row, label, scope) => {
    const cell = html("th", "", label);
    cell.scope = scope;
    row.append(cell);
  };
  addHeader(header, "Factor", "col");
  const hostelTrip = start === "vit" && end === "vit-girls-hostel";
  routes.forEach((route, index) => {
    let approach = "";
    if (hostelTrip) {
      // OSM ways for the two carriageways of Swami Vivekanand Marg.
      if (route.way_ids.includes(213850525)) approach = " · West";
      else if (route.way_ids.includes(157288930)) approach = " · East";
    }
    addHeader(header, `${routeLabel(index)}${approach} · ${(route.distance_m / 1000).toFixed(2)} km`, "col");
  });
  const body = table.createTBody();
  for (const [key, factor] of Object.entries(routes[0].factors)) {
    const row = body.insertRow();
    addHeader(row, key === "incidents" ? "Incident adjustment" : factor.title, "row");
    for (const route of routes) {
      row.insertCell().textContent = route.factors[key].contribution.toFixed(2);
    }
    if (key === "incidents") {
      const reports = new Map();
      routes.forEach((route, index) => {
        for (const report of route.factors.incidents.records) {
          if (!report.calculation) continue;
          if (!reports.has(report.id)) reports.set(report.id, {report, matches: []});
          reports.get(report.id).matches.push({label: routeLabel(index), calculation: report.calculation});
        }
      });
      if (reports.size) {
        const cell = body.insertRow().insertCell();
        cell.colSpan = 3;
        const list = html("ul", "incident-calculations");
        for (const {report, matches} of reports.values()) {
          const {age_days, age_multiplier} = report.calculation;
          const entry = html("li");
          const focus = html("button", "small-button incident-focus", "Show on map");
          focus.type = "button";
          focus.addEventListener("click", () => {
            const [x, y] = world(report.coords);
            setView(x, y, report.radius_m * 2.7 * Math.max(1, screenRatio()));
            byId("map-viewport").scrollIntoView({block: "center"});
          });
          entry.append(link(report.name, report.url), focus,
            html("span", "", `Published ${report.published} · ${report.radius_m} m match radius`),
            html("span", "", `Age multiplier: exp(−${age_days} ÷ 365) ≈ ${age_multiplier.toFixed(4)}. Distance multiplier: 1 − distance ÷ radius.`));
          for (const {label, calculation} of matches) {
            const {distance_m, distance_multiplier, deduction} = calculation;
            entry.append(html("span", "", `${label} · ${distance_m.toFixed(1)} m away · ${report.caution.toFixed(2)} base points × ${age_multiplier.toFixed(4)} × ${distance_multiplier.toFixed(4)} ≈ ${deduction.toFixed(2)} points deducted`));
          }
          list.append(entry);
        }
        cell.append(list, html("p", "factor-rounding-note", "Combined incident deductions are capped at 8.00 points per route."));
      }
    }
  }
  const total = table.createTFoot().insertRow();
  addHeader(total, "Safety score / 100", "row");
  for (const route of routes) total.insertCell().textContent = route.score.toFixed(2);
  container.append(table, html("p", "factor-rounding-note", "Totals use unrounded factor points."));
}

function showFactors() {
  const route = response?.routes.find(item => item.id === activeRoute);
  const grid = byId("factor-grid");
  const expanded = new Set([...grid.querySelectorAll("details[open]")].map(node => node.dataset.factor));
  grid.replaceChildren();
  if (!route) {
    byId("evidence-heading-detail").textContent = "Select a route to inspect its evidence.";
    return;
  }
  const index = response.routes.indexOf(route);
  byId("evidence-heading-detail").textContent = `${routeLabel(index)} · ${route.evidence_percent}% weighted evidence coverage · ${route.confidence.toLowerCase()} confidence`;
  for (const [key, item] of Object.entries(route.factors)) {
    const details = html("details", "factor");
    details.dataset.factor = key;
    details.open = expanded.has(key);
    const summary = html("summary");
    const label = html("span");
    const status = key === "business" && item.places ? `${item.open} listed open / ${item.places} nearby` : item.state;
    label.append(html("span", "factor-title", item.title), html("span", "factor-status", status));
    summary.append(symbol(factorIcons[key], "factor-icon"), label, symbol("chevron", "factor-chevron"));
    const body = html("div", "factor-body");
    body.append(html("p", "", item.description));
    if (key !== "incidents") {
      body.append(html("p", "", `${item.contribution.toFixed(2)} / ${pilot.weighting[key]} score points · ${item.evidence_percent}% evidence strength`));
    } else {
      body.append(html("p", "", `${item.contribution.toFixed(2)} point incident adjustment`));
    }
    if (item.records.length) {
      const records = html("ul");
      for (const record of item.records) {
        const row = html("li");
        const description = [record.published || record.observed_on, record.status, record.arrival ? `${record.arrival} IST` : "", record.method].filter(Boolean).join(" · ");
        row.append(link(record.name, record.url));
        if (description) row.append(document.createTextNode(` — ${description}`));
        records.append(row);
      }
      body.append(records);
    }
    const recordLinks = new Set(item.records.map(record => record.url));
    const extraSources = item.sources.filter(source => !recordLinks.has(source.url));
    if (extraSources.length) {
      const sources = html("ul");
      for (const source of extraSources) {
        const row = html("li");
        row.append(link(source.label, source.url));
        sources.append(row);
      }
      body.append(sources);
    }
    details.append(summary, body);
    grid.append(details);
  }
}

function renderSources() {
  const stats = pilot.stats;
  const list = byId("sources-list");
  const inventory = byId("inventory-summary");
  const counts = [`${stats.walking_ways.toLocaleString()} routable OSM ways`, `${stats.businesses} business listings`,
    `${stats.hours} posted schedules`, `${stats.lit_ways} ways tagged lit`, `${stats.lamp_points} OSM lamp points`,
    `${stats.visible_fixture_sites} recent imagery fixture sites`, `${stats.historical_fixture_sites} historical fixture pins`,
    `${stats.tagged_width_ways} OSM width tags`,
    `${stats.tagged_lane_ways} lane tags`, `${stats.frontage_ways} mapped frontage estimates`, `${stats.incidents} dated news reports`];
  inventory.replaceChildren(...counts.map(text => html("span", "", text)));
  const osm = html("li");
  osm.append(link("OpenStreetMap contributors · ODbL", pilot.osm.url),
    document.createTextNode(` — local streets, paths, polygons and amenities from the ${pilot.snapshot.slice(0, 10)} extract.`));
  list.replaceChildren(osm);
  for (const source of pilot.sources) {
    const item = html("li");
    item.append(link(source.name, source.url), document.createTextNode(` — ${source.finding}`));
    list.append(item);
  }
  const snapshot = new Date(pilot.snapshot);
  const label = new Intl.DateTimeFormat("en-GB", {dateStyle: "medium", timeZone: "Asia/Kolkata"}).format(snapshot);
  byId("snapshot-date").textContent = `Map snapshot ${label}`;
}

function world([lat, lon]) {
  return [(lon - 73.8682) * 105465, (18.46418 - lat) * 111195];
}

function local([x, y]) {
  return [18.46418 - y / 111195, 73.8682 + x / 105465].map(value => Number(value.toFixed(6)));
}

function pointString(coords, close = false) {
  return "M" + coords.map(point => world(point).map(value => value.toFixed(1)).join(",")).join("L") + (close ? "Z" : "");
}

function mapFeature(layer, cssClass, close = false) {
  if (layer.length) svg("path", {class: cssClass, d: layer.map(coords => pointString(coords, close)).join("")}, byId("base-map"));
}

function renderMap() {
  const {layers} = mapData;
  byId("base-map").replaceChildren();
  for (const kind of ["water", "park", "campus", "building"]) mapFeature(layers[kind], `map-${kind}`, true);
  mapFeature(layers.path, "map-path");
  mapFeature(layers.street, "map-street-case");
  mapFeature(layers.street, "map-street");
  mapFeature(layers.major, "map-major-case");
  mapFeature(layers.major, "map-major");
  updateMap();
}

function screenRatio() {
  return map.clientWidth / Math.max(1, map.clientHeight) || 1.6;
}

function setView(cx, cy, width) {
  const ratio = screenRatio();
  const minWidth = ratio * 140;
  const maxWidth = Math.min(3150, ratio * 3150);
  const size = Math.max(minWidth, Math.min(maxWidth, width));
  const height = size / ratio;
  view = {x: Math.max(-1620 + size / 2, Math.min(1620 - size / 2, cx)) - size / 2,
    y: Math.max(-1520 + height / 2, Math.min(1520 - height / 2, cy)) - height / 2, width: size, height};
  updateMap();
}

function fitRoutes() {
  const paths = response?.routes.flatMap(route => route.geometry) || [];
  const coords = paths.length ? paths : pilot?.places.map(place => place.coords) || [[18.46418, 73.8682]];
  const points = coords.map(world);
  const [wx, wy] = [points.map(point => point[0]), points.map(point => point[1])];
  const west = Math.min(...wx);
  const east = Math.max(...wx);
  const north = Math.min(...wy);
  const south = Math.max(...wy);
  const ratio = screenRatio();
  const width = Math.max(500, (east - west) * 1.26 + 55, ((south - north) * 1.20 + 88) * ratio);
  setView((west + east) / 2, (north + south) / 2, width);
}

function updateMap() {
  map.setAttribute("viewBox", `${view.x} ${view.y} ${view.width} ${view.height}`);
  if (!mapData) return;
  drawLabels();
  drawPois();
  drawRoutes();
  const ratio = view.width / Math.max(1, map.clientWidth);
  const span = [25, 50, 100, 200, 500, 1000].find(metres => metres / ratio >= 36) || 1000;
  byId("map-scale").textContent = `${span} m`;
  byId("map-scale").style.width = `${span / ratio}px`;
}

function labelOnMap(parent, coords, text, type, size, shift = 0, angle = 0) {
  const [x, y] = world(coords);
  const scale = view.width / Math.max(1, map.clientWidth);
  const label = svg("text", {class: `map-label map-label-${type}`, "text-anchor": "middle",
    transform: `translate(${x} ${y + shift * scale}) scale(${scale}) rotate(${angle})`,
    "font-size": size}, parent);
  label.textContent = text;
}

function drawLabels() {
  const labels = byId("map-labels");
  labels.replaceChildren();
  if (view.width < 2300) {
    labelOnMap(labels, [18.46742, 73.86726], "BIBWEWADI", "area", 11);
    labelOnMap(labels, [18.46322, 73.86956], "UPPER INDIRA NAGAR", "area", 9.5);
    labelOnMap(labels, [18.46374, 73.86883], "VIT Pune", "place", 11);
  }
  for (const [name, points] of mapData.road_labels) {
    if (name.length > 38 || name.includes("Uddanpul")) continue;
    let best = null;
    for (let i = 1; i < points.length; i++) {
      const a = world(points[i - 1]);
      const b = world(points[i]);
      const center = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      if (center[0] < view.x + view.width * .12 || center[0] > view.x + view.width * .88 ||
          center[1] < view.y + view.height * .10 || center[1] > view.y + view.height * .90) continue;
      const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
      if (!best || length > best.length) best = {a, b, center, length};
    }
    if (!best || best.length < 60) continue;
    let angle = Math.atan2(best.b[1] - best.a[1], best.b[0] - best.a[0]) * 180 / Math.PI;
    if (angle > 90 || angle < -90) angle += 180;
    labelOnMap(labels, local(best.center), name, "road", 9, -7, angle);
  }
}

function marker(parent, coords, type, name, code = "") {
  const [x, y] = world(coords);
  const scale = view.width / Math.max(1, map.clientWidth);
  const group = svg("g", {transform: `translate(${x} ${y}) scale(${scale})`, class: `map-marker ${type}`}, parent);
  svg("title", {}, group).textContent = name;
  if (type === "endpoint") {
    const color = code === "A" ? routeColors[0] : routeColors[1];
    svg("circle", {r: 11, fill: color, stroke: "#19202a", "stroke-width": 2.5}, group);
    svg("text", {fill: "#151924"}, group).textContent = code;
  } else {
    svg("circle", {r: type === "place" || type === "historical-lamp" ? 3.8 : 3}, group);
  }
  return group;
}

function drawPois() {
  const pois = byId("map-pois");
  pois.replaceChildren();
  if (!showPoints) return;
  for (const store of mapData.businesses) marker(pois, store.coords, "business", store.name);
  for (const coords of mapData.lamps) marker(pois, coords, "lamp", "Recorded streetlight fixture");
  for (const lamp of mapData.historical_lamps) {
    marker(pois, lamp.coords, "historical-lamp", `${lamp.name} · photo ${lamp.observed_on} · current presence unknown`);
  }
}

function drawRoutes() {
  const routeLayer = byId("map-routes");
  const markerLayer = byId("map-markers");
  const incidentLayer = byId("incident-areas");
  routeLayer.replaceChildren();
  markerLayer.replaceChildren();
  incidentLayer.replaceChildren();
  const routes = response?.routes || [];
  const incidentPins = new Map();
  routes.forEach(route => {
    for (const report of route.factors.incidents.records) {
      if (!report.calculation?.closest_coords) continue;
      const [cx, cy] = world(report.coords);
      if (!incidentPins.has(report.id)) {
        incidentPins.set(report.id, report);
        const radius = svg("circle", {cx, cy, r: report.radius_m, class: "incident-radius"}, incidentLayer);
        svg("title", {}, radius).textContent = `Approximate reported location · ${report.radius_m} m match radius`;
      }
    }
  });
  byId("incident-map-key").hidden = incidentPins.size === 0;
  const selected = routes.find(route => route.id === activeRoute);
  for (const route of [...routes.filter(item => item !== selected), ...(selected ? [selected] : [])]) {
    const index = routes.indexOf(route);
    const group = svg("g", {class: `route-layer${route === selected ? " active" : ""}`,
      style: `--route-color:${routeColors[index]}`}, routeLayer);
    const d = pointString(route.geometry);
    svg("path", {d, class: "route-halo"}, group);
    svg("path", {d, class: "route-line"}, group);
    const hit = svg("path", {d, class: "route-hit"}, group);
    hit.addEventListener("click", event => {
      if (picking) return;
      event.stopPropagation();
      selectRoute(route.id);
    });
    if (route !== selected) {
      // Place the alternative symbol on a section furthest from the selected shape.
      const main = selected?.geometry.map(world) || [];
      const points = route.geometry.map(world);
      let best = {distance: 0};
      for (const point of points.slice(1, -1)) {
        const distance = Math.min(...main.map((other, node) => {
          if (node === 0) return Math.hypot(point[0] - other[0], point[1] - other[1]);
          const first = main[node - 1];
          const dx = other[0] - first[0], dy = other[1] - first[1];
          const t = Math.max(0, Math.min(1, ((point[0] - first[0]) * dx + (point[1] - first[1]) * dy) / (dx * dx + dy * dy || 1)));
          return Math.hypot(point[0] - first[0] - t * dx, point[1] - first[1] - t * dy);
        }));
        if (distance > best.distance) best = {distance, point};
      }
      if (best.point) {
        const markerGroup = svg("g", {class: "map-marker", transform: `translate(${best.point.join(" ")}) scale(${view.width / Math.max(1, map.clientWidth)})`}, markerLayer);
        svg("circle", {r: 8, fill: routeColors[index], stroke: "#1b2029", "stroke-width": 1.5}, markerGroup);
        svg("text", {fill: "#151924"}, markerGroup).textContent = index + 1;
      }
    }
  }
  for (const report of incidentPins.values()) {
    const [x, y] = world(report.coords);
    const pin = svg("circle", {cx: x, cy: y, r: 3.5 * view.width / Math.max(1, map.clientWidth),
      class: "incident-pin"}, markerLayer);
    svg("title", {}, pin).textContent = `${report.name} · approximate · ${report.radius_m} m radius`;
  }
  routes.forEach((route, index) => {
    for (const report of route.factors.incidents.records) {
      const calculation = report.calculation;
      if (!calculation?.closest_coords) continue;
      const [cx, cy] = world(calculation.closest_coords);
      const [x, y] = world(report.coords);
      const color = routeColors[index];
      svg("line", {x1: x, y1: y, x2: cx, y2: cy, stroke: color, class: "incident-connector"}, markerLayer);
      const point = svg("circle", {cx, cy, r: 2.8 * view.width / Math.max(1, map.clientWidth),
        fill: color, class: "incident-closest"}, markerLayer);
      svg("title", {}, point).textContent = `${routeLabel(index)} · closest point, ${calculation.distance_m.toFixed(1)} m`;
    }
  });
  for (const place of mapData?.places || []) {
    if (place.id === start.value || place.id === end.value) continue;
    const element = marker(markerLayer, place.coords, "place", place.name);
    element.addEventListener("click", event => {
      if (picking) return;
      event.stopPropagation();
      end.value = place.id;
      compare();
    });
  }
  if (selected) {
    marker(markerLayer, selected.geometry[0], "endpoint", "Route start", "A");
    marker(markerLayer, selected.geometry.at(-1), "endpoint", "Route destination", "B");
  }
  if (picking === "end" && placeState.start) marker(markerLayer, placeState.start.coords, "endpoint", "Picked start", "A");
}

function setPicking(state) {
  picking = state;
  map.classList.toggle("picking", Boolean(state));
  byId("pick").setAttribute("aria-pressed", String(Boolean(state)));
  byId("map-tip").hidden = !state;
  byId("map-tip-text").textContent = state === "start" ? "Choose a starting point on a street." : "Choose a destination on a street.";
  drawRoutes();
}

function mapClick(event) {
  if (!picking || wasDrag) return;
  const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(map.getScreenCTM().inverse());
  const coords = local([point.x, point.y]);
  const [south, west, north, east] = pilot.bounds;
  if (coords[0] < south || coords[0] > north || coords[1] < west || coords[1] > east) {
    useMessage("That point is outside the pilot area. Pick a mapped street closer to VIT.");
    return;
  }
  useMessage();
  setPlace(picking, coords, picking === "start" ? "Pinned start" : "Pinned destination");
  if (picking === "start") setPicking("end");
  else {
    setPicking(null);
    compare();
  }
}

let drag;
let wasDrag = false;
map.addEventListener("pointerdown", event => {
  if (event.button !== 0) return;
  wasDrag = false;
  if (picking) return;
  drag = {x: event.clientX, y: event.clientY, view: {...view}, id: event.pointerId};
});
map.addEventListener("pointermove", event => {
  if (!drag || drag.id !== event.pointerId) return;
  const dx = event.clientX - drag.x;
  const dy = event.clientY - drag.y;
  if (!wasDrag && Math.hypot(dx, dy) < 5) return;
  if (!wasDrag) map.setPointerCapture(event.pointerId);
  wasDrag = true;
  map.classList.add("dragging");
  const scale = drag.view.width / Math.max(1, map.clientWidth);
  setView(drag.view.x + drag.view.width / 2 - dx * scale, drag.view.y + drag.view.height / 2 - dy * scale, drag.view.width);
});
function finishDrag() {
  drag = null;
  map.classList.remove("dragging");
}
map.addEventListener("pointerup", finishDrag);
map.addEventListener("pointercancel", finishDrag);
map.addEventListener("pointerleave", () => { if (!wasDrag) finishDrag(); });
map.addEventListener("click", mapClick);

function zoom(multiplier) {
  setView(view.x + view.width / 2, view.y + view.height / 2, view.width * multiplier);
}

async function compare({showLoading = false} = {}) {
  if (!pilot || !form.reportValidity()) return;
  const id = ++requestNumber;
  const button = byId("compare");
  let reveal;
  if (showLoading) {
    searchScreen.showModal();
    reveal = new Promise(resolve => window.setTimeout(resolve, SEARCH_MIN_DURATION));
  }
  button.disabled = true;
  byId("route-count").textContent = "Comparing mapped routes…";
  results.setAttribute("aria-busy", "true");
  useMessage();
  try {
    const payload = {start: locationValue("start"), end: locationValue("end"), date: dateInput.value, time: timeInput.value};
    const next = await api("/api/routes", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
      signal: AbortSignal.timeout(ROUTE_TIMEOUT),
    });
    if (id !== requestNumber) return;
    response = next;
    showFactorComparison(payload);
    activeRoute = response.routes[0]?.id;
    showResults();
    showFactors();
    fitRoutes();
    const maxSnap = Math.max(...response.snap_distance_m);
    if (maxSnap > 25) useMessage(`A selected point was moved ${maxSnap} m to its nearest mapped walking street.`);
    if (response.routes.length && response.routes.length < 3) {
      useMessage(`The map supports ${response.routes.length} sufficiently distinct option${response.routes.length === 1 ? "" : "s"} for these points. Choose two pilot landmarks to compare three routes.`);
    }
  } catch (error) {
    if (id !== requestNumber) return;
    useMessage(error.name === "TimeoutError" ? "Route search timed out. Try comparing again." : error.message);
    response = undefined;
    showFactorComparison();
    activeRoute = undefined;
    showResults();
    showFactors();
    drawRoutes();
  } finally {
    if (reveal) await reveal;
    if (id === requestNumber) {
      button.disabled = false;
      results.removeAttribute("aria-busy");
    }
    if (showLoading) searchScreen.close();
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  compare({showLoading: true});
});
for (const screen of [welcomeScreen, searchScreen]) {
  screen.addEventListener("cancel", event => event.preventDefault());
}
byId("swap").addEventListener("click", () => {
  if (!pilot) return;
  const values = [start.value, end.value];
  [placeState.start, placeState.end] = [placeState.end, placeState.start];
  makeOptions(start, values[1], "start");
  makeOptions(end, values[0], "end");
  compare();
});
byId("zoom-in").addEventListener("click", () => zoom(.73));
byId("zoom-out").addEventListener("click", () => zoom(1.37));
byId("fit").addEventListener("click", fitRoutes);
byId("pick").addEventListener("click", () => { if (pilot) setPicking(picking ? null : "start"); });
byId("pick-cancel").addEventListener("click", () => setPicking(null));
byId("poi-toggle").addEventListener("click", event => {
  if (!mapData) return;
  showPoints = !showPoints;
  event.currentTarget.setAttribute("aria-pressed", String(showPoints));
  drawPois();
});
byId("how-button").addEventListener("click", () => byId("method-dialog").showModal());
byId("method-close").addEventListener("click", () => byId("method-dialog").close());
byId("method-sources").addEventListener("click", () => {
  byId("method-dialog").close();
  const notes = byId("source-notes");
  notes.open = true;
  notes.scrollIntoView();
  notes.querySelector("summary").focus({preventScroll: true});
});
document.querySelector(".quiet-link").addEventListener("click", () => { byId("source-notes").open = true; });
document.addEventListener("keydown", event => { if (event.key === "Escape" && picking) setPicking(null); });
new ResizeObserver(() => {
  if (mapData && !drag) setView(view.x + view.width / 2, view.y + view.height / 2, view.width);
}).observe(map);

async function initialize() {
  welcomeScreen.style.setProperty("--welcome-duration", `${WELCOME_DURATION}ms`);
  welcomeScreen.showModal();
  window.setTimeout(() => welcomeScreen.close(), WELCOME_DURATION);
  populateIcons();
  try {
    [pilot, mapData] = await Promise.all([api("/api/pilot"), api("/api/map")]);
    makeOptions(start, pilot.defaults.start, "start");
    makeOptions(end, pilot.defaults.end, "end");
    dateInput.value = pilot.defaults.date;
    timeInput.value = pilot.defaults.time;
    renderSources();
    renderMap();
    await compare();
  } catch (error) {
    useMessage(`Nightwise couldn’t load its local data. ${error.message}`);
    byId("route-count").textContent = "Local data unavailable";
  }
}

initialize();
