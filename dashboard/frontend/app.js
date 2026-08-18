const API_BASE = window.API_BASE || "https://wni-api.onrender.com";
const GEOJSON_URL = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_admin_0_countries.geojson";

let briefData = null;
let globeInstance = null;
let useIntelligence = true;

// Country centroids (lat, lng) for points and arc endpoints
const COUNTRY_COORDS = {
  US: [39.8, -98.5], CN: [35.9, 104.2], RU: [61.5, 105.3], GB: [55.4, -3.4], FR: [46.2, 2.2],
  DE: [51.2, 10.5], JP: [36.2, 138.3], IN: [20.6, 78.9], BR: [-14.2, -51.9], CA: [56.1, -106.3],
  AU: [-25.3, 133.8], KR: [35.9, 127.8], IR: [32.4, 53.7], SA: [23.9, 45.1], IL: [31.0, 34.9],
  UA: [48.4, 31.2], TR: [39.0, 35.2], PL: [52.0, 19.4], ES: [40.5, -3.7], IT: [41.9, 12.6],
  MX: [23.6, -102.5], ZA: [-30.6, 22.9], EG: [26.8, 30.8], NG: [9.1, 8.7], PK: [30.4, 69.3],
  IQ: [33.2, 43.7], SY: [35.0, 38.5], YE: [15.6, 48.5], TH: [15.9, 101.0], VN: [14.1, 108.3],
  ID: [-0.8, 113.9], MY: [4.2, 101.9], PH: [12.9, 121.8], AR: [-38.4, -63.6], CO: [4.6, -74.1],
  AE: [23.8, 54.3], QA: [25.3, 51.2], KW: [29.3, 47.5], JO: [31.2, 36.2], LB: [33.9, 35.9],
  NL: [52.1, 5.3], BE: [50.5, 4.5], SE: [62.2, 17.6], NO: [60.5, 8.5], FI: [64.0, 26.0],
  GR: [39.1, 21.8], PT: [39.4, -8.2], CZ: [49.8, 15.5], HU: [47.2, 19.5], AT: [47.5, 14.6],
  CH: [46.8, 8.2], IE: [53.1, -8.0], RO: [45.9, 24.9], BD: [23.7, 90.4], MM: [21.2, 96.0],
  LK: [7.9, 80.8], NP: [28.4, 84.1], TW: [23.7, 121.0], HK: [22.3, 114.2], KZ: [48.0, 68.0],
  UZ: [41.4, 64.6], VE: [6.4, -66.6], EC: [-1.8, -78.2], PE: [-9.2, -75.0], CL: [-35.7, -71.4],
  DZ: [28.0, 2.0], MA: [31.8, -7.1], TN: [34.0, 9.5], LY: [27.0, 17.0], KE: [0.2, 37.9],
  ET: [9.1, 40.5], GH: [7.9, -1.0], TZ: [-6.4, 34.9], UG: [1.4, 32.3], ZW: [-19.0, 29.2],
};

function getTensionColor(tensionScore) {
  if (tensionScore == null || tensionScore === undefined) return "#3fb950";
  const s = Number(tensionScore);
  if (s <= 30) return "#22c55e";
  if (s <= 60) return "#f97316";
  return "#ef4444";
}

function getCountryCode(feature) {
  const p = feature.properties || {};
  return (p.ISO_A2 || p.iso_a2 || p.ADM0_A3 || feature.id || "").toString().toUpperCase().replace(/-99/g, "").slice(0, 2);
}

function normalizeCountryEntry(code, raw) {
  if (!raw) return null;
  return {
    iso2: code,
    name: raw.name || code,
    region: raw.region || "",
    summary: raw.summary || "No summary.",
    tension_score: raw.tension_score != null ? raw.tension_score : null,
    bias_detected: !!raw.bias_detected,
    events: Array.isArray(raw.events) ? raw.events : [],
    items: raw.items || (raw.events && raw.events[0] && raw.events[0].articles ? raw.events[0].articles.slice(0, 5) : []) || [],
  };
}

function escapeHtml(s) {
  if (!s) return "";
  const div = document.createElement("div");
  div.textContent = s;
  return div.innerHTML;
}

