/* Fire on the Kazakh steppe: maps, timelines and charts.
   All data comes from the JSON block in the page, built by fires/explore.py and fires/model.py. */
(() => {
"use strict";

const D = JSON.parse(document.getElementById("data").textContent);
const $ = (id) => document.getElementById(id);
const fmt = (n) => Math.round(n).toLocaleString("en-US");
const pct = (v) => `${Math.round(v * 100)}%`;
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
  "August", "September", "October", "November", "December"];
const COARSE = window.matchMedia("(pointer: coarse)").matches;
const phone = () => window.innerWidth <= 760;


const C = { paper: "#f3f4ef", land: "#fbfbf8", ink: "#1d2421", ink2: "#4c564f", grey: "#848d81",
            faint: "#d5d9cf", rule: "#e2e5dc", accent: "#1f5c86" };

/* ---------------------------------------------------------------- fire scale
   One scale for fire radiative power everywhere: log10(MW), straw to ember. */
const FRP_STOPS = [[0, "#e9b23c"], [0.6, "#e8833a"], [1.2, "#c8452b"], [1.8, "#8c2318"], [2.4, "#4f1410"]];
const FRP_TICKS = [1, 4, 16, 63, 250];
function hexRgb(h) { return [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)); }
function frpColor(mw) {
  const x = Math.log10(Math.min(Math.max(mw, 1), 250));
  for (let i = 1; i < FRP_STOPS.length; i++) {
    const [x1, c1] = FRP_STOPS[i];
    const [x0, c0] = FRP_STOPS[i - 1];
    if (x <= x1) {
      const t = (x - x0) / (x1 - x0);
      const a = hexRgb(c0), b = hexRgb(c1);
      return `rgb(${a.map((v, k) => Math.round(v + (b[k] - v) * t)).join(",")})`;
    }
  }
  return FRP_STOPS[FRP_STOPS.length - 1][1];
}
const FRP_EXPR = ["interpolate", ["linear"], ["get", "lf"], ...FRP_STOPS.flat()];

/* ---------------------------------------------------------------- dates */
const DAY_MS = 864e5;
const day0 = Date.parse(D.day0 + "T00:00:00Z");
const LAST_DAY = Date.UTC(D.years[D.years.length - 1], 11, 31); // the data stop here
const MON = MONTH_NAMES.map((m) => m.slice(0, 3));
// "5 Apr 2025", "5 April 2025" etc. without locale quirks (en-GB writes "Sept").
function utc(ms, o = {}) {
  const d = new Date(ms);
  const parts = [];
  if (o.day) parts.push(d.getUTCDate());
  if (o.month) parts.push(o.month === "long" ? MONTH_NAMES[d.getUTCMonth()] : MON[d.getUTCMonth()]);
  if (o.year) parts.push(d.getUTCFullYear());
  return parts.join(" ");
}
// Label for the week starting on ISO date ws. The last week of the data is cut at 31 December.
function weekLabel(ws) {
  const s = Date.parse(ws + "T00:00:00Z"), e = Math.min(s + 6 * DAY_MS, LAST_DAY);
  const sd = new Date(s), ed = new Date(e);
  const full = { day: 1, month: "short", year: 1 };
  if (s === e) return utc(s, full);
  if (sd.getUTCFullYear() !== ed.getUTCFullYear()) return `${utc(s, full)} – ${utc(e, full)}`;
  if (sd.getUTCMonth() !== ed.getUTCMonth()) return `${utc(s, { day: 1, month: "short" })} – ${utc(e, full)}`;
  return `${sd.getUTCDate()}–${utc(e, full)}`;
}

/* ---------------------------------------------------------------- tooltip */
const tip = $("tip");
function showTip(html, x, y) {
  tip.innerHTML = html;
  tip.style.display = "block";
  const r = tip.getBoundingClientRect();
  let left = x + 14;
  const top = y + 14;
  if (left + r.width > window.scrollX + document.documentElement.clientWidth - 8) left = x - r.width - 14;
  if (left < window.scrollX + 8) left = window.scrollX + 8;
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}
function hideTip() { tip.style.display = "none"; }
// hover on a mouse, tap on a touch screen
function tipOn(target, html) {
  target.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse") showTip(html(e), e.pageX, e.pageY); });
  target.addEventListener("pointerdown", (e) => { if (e.pointerType !== "mouse") showTip(html(e), e.pageX, e.pageY); });
  target.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") hideTip(); });
}
document.addEventListener("pointerdown", (e) => { if (!e.target.closest || !e.target.closest("svg")) hideTip(); });

/* ---------------------------------------------------------------- maps
   Everything the page draws lives in the map's initial style, so it appears as soon as the
   style is parsed. Basemap tiles (water, borders) are decoration: if they are slow or blocked,
   the data still draws on a plain background. */
const B = D.bounds; // [minLon, minLat, maxLon, maxLat]
const mercY = (lat) => Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360));
const KZ_ASPECT = ((B[2] - B[0]) * Math.PI / 180) / (mercY(B[3]) - mercY(B[1]));
const square = (r, c, deg, props = {}) => {
  const s = r * deg, w = c * deg;
  return { type: "Feature", properties: props, geometry: { type: "Polygon", coordinates: [[[w, s], [w + deg, s], [w + deg, s + deg], [w, s + deg], [w, s]]] } };
};
const fc = (features) => ({ type: "FeatureCollection", features });

function outsideMask() {
  const rings = [[[-180, -85], [180, -85], [180, 85], [-180, 85], [-180, -85]]];
  const g = D.outline;
  const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  polys.forEach((p) => rings.push(p[0].slice().reverse()));
  return { type: "Feature", geometry: { type: "Polygon", coordinates: rings }, properties: {} };
}
const KZ = { type: "Feature", geometry: D.outline, properties: {} };

function resetControl(onReset) {
  return {
    onAdd() {
      const div = document.createElement("div");
      div.className = "maplibregl-ctrl maplibregl-ctrl-group ctrl-reset";
      const b = document.createElement("button");
      b.type = "button";
      b.title = "Show all of Kazakhstan";
      b.setAttribute("aria-label", "Show all of Kazakhstan");
      b.innerHTML = '<svg class="reset-icon" viewBox="0 0 16 16" aria-hidden="true"><path d="M2 6V2h4M14 6V2h-4M2 10v4h4M14 10v4h-4"/></svg>';
      b.addEventListener("click", onReset);
      div.appendChild(b);
      return div;
    },
    onRemove() {},
  };
}

// Run fn once the style is parsed (not once every tile has arrived, which is what "load" waits for).
function whenStyle(map, fn) {
  if (map.style && map.style._loaded) fn();
  else map.once("style.load", fn);
}