function renderHeadlineList(countries) {
  const ul = document.getElementById("headline-list");
  if (!ul) return;
  ul.innerHTML = "";
  if (!countries || typeof countries !== "object") return;
  const items = [];
  for (const [code, c] of Object.entries(countries)) {
    const name = c.name || code;
    (c.items || []).forEach((it) => {
      items.push({ code, name, title: it.title || it.headline || "No title", url: it.url || (it.urls && it.urls[0]) || "#" });
    });
  }
  items.sort((a, b) => (b.code || "").localeCompare(a.code || ""));
  items.slice(0, 40).forEach((it) => {
    const li = document.createElement("li");
    const a = document.createElement("a");
    a.href = it.url;
    a.target = "_blank";
    a.rel = "noopener";
    a.textContent = (it.title || "").slice(0, 100) + (it.title && it.title.length > 100 ? "…" : "");
    li.appendChild(a);
    const meta = document.createElement("div");
    meta.className = "headline-meta";
    meta.textContent = `${it.name} (${it.code})`;
    li.appendChild(meta);
    ul.appendChild(li);
  });
  if (items.length === 0) ul.innerHTML = "<li class=\"headline-meta\">No headlines. Refresh or select a country.</li>";
}

function renderBrief(data) {
  briefData = data;
  document.getElementById("brief-loading") && (document.getElementById("brief-loading").hidden = true);
  document.getElementById("brief-error") && (document.getElementById("brief-error").hidden = true);
  const dateStr = data.date || new Date().toISOString().slice(0, 10);
  const dateEl = document.getElementById("brief-date");
  const footerDate = document.getElementById("footer-date");
  if (dateEl) dateEl.textContent = dateStr;
  if (footerDate) footerDate.textContent = new Date().toLocaleTimeString("en-US", { hour12: false });
  let countries = data.countries != null ? data.countries : data;
  const arcsFromApi = data.arcs != null ? data.arcs : (countries && countries.arcs);
  const countriesContext = data.countries_context || {};
  if (countries && countries.arcs) delete countries.arcs;
  initGlobe(countries, arcsFromApi, countriesContext);
  renderCountryPanel(null);
  renderHeadlineList(countries);
}

async function fetchBrief() {
  showBriefLoading(true);
  try {
    if (useIntelligence) {
      const res = await fetch(`${API_BASE}/intelligence?max_articles=2000`);
      if (res.ok) {
        const data = await res.json();
        const countries = {};
        for (const [code, entry] of Object.entries(data)) {
          if (code === "arcs") continue;
          countries[code] = { ...entry, name: entry.name || code, region: entry.region || "" };
        }
        renderBrief({ title: "GLOBAL INTELLIGENCE BRIEF", date: new Date().toISOString().slice(0, 10), countries, arcs: data.arcs, regions: {} });
        return;
      }
    }
    const res = await fetch(`${API_BASE}/generate`);
    if (!res.ok) throw new Error(res.statusText);
    const data = await res.json();
    const hasShape = data && typeof data === "object" && Object.keys(data).some((k) => k.length === 2 && data[k]?.name != null);
    const payload = hasShape ? { title: "GLOBAL INTELLIGENCE BRIEF", date: new Date().toISOString().slice(0, 10), countries: data, arcs: data.arcs, regions: {} } : data;
    renderBrief(payload);
  } catch (e) {
    showBriefError("Could not load brief. Is the API running? " + (e.message || ""));
  }
}

function buildConflictArcs(countries, arcsFromApi) {
  // Prefer arcs from API: countries mentioned together in the same headlines (e.g. Israel–Iran, Ukraine–Russia)
  if (arcsFromApi && Array.isArray(arcsFromApi) && arcsFromApi.length > 0) {
    return arcsFromApi
      .filter((link) => link.from && link.to && COUNTRY_COORDS[link.from] && COUNTRY_COORDS[link.to])
      .map((link) => {
        const [latA, lngA] = COUNTRY_COORDS[link.from];
        const [latB, lngB] = COUNTRY_COORDS[link.to];
        const tensionA = countries && countries[link.from] && countries[link.from].tension_score != null ? countries[link.from].tension_score : 50;
        const tensionB = countries && countries[link.to] && countries[link.to].tension_score != null ? countries[link.to].tension_score : 50;
        const strength = typeof link.strength === "number" ? Math.max(0, Math.min(100, link.strength)) : 50;
        return {
          startLat: latA,
          startLng: lngA,
          endLat: latB,
          endLng: lngB,
          strength,
          color: [getTensionColor(tensionA), getTensionColor(tensionB)],
        };
      });
  }
  // Fallback: connect high-tension countries by score (legacy behavior)
  const conflict = Object.entries(countries || {})
    .filter(([code, c]) => (c.tension_score != null && Number(c.tension_score) >= 50) && COUNTRY_COORDS[code])
    .sort((a, b) => (Number(b[1].tension_score) || 0) - (Number(a[1].tension_score) || 0))
    .slice(0, 12);
  const arcs = [];
  for (let i = 0; i < conflict.length; i++) {
    for (let j = i + 1; j < Math.min(i + 4, conflict.length); j++) {
      const [codeA, codeB] = [conflict[i][0], conflict[j][0]];
      const [latA, lngA] = COUNTRY_COORDS[codeA];
      const [latB, lngB] = COUNTRY_COORDS[codeB];
      arcs.push({
        startLat: latA,
        startLng: lngA,
        endLat: latB,
        endLng: lngB,
        color: [getTensionColor(conflict[i][1].tension_score), getTensionColor(conflict[j][1].tension_score)],
      });
    }
  }
  return arcs;
}

function buildEventPoints(countries) {
  return Object.entries(countries || {})
    .filter(([code]) => COUNTRY_COORDS[code])
    .map(([code, c]) => {
      const [lat, lng] = COUNTRY_COORDS[code];
      const tension = c.tension_score != null ? Number(c.tension_score) : 0;
      const eventCount = (c.events && c.events.length) || (c.items && c.items.length) || 0;
      return {
        lat,
        lng,
        code,
        name: c.name || code,
        tension,
        eventCount,
        color: getTensionColor(tension),
      };
    });
}

function showBriefLoading(show) {
  const loading = document.getElementById("brief-loading");
  const err = document.getElementById("brief-error");
  if (loading) loading.hidden = !show;
  if (err) { err.hidden = true; err.textContent = ""; }
}

function showBriefError(msg) {
  const loading = document.getElementById("brief-loading");
  const err = document.getElementById("brief-error");
  if (loading) loading.hidden = true;
  if (err) { err.textContent = msg; err.hidden = false; }
}

function initGlobe(countries, arcsFromApi, countriesContext) {
  const container = document.getElementById("globe-container");
  if (!container || !container.offsetParent) return;

  if (typeof Globe === "undefined") {
    container.innerHTML = "<p class=\"brief-loading\">Globe.gl failed to load. Check script order (Three.js then Globe.gl).</p>";
    return;
  }

  if (!globeInstance) {
    globeInstance = new Globe(container)
      .globeImageUrl("https://cdn.jsdelivr.net/npm/three-globe@2.31.0/example/img/earth-dark.jpg")
      .bumpImageUrl("https://cdn.jsdelivr.net/npm/three-globe@2.31.0/example/img/earth-topology.png")
      .backgroundImageUrl("https://cdn.jsdelivr.net/npm/three-globe@2.31.0/example/img/night-sky.png")
      .showAtmosphere(true)
      .atmosphereColor("#0a0e14")
      .atmosphereAltitude(0.2)
      .polygonSideColor(() => "rgba(0,0,0,0.2)")
      .polygonStrokeColor(() => "rgba(255,255,255,0.1)")
      .polygonAltitude(0);
  }

  fetch(GEOJSON_URL)
    .then((r) => r.json())
    .then((geojson) => {
      const features = geojson.features || [];
      features.forEach((f) => {
        const code = getCountryCode(f);
        const c = countries[code];
        const tension = c && c.tension_score != null ? Number(c.tension_score) : null;
        f.__tensionColor = getTensionColor(tension);
        f.__tension = tension;
        f.__code = code;
        f.__name = (c && c.name) || f.properties?.NAME || code;
        f.__summary = (c && c.summary) ? (c.summary.slice(0, 80) + "…") : "";
        f.__context = countriesContext && countriesContext[code] ? countriesContext[code] : null;
      });

      globeInstance
        .polygonsData(features)
        .polygonCapColor((d) => d.__tensionColor)
        .polygonAltitude((d) => (d.__tension != null ? Math.max(0, d.__tension / 100) * 0.12 : 0))
        .polygonLabel((d) => {
          const name = d.__name || d.properties?.NAME || d.__code;
          const ctx = d.__context || {};
          const polit = ctx.political_system || "Political system: unknown";
          const doctrineArr = Array.isArray(ctx.strategic_doctrine) ? ctx.strategic_doctrine : (ctx.strategic_doctrine ? [ctx.strategic_doctrine] : []);
          const geoArr = Array.isArray(ctx.geopolitical_context) ? ctx.geopolitical_context : (ctx.geopolitical_context ? [ctx.geopolitical_context] : []);
          const doctrine = doctrineArr.length ? doctrineArr.join("; ") : "Strategic doctrine: not profiled.";
          const geo = geoArr.length ? geoArr.join("; ") : "";
          const tensionLine = d.__tension != null ? `Tension index: ${d.__tension}` : "";
          return `
<div class="globe-tooltip">
  <div class="intel-title">${name}</div>
  <div class="intel-line">${polit}</div>
  <div class="intel-line"><strong>Doctrine:</strong> ${doctrine}</div>
  ${tensionLine ? `<div class="intel-line"><strong>Tension:</strong> ${tensionLine}</div>` : ""}
  ${geo ? `<div class="intel-body">${geo}</div>` : ""}
</div>`;
        })
        .onPolygonClick((d) => {
          const code = d.__code;
          const c = countries[code];
          const payload = c ? normalizeCountryEntry(code, c) : { iso2: code, name: d.__name, region: "", summary: "No data.", events: [], items: [] };
          renderCountryPanel(payload);
        });
    })
    .catch(() => {});

  const pointsData = buildEventPoints(countries);
  globeInstance
    .pointsData(pointsData)
    .pointLat("lat")
    .pointLng("lng")
    .pointColor("color")
    .pointAltitude((d) => 0.02 + (d.tension / 100) * 0.08)
    .pointRadius((d) => 0.15 + (d.eventCount ? 0.08 : 0))
    .pointLabel((d) => `<div class="globe-tooltip">${d.name} (${d.code})<br/>Tension: ${d.tension}<br/>Events: ${d.eventCount}</div>`)
    .pointsMerge(false);

  const arcsData = buildConflictArcs(countries, arcsFromApi);
  globeInstance
    .arcsData(arcsData)
    .arcStartLat("startLat")
    .arcStartLng("startLng")
    .arcEndLat("endLat")
    .arcEndLng("endLng")
    .arcColor("color")
    .arcStroke((d) => {
      const s = typeof d.strength === "number" ? d.strength : 50;
      return 0.3 + (Math.max(0, Math.min(100, s)) / 100) * 0.7; // 0.3–1.0
    })
    .arcDashLength(0.5)
    .arcDashGap(0.2)
    .arcDashAnimateTime(2000)
    .arcsTransitionDuration(500);
}