function makeMap(container, { padding, sources = {}, layers = [], interactive = true }) {
  const map = new maplibregl.Map({
    container,
    style: {
      version: 8,
      sources: {
        kz: { type: "geojson", data: KZ },
        mask: { type: "geojson", data: outsideMask() },
        oblasts: { type: "geojson", data: D.oblasts },
        omt: {
          type: "vector", url: "https://tiles.openfreemap.org/planet",
          attribution: '<a href="https://openfreemap.org">OpenFreeMap</a> © <a href="https://www.openmaptiles.org/">OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
        },
        ...sources,
      },
      layers: [
        { id: "bg", type: "background", paint: { "background-color": C.paper } },
        { id: "kz-fill", type: "fill", source: "kz", paint: { "fill-color": C.land } },
        { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#d5dedb" } },
        { id: "rivers", type: "line", source: "omt", "source-layer": "waterway",
          filter: ["==", ["get", "class"], "river"],
          paint: { "line-color": "#c3d0cb", "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.6, 10, 1.6] } },
        { id: "countries", type: "line", source: "omt", "source-layer": "boundary",
          filter: ["all", ["==", ["get", "admin_level"], 2], ["!=", ["get", "maritime"], 1]],
          paint: { "line-color": "#b8beb2", "line-width": 0.8 } },
        { id: "mask", type: "fill", source: "mask", paint: { "fill-color": C.paper, "fill-opacity": 0.82 } },
        { id: "oblast-lines", type: "line", source: "oblasts",
          paint: { "line-color": "#b4bbae", "line-width": ["interpolate", ["linear"], ["zoom"], 3, 0.5, 8, 1.2] } },
        ...layers,
        { id: "border", type: "line", source: "kz",
          paint: { "line-color": C.ink, "line-width": ["interpolate", ["linear"], ["zoom"], 3, 1, 8, 2] } },
      ],
    },
    bounds: [[B[0], B[1]], [B[2], B[3]]],
    fitBoundsOptions: { padding: padding() },
    renderWorldCopies: false,
    interactive,
    dragRotate: false,
    pitchWithRotate: false,
    touchPitch: false,
    cooperativeGestures: interactive,
    attributionControl: { compact: true },
    maxZoom: 12,
  });
  if (interactive) {
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();
  }

  let fitZoom = null;
  const fit = () => {
    map.setMaxBounds(null);
    map.setMinZoom(0);
    const cam = map.cameraForBounds([[B[0], B[1]], [B[2], B[3]]], { padding: padding() });
    if (!cam) return;
    map.jumpTo(cam);
    fitZoom = cam.zoom;
    if (interactive) {
      const v = map.getBounds();
      const dx = (v.getEast() - v.getWest()) * 0.35, dy = (v.getNorth() - v.getSouth()) * 0.35;
      map.setMaxBounds([[v.getWest() - dx, v.getSouth() - dy], [v.getEast() + dx, v.getNorth() + dy]]);
      map.setMinZoom(cam.zoom - 0.3);
    }
    map.fire("fitted", { zoom: cam.zoom });
  };
  if (interactive) {
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    map.addControl(resetControl(() => fit()), "top-right");
    map.on("zoom", () => container.classList.toggle("zoomed-in", fitZoom !== null && map.getZoom() > fitZoom + 0.2));
  }
  let timer;
  new ResizeObserver(() => {
    map.resize();
    clearTimeout(timer);
    timer = setTimeout(fit, 120);
  }).observe(container);
  whenStyle(map, fit);
  // keep the map credit folded behind its (i) button; the footer carries the full credit
  const fold = () => {
    const a = container.querySelector(".maplibregl-ctrl-attrib");
    if (a && !a.dataset.userOpened) { a.classList.remove("maplibregl-compact-show"); a.removeAttribute("open"); }
  };
  fold();
  map.once("load", fold);
  map.once("idle", fold);
  map.on("resize", () => setTimeout(fold, 0));
  container.addEventListener("click", (e) => { const a = e.target.closest && e.target.closest(".maplibregl-ctrl-attrib-button"); if (a) a.parentElement.dataset.userOpened = "1"; });
  map.fitToCountry = fit;
  return map;
}

// Height that lets Kazakhstan span the box edge to edge at the given padding.
function fitHeight(box, pad) {
  return Math.round((box.clientWidth - 2 * pad) / KZ_ASPECT + 2 * pad);
}

function addLabels(map) {
  const items = [];
  D.labels.forEach((l) => {
    const el = document.createElement("div");
    el.className = "lbl oblast";
    el.textContent = l.name.replace(" Region", "");
    items.push({ el, kind: "oblast", marker: new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat([l.lon, l.lat]).addTo(map) });
  });
  D.cities.forEach((c) => {
    const el = document.createElement("div");
    el.className = "lbl city";
    el.textContent = c.name;
    items.push({ el, kind: "city", rank: c.rank, marker: new maplibregl.Marker({ element: el, anchor: "left", offset: [-3, 0] }).setLngLat([c.lon, c.lat]).addTo(map) });
  });
  let fitZoom = map.getZoom();
  const update = () => {
    const z = map.getZoom() - fitZoom;
    const roomy = map.getContainer().clientWidth >= 760;
    items.forEach((it) => {
      let show;
      if (it.kind === "oblast") show = roomy ? z >= -0.25 : z >= 0.9;
      else if (it.rank === 1) show = true;
      else if (it.rank === 2) show = roomy ? z >= -0.25 : z >= 0.6;
      else show = z >= 1.1;
      it.el.classList.toggle("hidden", !show);
    });
  };
  map.on("fitted", (e) => { fitZoom = e.zoom; update(); });
  map.on("zoom", update);
  update();
}

/* ---------------------------------------------------------------- svg helpers */
const NS = "http://www.w3.org/2000/svg";
function el(name, attrs = {}, parent) {
  const e = document.createElementNS(NS, name);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (parent) parent.appendChild(e);
  return e;
}
function niceTicks(max, n = 4) {
  const raw = max / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw);
  const out = [];
  for (let v = 0; v <= max + 1e-9; v += step) out.push(v);
  if (out[out.length - 1] < max) out.push(out[out.length - 1] + step);
  return out;
}
const tickFmt = (v, top) => (top >= 10000 ? (v === 0 ? "0" : `${v / 1000}k`) : fmt(v));
// Bar with a 2px rounded data end, square at the baseline.
function barPath(x, y, w, h, horizontal) {
  const r = Math.min(2, (horizontal ? h : w) / 2, horizontal ? w : h);
  if (h <= 0 || w <= 0) return "";
  if (horizontal) return `M${x},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h - r}Q${x + w},${y + h} ${x + w - r},${y + h}H${x}Z`;
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`;
}
const LATEST = Math.max(...D.years);
const yearColour = (y) => (Number(y) === LATEST ? C.ink : C.grey);
const sw = (colour, cls = "") => `<i class="sw ${cls}" style="background:${colour}" aria-hidden="true"></i>`;
function chartBox(container, height, label) {
  const W = container.clientWidth;
  const svg = el("svg", { viewBox: `0 0 ${W} ${height}`, height, role: "img", "aria-label": label || "" });
  container.replaceChildren(svg);
  return { svg, W, H: height };
}
function table(head, rows) {
  return `<details class="more"><summary>Show the numbers</summary><div class="table-scroll"><table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${typeof c === "number" ? fmt(c) : c}</td>`).join("")}</tr>`).join("")}</tbody></table></div></details>`;
}

/* ---------------------------------------------------------------- timeline
   One control for both maps: a play button and a bar per week that you click, drag or step
   through with the arrow keys. */
const ICON_PLAY = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 1l9 5-9 5z"/></svg>';
const ICON_PAUSE = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 1h3v10H2zM7 1h3v10H7z"/></svg>';

function Timeline(host, o) {
  // o: { weeks, counts, start, label(i), onChange(i), ariaLabel, playLabel, firstPlayFrom, interval }
  const n = o.weeks.length;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "btn";
  const track = document.createElement("div");
  track.className = "track";
  host.replaceChildren(btn, track);
  let cur = o.start, playing = false, timer = null, touched = false, svg = null, bars = [];

  const setButton = () => {
    btn.innerHTML = playing ? `${ICON_PAUSE}Pause` : `${ICON_PLAY}${o.playLabel || "Play"}`;
    btn.setAttribute("aria-pressed", String(playing));
  };
  const paint = () => {
    bars.forEach((r, i) => r.setAttribute("fill", i === cur ? C.ink : C.grey));
    if (!svg) return;
    svg.setAttribute("aria-valuenow", String(cur));
    svg.setAttribute("aria-valuetext", o.label(cur));
  };
  const set = (i, user) => {
    i = Math.min(n - 1, Math.max(0, i));
    if (user) touched = true;
    if (i === cur) return;
    cur = i;
    paint();
    o.onChange(i);
  };
  const tick = () => {
    if (!playing) return;
    if (cur >= n - 1) { pause(); return; }
    set(cur + 1);
    timer = setTimeout(tick, o.interval || 420);
  };
  function play() {
    if (!touched && o.firstPlayFrom != null) { touched = true; set(o.firstPlayFrom); }
    else if (cur >= n - 1) set(0);
    playing = true;
    setButton();
    clearTimeout(timer);
    timer = setTimeout(tick, o.interval || 420);
  }
  function pause() { playing = false; clearTimeout(timer); setButton(); }
  btn.addEventListener("click", () => (playing ? pause() : play()));

  function render() {
    const W = track.clientWidth, H = 64, top = 2, base = 36;
    if (!W) return;
    const max = Math.max(...o.counts);
    const step = W / n, bw = Math.max(1, step - (step > 4 ? 1.5 : 0.5));
    svg = el("svg", { viewBox: `0 0 ${W} ${H}`, tabindex: "0", role: "slider", "aria-label": o.ariaLabel,
                      "aria-valuemin": "0", "aria-valuemax": String(n - 1) });
    bars = o.counts.map((c, i) => {
      const h = Math.max(c > 0 ? 1.5 : 0, ((base - top) * c) / max);
      return el("rect", { x: (i * step).toFixed(2), y: (base - h).toFixed(2), width: bw.toFixed(2), height: h.toFixed(2) }, svg);
    });
    // a tall invisible hit area per week makes small bars easy to grab
    el("rect", { x: 0, y: 0, width: W, height: H, fill: "transparent" }, svg);
    // month labels at the week holding the 1st; year at January
    const months = [];
    o.weeks.forEach((ws, i) => {
      const s = Date.parse(ws + "T00:00:00Z");
      for (let k = 0; k < 7; k++) {
        const d = new Date(s + k * DAY_MS);
        if (d.getUTCDate() === 1) months.push({ x: i * step + (k / 7) * step, m: d.getUTCMonth(), y: d.getUTCFullYear() });
      }
    });
    // a timeline that starts mid-month still names its first month
    const first = new Date(Date.parse(o.weeks[0] + "T00:00:00Z"));
    if (first.getUTCDate() !== 1) months.unshift({ x: 0, m: first.getUTCMonth(), y: first.getUTCFullYear(), noTick: true });
    const every = W / Math.max(1, months.length) < 26 ? 3 : W / Math.max(1, months.length) < 34 ? 2 : 1;
    let lastLabel = -1e9, lastYear = -1e9;
    months.forEach(({ x, m, y, noTick }, k) => {
      if (x > W - 22) return;
      if (!noTick) el("line", { x1: x, x2: x, y1: base + 1, y2: base + (m === 0 ? 7 : 4), stroke: m === 0 ? C.ink2 : C.grey }, svg);
      if ((m % every === 0 || k === 0) && x - lastLabel >= 28) { el("text", { x: x + 2, y: base + 15 }, svg).textContent = MON[m]; lastLabel = x; }
      if ((m === 0 || k === 0) && x - lastYear >= 34) { el("text", { x: x + 2, y: base + 27, class: "yr" }, svg).textContent = y; lastYear = x; }
    });
    track.replaceChildren(svg);
    paint();

    const toWeek = (ev) => {
      const r = svg.getBoundingClientRect();
      return Math.min(n - 1, Math.max(0, Math.floor(((ev.clientX - r.left) / r.width) * n)));
    };
    let dragging = false;
    svg.addEventListener("pointerdown", (ev) => { dragging = true; svg.setPointerCapture(ev.pointerId); pause(); set(toWeek(ev), true); });
    svg.addEventListener("pointermove", (ev) => {
      const i = toWeek(ev);
      if (dragging) set(i, true);
      if (ev.pointerType === "mouse") showTip(`<b>${weekLabel(o.weeks[i])}</b><br>${o.tipText(i)}`, ev.pageX, ev.pageY);
    });
    svg.addEventListener("pointerup", () => { dragging = false; });
    svg.addEventListener("pointercancel", () => { dragging = false; });
    svg.addEventListener("pointerleave", hideTip);
    svg.addEventListener("keydown", (ev) => {
      const moves = { ArrowLeft: -1, ArrowRight: 1, ArrowDown: -1, ArrowUp: 1, PageDown: -4, PageUp: 4, Home: -1e9, End: 1e9 };
      if (ev.key === " " || ev.key === "Enter") { ev.preventDefault(); playing ? pause() : play(); return; }
      if (!(ev.key in moves)) return;
      ev.preventDefault();
      pause();
      set(cur + moves[ev.key], true);
    });
  }
  setButton();
  render();
  o.onChange(cur);
  let lastW = track.clientWidth;
  new ResizeObserver(() => {
    if (track.clientWidth === lastW) return;
    lastW = track.clientWidth;
    render();
  }).observe(track);
  return { set: (i) => set(i, true), play, pause, get index() { return cur; }, get playing() { return playing; } };
}

/* ---------------------------------------------------------------- first screen */
const det = D.det;
const N = det.w.length;
const busiest = D.weekCounts.indexOf(Math.max(...D.weekCounts));

$("dek").textContent =
  `${fmt(D.total)} satellite detections of burning ground, week by week. A detection is not a fire: ` +
  `it is one 375-metre patch that looked unusually hot on one pass, and one fire can make dozens.`;

function detFeatures() {
  const f = new Array(N);
  for (let i = 0; i < N; i++) {
    f[i] = {
      type: "Feature",
      geometry: { type: "Point", coordinates: [det.lon[i] / 1e4, det.lat[i] / 1e4] },
      properties: { w: det.w[i], lf: Math.log10(Math.max(det.frp[i] / 10, 1)), i },
    };
  }
  return fc(f);
}
const RADIUS = (k) => ["interpolate", ["linear"], ["zoom"],
  3, ["*", 1.4 * k, ["+", 0.8, ["*", 0.18, ["get", "lf"]]]],
  5, ["*", 2.3 * k, ["+", 0.8, ["*", 0.18, ["get", "lf"]]]],
  7, ["*", 3.6 * k, ["+", 0.8, ["*", 0.18, ["get", "lf"]]]],
  10, ["*", 6 * k, ["+", 0.8, ["*", 0.18, ["get", "lf"]]]],
  12, ["*", 8 * k, ["+", 0.8, ["*", 0.18, ["get", "lf"]]]]];

const heroBox = $("map");
function heroPadding() {
  if (phone()) return 4;
  return { top: 12, bottom: 12, left: 24, right: 64 };
}
function sizeHero() { heroBox.style.height = phone() ? `${fitHeight(heroBox, 4)}px` : ""; }
sizeHero();

const hero = makeMap(heroBox, {
  padding: heroPadding,
  sources: { det: { type: "geojson", data: detFeatures() } },
  layers: [
    { id: "det-all", type: "circle", source: "det",
      paint: { "circle-color": C.grey, "circle-opacity": 0.22,
               "circle-radius": ["interpolate", ["linear"], ["zoom"], 3, 0.9, 6, 1.6, 10, 3] } },
    { id: "det-now", type: "circle", source: "det",
      filter: ["==", ["get", "w"], busiest],
      layout: { "circle-sort-key": ["get", "lf"] },
      paint: {
        "circle-color": FRP_EXPR, "circle-radius": RADIUS(1),
        "circle-opacity": ["interpolate", ["linear"], ["zoom"], 3, 0.8, 8, 0.92],
        "circle-stroke-color": C.land,
        "circle-stroke-width": ["interpolate", ["linear"], ["zoom"], 5.5, 0, 8, 0.8],
      } },
  ],
});
addLabels(hero);

function popupHtml(i) {
  const ms = day0 + det.d[i] * DAY_MS;
  const t = String(det.t[i]).padStart(4, "0");
  const ob = D.oblastNames[det.o[i]];
  const kk = (D.labels.find((l) => l.name === ob) || {}).kk;
  return `<b>${utc(ms, { day: 1, month: "long", year: 1 })}, ${t.slice(0, 2)}:${t.slice(2)} UTC</b><br>` +
    `${ob}${kk ? ` (${kk})` : ""}<br>` +
    `Heat given off: <b>${(det.frp[i] / 10).toFixed(1)} MW</b><br>` +
    `${det.n[i] ? "Night pass" : "Afternoon pass"}`;
}
// closeOnClick is off: the click handler below decides, so the click that opens a popup can't also close it.
const popup = new maplibregl.Popup({ closeButton: COARSE, closeOnClick: false, offset: 8, maxWidth: "280px" });
function pick(e) {
  const fs = hero.queryRenderedFeatures(e.point, { layers: ["det-now"] });
  if (!fs.length) return null;
  return fs.reduce((a, b) => (b.properties.lf > a.properties.lf ? b : a));
}
hero.on("mousemove", (e) => {
  if (COARSE) return;
  const f = pick(e);
  hero.getCanvas().style.cursor = f ? "pointer" : "";
  if (f) popup.setLngLat(f.geometry.coordinates).setHTML(popupHtml(f.properties.i)).addTo(hero);
  else popup.remove();
});
hero.on("mouseout", () => { if (!COARSE) popup.remove(); });
hero.on("click", (e) => {
  const f = pick(e);
  if (f) popup.setLngLat(f.geometry.coordinates).setHTML(popupHtml(f.properties.i)).addTo(hero);
  else popup.remove();
});

$("scale").innerHTML =
  `<div>Heat given off, megawatts</div>` +
  `<div class="bar" style="background:linear-gradient(to right, ${FRP_STOPS.map(([x, c]) => `${c} ${(x / 2.4) * 100}%`).join(", ")})"></div>` +
  `<div class="ticks">${FRP_TICKS.map((t) => `<span>${t}</span>`).join("")}</div>` +
  `<div class="other"><i></i>All other weeks</div>`;

const heroTL = Timeline($("hero-timeline"), {
  weeks: D.weeks, counts: D.weekCounts, start: busiest, firstPlayFrom: 0,
  ariaLabel: "Week shown on the map", playLabel: "Play",
  label: (i) => `${weekLabel(D.weeks[i])}, ${fmt(D.weekCounts[i])} detections`,
  tipText: (i) => `${fmt(D.weekCounts[i])} detections`,
  onChange: (i) => {
    $("date-range").textContent = weekLabel(D.weeks[i]);
    $("date-count").textContent = `${fmt(D.weekCounts[i])} detections`;
    whenStyle(hero, () => hero.setFilter("det-now", ["==", ["get", "w"], i]));
    popup.remove();
  },
});

/* ---------------------------------------------------------------- part 1 charts */
function chartMonths(box) {
  const ys = D.years;
  const H = box.clientWidth < 500 ? 220 : 280;
  const { svg, W } = chartBox(box, H, "Detections per month, by year");
  const m = { l: 34, r: 0, t: 8, b: 24 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const max = Math.max(...ys.flatMap((y) => D.months.series[y]));
  const ticks = niceTicks(max, 3), top = ticks[ticks.length - 1];
  const yv = (v) => m.t + ih - (ih * v) / top;
  ticks.forEach((t) => { el("text", { x: m.l - 8, y: yv(t) + 4, "text-anchor": "end" }, svg).textContent = tickFmt(t, top); });
  el("line", { x1: m.l, x2: W - m.r, y1: yv(0) + 0.5, y2: yv(0) + 0.5, stroke: C.grey }, svg);
  const band = iw / 12, bw = Math.min(18, (band * 0.72) / ys.length - 1);
  D.months.labels.forEach((lab, i) => {
    const gx = m.l + i * band + (band - (bw * ys.length + (ys.length - 1))) / 2;
    ys.forEach((y, k) => {
      const v = D.months.series[y][i];
      el("path", { d: barPath(gx + k * (bw + 1), yv(v), bw, yv(0) - yv(v)), fill: yearColour(y) }, svg);
    });
    el("text", { x: m.l + i * band + band / 2, y: H - 6, "text-anchor": "middle" }, svg).textContent = W < 420 ? lab[0] : lab;
    const hit = el("rect", { x: m.l + i * band, y: m.t, width: band, height: ih, fill: "transparent" }, svg);
    tipOn(hit, () => `<b>${MONTH_NAMES[i]}</b><br>${ys.map((y) => `${y}: ${fmt(D.months.series[y][i])}`).join("<br>")}`);
  });
}

function chartCumulative(box) {
  const ys = D.years;
  const H = box.clientWidth < 500 ? 220 : 280;
  const { svg, W } = chartBox(box, H, "Running total of detections through the year, by year");
  const m = { l: 34, r: box.clientWidth < 500 ? 56 : 72, t: 12, b: 24 };
  const iw = W - m.l - m.r, ih = H - m.t - m.b;
  const max = Math.max(...ys.map((y) => D.cumulative[y][D.cumulative[y].length - 1]));
  const ticks = niceTicks(max, 3), top = ticks[ticks.length - 1];
  const xv = (d) => m.l + (iw * (d - 1)) / 365, yv = (v) => m.t + ih - (ih * v) / top;
  ticks.forEach((t) => { el("text", { x: m.l - 8, y: yv(t) + 4, "text-anchor": "end" }, svg).textContent = tickFmt(t, top); });
  el("line", { x1: m.l, x2: m.l + iw, y1: yv(0) + 0.5, y2: yv(0) + 0.5, stroke: C.grey }, svg);
  [1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335].forEach((d, i) => {
    if (W < 500 && i % 3) return;
    el("text", { x: xv(d), y: H - 6 }, svg).textContent = MON[i];
  });
  ys.forEach((y) => {
    const s = D.cumulative[y];
    el("path", { d: s.map((v, i) => `${i ? "L" : "M"}${xv(i + 1).toFixed(1)},${yv(v).toFixed(1)}`).join(""),
      fill: "none", stroke: yearColour(y), "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    const last = s[s.length - 1];
    const t = el("text", { x: xv(s.length) + 8, y: yv(last) + 4 }, svg);
    t.innerHTML = `<tspan class="strong">${y}</tspan><tspan x="${xv(s.length) + 8}" dy="16">${fmt(last)}</tspan>`;
  });
  const cross = el("line", { y1: m.t, y2: m.t + ih, stroke: C.ink2, "stroke-width": 1, visibility: "hidden" }, svg);
  const hit = el("rect", { x: m.l, y: m.t, width: iw, height: ih, fill: "transparent" }, svg);
  tipOn(hit, (e) => {
    const r = svg.getBoundingClientRect();
    const d = Math.max(1, Math.min(365, Math.round((((e.clientX - r.left) * (W / r.width) - m.l) / iw) * 365) + 1));
    cross.setAttribute("x1", xv(d)); cross.setAttribute("x2", xv(d)); cross.setAttribute("visibility", "visible");
    const date = utc(Date.UTC(2001, 0, d), { day: 1, month: "long" });
    return `<b>By ${date}</b><br>${ys.map((y) => `${y}: ${fmt(D.cumulative[y][Math.min(d, D.cumulative[y].length) - 1])}`).join("<br>")}`;
  });
  hit.addEventListener("pointerleave", () => cross.setAttribute("visibility", "hidden"));
}

function chartOblasts(box) {
  const ys = D.years, rows = D.regions;
  const narrow = box.clientWidth < 520;
  const rowH = 38, labW = narrow ? 146 : 180, head = 18;
  const H = rows.length * rowH + head;
  const { svg, W } = chartBox(box, H, "Detections by oblast, by year");
  const iw = W - labW - 56;
  const max = Math.max(...rows.map((r) => r.total));
  rows.forEach((r, i) => {
    const y = head + i * rowH;
    el("text", { x: 0, y: y + 14, class: "strong" }, svg).textContent = r.name.replace(" Region", "");
    el("text", { x: 0, y: y + 30 }, svg).textContent = r.kk;
    let x = labW;
    ys.forEach((yr, k) => {
      const w = (iw * r[yr]) / max;
      const last = k === ys.length - 1;
      el("path", { d: last ? barPath(x, y + 7, w, 16, true) : `M${x},${y + 7}h${Math.max(0, w)}v16h${-Math.max(0, w)}Z`, fill: yearColour(yr) }, svg);
      if (i === 0) el("text", { x, y: head - 6, class: k === ys.length - 1 ? "strong" : "" }, svg).textContent = yr;
      x += w + 1;
    });
    el("text", { x: x + 6, y: y + 20 }, svg).textContent = fmt(r.total);
    const hit = el("rect", { x: 0, y, width: W, height: rowH, fill: "transparent" }, svg);
    tipOn(hit, () => `<b>${r.name} (${r.kk})</b><br>${ys.map((yr) => `${yr}: ${fmt(r[yr])}`).join("<br>")}<br>Total: ${fmt(r.total)}`);
  });
}

function cellsMap(box) {
  const deg = D.cells.deg;
  const size = () => { box.style.height = `${fitHeight(box, phone() ? 4 : 12)}px`; };
  size();
  window.addEventListener("resize", size);
  return makeMap(box, {
    padding: () => (phone() ? 4 : 12),
    interactive: false,
    sources: {
      other: { type: "geojson", data: fc(D.cells.other.map(([r, c]) => square(r, c, deg))) },
      top: { type: "geojson", data: fc(D.cells.top.map(([r, c]) => square(r, c, deg))) },
    },
    layers: [
      { id: "other", type: "fill", source: "other", paint: { "fill-color": C.grey, "fill-opacity": 0.55 } },
      { id: "top", type: "fill", source: "top", paint: { "fill-color": C.ink } },
    ],
  });
}

function dayNight(box) {
  const d = D.daynight.Day, n = D.daynight.Night, tot = d.n + n.n;
  const pd = Math.round((100 * d.n) / tot);
  box.innerHTML =
    `<div class="split" role="img" aria-label="Afternoon pass ${fmt(d.n)} detections (${pd}%), night pass ${fmt(n.n)} (${100 - pd}%)">` +
    `<div class="day" style="flex:${d.n}">Afternoon pass ${fmt(d.n)}</div>` +
    `<div class="night" style="flex:${n.n}">Night ${fmt(n.n)}</div></div>` +
    `<div class="heat"><span><i style="background:${frpColor(d.median)}"></i>Typical afternoon detection <b>${d.median} MW</b></span>` +
    `<span><i style="background:${frpColor(n.median)}"></i>Typical night detection <b>${n.median} MW</b></span></div>`;
}

/* ---------------------------------------------------------------- story, part 1 */
const resizers = [];
function section(host, id, title, text, cls) {
  const sec = document.createElement("section");
  sec.className = cls || "finding";
  sec.id = id;
  sec.innerHTML = `<div class="text"><h2></h2><p></p></div><figure></figure>`;
  sec.querySelector("h2").textContent = title;
  sec.querySelector("p").innerHTML = text;
  host.appendChild(sec);
  return sec.querySelector("figure");
}
function chartIn(fig, render, captionHtml, tableHtml) {
  const box = document.createElement("div");
  box.className = "chart";
  fig.appendChild(box);
  if (captionHtml) fig.insertAdjacentHTML("beforeend", `<figcaption>${captionHtml}</figcaption>`);
  if (tableHtml) fig.insertAdjacentHTML("beforeend", tableHtml);
  if (render) { render(box); resizers.push(() => render(box)); }
  return box;
}

(() => {
  const share = (D.total / D.raw) * 100;
  $("lead").innerHTML =
    `<p>The coloured dots are the week chosen on the timeline, shaded by how much heat each one gave off; grey dots are every other week. ` +
    `After removing gas flares, industrial heat and low-confidence pixels, ${fmt(D.total)} detections remain from ${D.years[0]} and ${LATEST}, ${share.toFixed(0)}% of the raw record. Five things stand out.</p>`;

  const yearsKey = `${sw(C.ink)}${LATEST} and ${sw(C.grey)}${D.years.filter((y) => y !== LATEST).join(", ")}`;
  const visuals = {
    months: (fig) => chartIn(fig, chartMonths, `Detections per month: ${yearsKey}.`,
      table(["Month", ...D.years], D.months.labels.map((l, i) => [l, ...D.years.map((y) => D.months.series[y][i])]))),
    cumulative: (fig) => chartIn(fig, chartCumulative, "Running total of detections from 1 January."),
    oblasts: (fig) => chartIn(fig, chartOblasts, "All 17 oblasts as defined since June 2022, ranked by total detections. Kazakh names below.",
      table(["Oblast", ...D.years, "Total"], D.regions.map((r) => [`${r.name} (${r.kk})`, ...D.years.map((y) => r[y]), r.total]))),
    cells: (fig) => {
      const box = document.createElement("div");
      box.className = "chart cells-map";
      box.setAttribute("role", "img");
      box.setAttribute("aria-label", `Map of Kazakhstan in squares: the ${fmt(D.cells.half)} squares that hold half of all detections are black, mostly in the north and the south.`);
      fig.appendChild(box);
      fig.insertAdjacentHTML("beforeend", `<figcaption>${sw(C.ink)}The ${fmt(D.cells.half)} squares holding half of all detections, ${sw(C.grey)}the other ${fmt(D.cells.ever - D.cells.half)} with at least one. Each square is 0.25° on a side, about 28 km north to south and 18–21 km east to west.</figcaption>`);
      cellsMap(box);
    },
    daynight: (fig) => chartIn(fig, dayNight, "Heat given off is fire radiative power, in megawatts; the dots use the map's colours."),
  };

  const host = $("findings");
  D.findings.forEach((f) => {
    const fig = section(host, `finding-${f.id}`, f.title, f.text.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]));
    visuals[f.visual](fig);
  });

  // method and caveats
  const clean = D.cleaning;
  $("method").innerHTML =
    `<h2>How this was made</h2>` +
    `<p>Fire data are NASA FIRMS VIIRS S-NPP 375 m detections, standard processing, from the yearly country files (${D.sources.join(", ")}). Filters ran in this order:</p>` +
    `<div class="table-scroll"><table><thead><tr><th>Step</th><th class="t">Removes</th><th>Removed</th><th>Left</th></tr></thead><tbody>` +
    clean.map((s) => `<tr><td>${s.step}</td><td class="t">${s.why}</td><td>${fmt(s.removed)}</td><td>${fmt(s.rows_after)}</td></tr>`).join("") +
    `</tbody></table></div>` +
    `<p>Oblast boundaries are the 17 current oblasts from OpenStreetMap. ${fmt(D.regionFallback)} detections fell outside every oblast, mostly inside Astana, Almaty and Shymkent, which have their own status, or just over the border; they were given the nearest oblast.</p>` +
    `<h2>What the numbers can't tell you</h2><ul>${D.caveats.map((c) => `<li>${c}</li>`).join("")}</ul>` +
    `<h2 id="design-notes">Design</h2>` +
    `<p>Feather-grass paper and green-black ink stand in for the steppe. Each colour has one meaning: grey is context, black is what was observed, blue is the forecast, and the straw-to-ember scale is only ever the heat a fire gave off. ` +
    `Literata, a reading serif, carries the story and IBM Plex Sans the labels and numbers; both cover the Kazakh alphabet (Ә Ғ Қ Ң Ө Ұ Ү Һ І).</p>`;
  $("footer").innerHTML =
    `Fire data: NASA FIRMS. Boundaries: © OpenStreetMap contributors (ODbL), relation ids via Wikidata. Basemap: OpenFreeMap, © OpenMapTiles, OpenStreetMap contributors. Built ${D.built}.`;
})();