function renderCountryPanel(country) {
  const placeholder = document.getElementById("country-panel-placeholder");
  const content = document.getElementById("country-content");
  if (!placeholder || !content) return;
  if (!country) {
    placeholder.hidden = false;
    content.hidden = true;
    return;
  }
  placeholder.hidden = true;
  content.hidden = false;
  const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text || ""; };
  set("country-name", country.name || country.iso2);
  set("country-region", country.region ? "Region: " + country.region : "");
  const tensionEl = document.getElementById("country-tension");
  if (tensionEl) {
    if (country.tension_score != null) {
      tensionEl.hidden = false;
      tensionEl.textContent = "Tension: " + country.tension_score;
      tensionEl.className = "country-tension country-tension--" + (country.tension_score <= 30 ? "low" : country.tension_score <= 60 ? "medium" : "high");
    } else tensionEl.hidden = true;
  }
  const biasEl = document.getElementById("country-bias");
  if (biasEl) {
    biasEl.hidden = !country.bias_detected;
    if (country.bias_detected) biasEl.textContent = "Bias / propaganda patterns detected";
  }
  set("country-summary", country.summary || "No summary.");
  const eventsContainer = document.getElementById("country-events");
  const itemsList = document.getElementById("country-items");
  if (eventsContainer) {
    if (Array.isArray(country.events) && country.events.length > 0) {
      eventsContainer.hidden = false;
      eventsContainer.innerHTML = "<h5 class=\"country-events-title\">Events</h5>";
      const ul = document.createElement("ul");
      ul.className = "country-events-list";
      country.events.forEach((evt) => {
        const li = document.createElement("li");
        li.className = "country-event";
        const headline = escapeHtml(evt.headline_summary || "Event");
        const artLinks = (evt.articles || []).slice(0, 3).map((a) => {
          const url = a.url || "#";
          const title = (a.title || "Link").slice(0, 50) + (a.title && a.title.length > 50 ? "…" : "");
          return `<a href="${url}" target="_blank" rel="noopener">${escapeHtml(title)}</a>`;
        }).join(" · ");
        li.innerHTML = `<div class="country-event-headline">${headline}</div>${artLinks ? `<div class="country-event-links">${artLinks}</div>` : ""}`;
        ul.appendChild(li);
      });
      eventsContainer.appendChild(ul);
    } else { eventsContainer.hidden = true; eventsContainer.innerHTML = ""; }
  }
  if (itemsList) {
    itemsList.innerHTML = "";
    (country.items || []).slice(0, 8).forEach((it) => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = (it.urls && it.urls[0]) || it.url || "#";
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = (it.headline || it.title || "Link").slice(0, 70) + ((it.headline || it.title || "").length > 70 ? "…" : "");
      li.appendChild(a);
      itemsList.appendChild(li);
    });
  }
}

function init() {
  checkApi();
  fetchBrief();
  const btn = document.getElementById("btn-refresh");
  if (btn) btn.addEventListener("click", fetchBrief);
}

async function checkApi() {
  const el = document.getElementById("api-status");
  if (!el) return;
  try {
    const res = await fetch(`${API_BASE}/health`);
    const data = await res.json();
    el.textContent = data.status === "healthy" ? "Live" : "Error";
    el.classList.toggle("ok", data.status === "healthy");
  } catch (err) {
    el.textContent = "Offline";
  }
}

init();