/* ---------------------------------------------------------------- part 2: forecast */
let fcTL = null;
(() => {
  const P = D.part2;
  if (!P) return;
  const M = Object.fromEntries(P.metrics.map((r) => [r.model, r]));
  const lg = M["LightGBM"], lw = M["Last week"], ss = M["Seasonal history"];
  const eq = M["LightGBM, same number flagged as Last week"];
  const day = (s) => utc(Date.parse(s + "T00:00:00Z"), { day: 1, month: "short", year: 1 });
  const span = (k) => `${day(P.split[k][0])} to ${day(P.split[k][1])}`;
  const two = (v) => v.toFixed(2);
  const inTen = (v) => { const x = v * 10, r = Math.round(x); return `${Math.abs(x - r) < 0.15 ? "" : x < r ? "nearly " : "over "}${r}`; };
  const testMonths = `${utc(Date.parse(P.split.test[0] + "T00:00:00Z"), { month: "long" })} and ${utc(Date.parse(P.split.test[1] + "T00:00:00Z"), { month: "long", year: 1 })}`;
  const nWeeksModel = Math.round((P.rows.train + P.rows.val + P.rows.test) / D.cells.nCells);
  const host = $("part2");

  host.insertAdjacentHTML("beforeend",
    `<header class="part-head"><h2>Can next week's fires be forecast?</h2>` +
    `<p>For every square on the map, every week, a model gives the chance of at least one detection in the next seven days, using only what was known beforehand. Squares above a cut-off are flagged. Here is how it did on weeks it had never seen, ${testMonths.replace(" and ", " to ")}.</p></header>`);

  // 1. the result, on the map
  const nf = P.newFires;
  const burned = lg.hits + lg.misses;
  const fig1 = section(host, "forecast-map",
    `It flagged ${pct(lg.recall)} of the squares that burned, a week ahead`,
    `The model flagged ${fmt(lg.flagged)} square-weeks; ${fmt(lg.hits)} of them, ${inTen(lg.precision)} of every 10, had a detection. ` +
    `Those hits are ${pct(lg.recall)} of the ${fmt(burned)} square-weeks that burned.`);
  fig1.innerHTML =
    `<div class="fc-map-wrap"><div class="chart cells-map" role="region" aria-label="Map of forecast results for the selected week"></div>` +
    `<p class="fc-readout" aria-live="polite"></p><div class="timeline"></div></div>` +
    `<figcaption>${sw(C.accent)}Flagged and burned, ${sw(C.ink)}burned without a flag, ${sw("transparent", "ring")}flagged but stayed quiet. Bars under the map: squares that burned each week.</figcaption>`;
  forecastMap(fig1);

  // 2. against the simple rule
  const moreHits = eq.hits - lw.hits;
  const fig2 = section(host, "forecast-workload",
    moreHits > 0 ? `With as many flags as "repeat last week", it catches ${fmt(moreHits)} more burning squares` : `With as many flags as "repeat last week", it does no better`,
    `The simplest forecast is to flag every square that burned the week before. Allowed the same ${fmt(lw.flagged)} flags, the model was right ${pct(eq.precision)} of the time against ${pct(lw.precision)}, and caught ${pct(eq.recall)} of burning squares against ${pct(lw.recall)}.`);
  chartIn(fig2, workloadChart,
    `${sw(C.accent)}The model and ${sw(C.grey)}the rule "it burned last week, so it will burn again", both flagging ${fmt(lw.flagged)} square-weeks.`);

  // 3. repeat fires vs new ones
  const fig3 = section(host, "forecast-new",
    "It sees repeat fires coming, not new ones",
    `${pct(nf.share)} of the squares that burned had no detection in the four weeks before. The model flagged ${pct(nf.recall_quiet)} of those, against ${pct(nf.recall_active)} of squares that were already burning.`);
  chartIn(fig3, newFiresChart, "Share of burning squares the model had flagged, split by whether the square had a detection in the previous four weeks.");

  // 4. what it uses
  const imp = P.importance.map((r) => ({ ...r, note: r.note.replace(/cells?/g, (w) => (w === "cells" ? "squares" : "square")) }));
  const top2 = imp[0].share + imp[1].share;
  const wDrop = lg.pr_auc - P.noWeather.test_pr_auc;
  const fig4 = section(host, "forecast-clues",
    wDrop < 0.02 ? "Recent history does the work; weather adds little" : "Recent history leads, and weather helps",
    `Two clues, ${imp[0].short} and ${imp[1].short}, carry ${pct(top2)} of what the model learned. ` +
    (wDrop < 0.02 ? "With every weather clue removed, it scores almost exactly the same." : "Without the weather clues it scores noticeably worse."));
  chartIn(fig4, importanceChart, `The six most useful of ${imp.length} clues, by their share of what the model learned.`);

  function forecastMap(fig) {
    const box = fig.querySelector(".cells-map");
    const readout = fig.querySelector(".fc-readout");
    const deg = P.deg;
    const weeks = P.weekly.weeks, counts = P.weeklyCounts;
    const start = counts.actual.indexOf(Math.max(...counts.actual));
    const cellsFC = (i) => fc(P.weekly.cells[i].map(([r, c, cat]) => square(r, c, deg, { cat })));
    const size = () => { box.style.height = `${fitHeight(box, phone() ? 4 : 12)}px`; };
    size();
    window.addEventListener("resize", size);
    const map = makeMap(box, {
      padding: () => (phone() ? 4 : 12),
      interactive: false,
      sources: { fc: { type: "geojson", data: cellsFC(start) } },
      layers: [
        { id: "fc-hit", type: "fill", source: "fc", filter: ["==", ["get", "cat"], 1], paint: { "fill-color": C.accent } },
        { id: "fc-miss", type: "fill", source: "fc", filter: ["==", ["get", "cat"], 2], paint: { "fill-color": C.ink } },
        { id: "fc-quiet", type: "line", source: "fc", filter: ["==", ["get", "cat"], 3],
          paint: { "line-color": C.accent, "line-width": ["interpolate", ["linear"], ["zoom"], 3, 1, 8, 2] } },
      ],
    });
    let shown = start;
    fcTL = Timeline(fig.querySelector(".timeline"), {
      weeks, counts: counts.actual, start, firstPlayFrom: 0, interval: 650,
      ariaLabel: "Test week shown on the forecast map", playLabel: "Play",
      label: (i) => `${weekLabel(weeks[i])}, ${fmt(counts.actual[i])} squares burned`,
      tipText: (i) => `${fmt(counts.actual[i])} squares burned`,
      onChange: (i) => {
        const cells = P.weekly.cells[i];
        const hits = cells.filter((c) => c[2] === 1).length, miss = cells.filter((c) => c[2] === 2).length, fa = cells.filter((c) => c[2] === 3).length;
        readout.innerHTML = `<b>${weekLabel(weeks[i])}</b>: ${fmt(hits + miss)} squares burned, and ${fmt(hits)} of them had been flagged. ${fmt(fa)} flagged squares stayed quiet.`;
        if (i !== shown) whenStyle(map, () => map.getSource("fc").setData(cellsFC(i)));
        shown = i;
      },
    });
    return map;
  }

  function workloadChart(box) {
    const rows = [["Right when it flags a square", eq.precision, lw.precision], ["Burning squares it caught", eq.recall, lw.recall]];
    const narrow = box.clientWidth < 520;
    const gap = 30, barH = 18, rowH = 22 + 2 * barH + 6 + gap;
    const H = rows.length * rowH - gap;
    const { svg, W } = chartBox(box, H, "The model against repeating last week, with the same number of flags");
    const iw = W - (narrow ? 130 : 210);
    rows.forEach(([name, a, b], i) => {
      const y = i * rowH;
      el("text", { x: 0, y: y + 14, class: "strong" }, svg).textContent = name;
      [[a, C.accent, "the model"], [b, C.grey, "repeat last week"]].forEach(([v, col, who], k) => {
        const by = y + 22 + k * (barH + 6);
        el("path", { d: barPath(0, by, iw * v, barH, true), fill: col }, svg);
        const t = el("text", { x: iw * v + 8, y: by + 13 }, svg);
        t.innerHTML = `<tspan class="${k ? "strong" : "accent"}">${pct(v)}</tspan> ${who}`;
      });
    });
  }

  function newFiresChart(box) {
    const rows = [["Already burning in the four weeks before", nf.recall_active], ["Quiet for the four weeks before", nf.recall_quiet]];
    const barH = 18, rowH = 22 + barH + 26;
    const H = rows.length * rowH - 26;
    const { svg, W } = chartBox(box, H, "Share of burning squares flagged, by recent history");
    const iw = W - 60;
    rows.forEach(([name, v], i) => {
      const y = i * rowH;
      el("text", { x: 0, y: y + 14, class: "strong" }, svg).textContent = name;
      el("path", { d: barPath(0, y + 22, iw * v, barH, true), fill: C.accent }, svg);
      el("text", { x: iw * v + 8, y: y + 22 + 13, class: "accent" }, svg).textContent = pct(v);
    });
  }

  function importanceChart(box) {
    const rows = imp.slice(0, 6);
    const rowH = 42;
    const H = rows.length * rowH - 8;
    const { svg, W } = chartBox(box, H, "The clues the model relies on most");
    const max = rows[0].share, iw = W - 48;
    rows.forEach((r, i) => {
      const y = i * rowH;
      el("text", { x: 0, y: y + 13, class: "strong" }, svg).textContent = r.short.charAt(0).toUpperCase() + r.short.slice(1);
      el("path", { d: barPath(0, y + 19, (iw * r.share) / max, 14, true), fill: C.ink }, svg);
      el("text", { x: (iw * r.share) / max + 8, y: y + 30 }, svg).textContent = pct(r.share);
    });
  }

  function prChart(box) {
    const narrow = box.clientWidth < 500;
    const H = narrow ? 280 : 320;
    const { svg, W } = chartBox(box, H, "Precision against recall for the model and the two simple rules");
    const m = { l: 40, r: 12, t: 28, b: 40 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const xv = (r) => m.l + iw * r, yv = (p) => m.t + ih * (1 - p);
    [0, 0.5, 1].forEach((t) => {
      el("text", { x: m.l - 8, y: yv(t) + 4, "text-anchor": "end" }, svg).textContent = pct(t);
      el("text", { x: xv(t), y: H - 22, "text-anchor": t === 1 ? "end" : t === 0 ? "start" : "middle" }, svg).textContent = pct(t);
    });
    el("line", { x1: m.l, x2: m.l + iw, y1: yv(0) + 0.5, y2: yv(0) + 0.5, stroke: C.grey }, svg);
    el("text", { x: m.l + iw / 2, y: H - 4, "text-anchor": "middle" }, svg).textContent = "Recall: share of burning squares caught";
    el("text", { x: 0, y: 12 }, svg).textContent = "Precision: share of flags that burned";
    const base = yv(P.baseRate);
    el("line", { x1: m.l, x2: m.l + iw, y1: base, y2: base, stroke: C.ink2, "stroke-dasharray": "4 4" }, svg);
    const series = [["LightGBM", C.accent, "The model"], ["Last week", C.ink, "Repeat last week"], ["Seasonal history", C.grey, "Repeat last year"]];
    series.forEach(([k, col]) => {
      const c = P.curves[k];
      const pts = c.recall.map((r, i) => [r, c.precision[i]]).filter(([r]) => r > 0);
      el("path", { d: pts.map(([r, p], i) => `${i ? "L" : "M"}${xv(r).toFixed(1)},${yv(p).toFixed(1)}`).join(""), fill: "none", stroke: col, "stroke-width": 2, "stroke-linejoin": "round" }, svg);
    });
    // key in the empty upper right of the plot
    const kx = xv(narrow ? 0.42 : 0.55), ky = yv(0.92);
    [...series, ["", C.ink2, "Random guess"]].forEach(([k, col, label], i) => {
      const y = ky + i * 18;
      el("line", { x1: kx, x2: kx + 18, y1: y - 4, y2: y - 4, stroke: col, "stroke-width": k ? 2 : 1, "stroke-dasharray": k ? "" : "4 3" }, svg);
      el("text", { x: kx + 24, y, class: k === "LightGBM" ? "accent" : "" }, svg).textContent = `${label}, ${two(k ? M[k].pr_auc : P.baseRate)}`;
    });
  }

  // method: how the forecast works and how it was scored
  const mrow = (r) => `<tr><td>${r.model}</td><td>${r.pr_auc == null ? "–" : two(r.pr_auc)}</td><td>${pct(r.precision)}</td><td>${pct(r.recall)}</td><td>${fmt(r.flagged)}</td><td>${fmt(r.hits)}</td></tr>`;
  const mtable = (rows) => `<div class="table-scroll"><table><thead><tr><th>Approach</th><th>PR-AUC</th><th>Precision</th><th>Recall</th><th>Flagged</th><th>Hits</th></tr></thead><tbody>${rows.map(mrow).join("")}</tbody></table></div>`;
  document.getElementById("design-notes").insertAdjacentHTML("beforebegin",
    `<h2>How the forecast works</h2><ol>` +
    `<li><b>One example is one square in one week.</b> ${fmt(D.cells.nCells)} squares over ${nWeeksModel} complete weeks gives ${fmt(P.rows.train + P.rows.val + P.rows.test)} examples.</li>` +
    `<li><b>The answer to learn is yes or no:</b> did the square have a detection that week? Only ${(P.positiveRate.train * 100).toFixed(1)}% of 2024's examples are yes; the quiet squares stay in, because the model also has to learn what "no fire" looks like.</li>` +
    `<li><b>The clues come only from before the week:</b> where the square is, the week of the year, its own recent detections, its neighbours' detections, and the weather of the days before (temperature, rain, humidity and wind).</li>` +
    `<li><b>The data is split by time, not at random.</b> The model learns from ${span("train")}, its settings are tuned on ${span("val")}, and it is scored once on ${span("test")}, which it never saw. A random split would let it learn from the same fire it is tested on.</li>` +
    `<li><b>The model is LightGBM,</b> which builds small decision trees one after another, each correcting what the earlier ones got wrong. It stopped when the tuning block stopped improving: ${P.params.best_rounds} trees.</li>` +
    `<li><b>It must beat two simple rules:</b> "it burned last week, so it will burn again" and "it burned in the same weeks last year".</li></ol>` +
    `<h2>How the forecast was scored</h2>` +
    `<p><b>Precision</b>: of the squares flagged, the share that burned. <b>Recall</b>: of the squares that burned, the share flagged. Raising the cut-off trades one for the other, so the chart below draws every possible cut-off. <b>PR-AUC</b> is the area under each line; a random guess scores the share of squares that burn, ${two(P.baseRate)} here.</p>` +
    `<figure><div class="chart" id="pr-chart"></div><figcaption>Test block, ${span("test")}. On this measure the model scores ${two(lg.pr_auc)}, repeating last week ${two(lw.pr_auc)} and last year's same weeks ${two(ss.pr_auc)}.</figcaption></figure>` +
    `<p>Settings were chosen by PR-AUC on the tuning block (${span("val")}); the best used ${P.params.num_leaves} leaves per tree and ${P.params.best_rounds} trees. The cut-off of ${P.threshold.toFixed(3)} gave the best balance of precision and recall (F1) on the tuning block. The test block was used once, at the end.</p>` +
    `<h3>Test block, ${fmt(P.rows.test)} square-weeks</h3>${mtable(P.metrics)}` +
    `<details class="more"><summary>Tuning block results</summary>${mtable(P.valMetrics)}</details>` +
    `<details class="more"><summary>The six settings tried</summary><div class="table-scroll"><table><thead><tr><th>Leaves per tree</th><th>Min. examples per leaf</th><th>Trees</th><th>Tuning PR-AUC</th></tr></thead><tbody>${P.tuning.map((g) => `<tr><td>${g.num_leaves}</td><td>${g.min_child_samples}</td><td>${g.best_rounds}</td><td>${g.val_pr_auc.toFixed(3)}</td></tr>`).join("")}</tbody></table></div></details>` +
    `<details class="more"><summary>All ${imp.length} clues</summary><div class="table-scroll"><table><thead><tr><th>Clue</th><th>Share</th></tr></thead><tbody>${imp.map((r) => `<tr><td class="t">${r.note}</td><td>${(r.share * 100).toFixed(1)}%</td></tr>`).join("")}</tbody></table></div></details>` +
    `<p>Without the weather clues the test PR-AUC is ${two(P.noWeather.test_pr_auc)} instead of ${two(lg.pr_auc)}.</p>` +
    `<h2>What the forecast can't do</h2><ul>` +
    `<li>It learned from a single year, 2024, which had less than half of 2025's detections.</li>` +
    `<li>"Same weeks last year" could not be a clue, because 2024 has no year before it in this data. Adding earlier years would allow it.</li>` +
    `<li>Weather comes from a 1° grid, about 110 km across, and describes the days before the week, not the week itself. A real weather forecast for the coming week might help more.</li>` +
    `<li>${fmt(P.droppedOutside)} detections fell in squares whose centre lies outside Kazakhstan and are not part of the forecast.</li>` +
    `</ul>`);
  const pr = $("pr-chart");
  prChart(pr);
  resizers.push(() => prChart(pr));
})();

let lastW = window.innerWidth, rt;
window.addEventListener("resize", () => {
  if (window.innerWidth === lastW) return; // ignore mobile URL-bar height changes
  lastW = window.innerWidth;
  sizeHero();
  clearTimeout(rt);
  rt = setTimeout(() => resizers.forEach((r) => r()), 150);
});

window.__report = { hero, heroTL, get fcTL() { return fcTL; }, busiest };
})();
