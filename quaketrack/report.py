"""Write a single self-contained HTML map (Leaflet loaded from a CDN)."""
from __future__ import annotations

import html
import json
from pathlib import Path

import pandas as pd

TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Earthquake situations as of __ASOF__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<style>
 body{margin:0;font:14px/1.4 system-ui,sans-serif;display:flex;height:100vh}
 #side{width:360px;overflow:auto;padding:12px;border-right:1px solid #ddd}
 #map{flex:1}
 .s{border:1px solid #ddd;border-radius:6px;padding:8px;margin:8px 0;cursor:pointer}
 .grow{border-color:#c62828;background:#fff5f5}
 .tag{font-size:12px;color:#fff;background:#c62828;border-radius:3px;padding:1px 5px}
 .muted{color:#666;font-size:12px}
</style></head><body>
<div id="side"><h2 style="margin:4px 0">Developing situations</h2>
<div class="muted">USGS catalog, M__MINMAG__+, __DAYS__ days to __ASOF__ UTC. __NEV__ quakes, __NSIT__ situations.
Red = growing in the last 24 h. Forecasts are M4+ aftershocks in the next 7 days.</div>
<div id="list"></div></div>
<div id="map"></div>
<script>
const EV = __EVENTS__, SIT = __SITS__;
const esc = x => String(x).replace(/[&<>]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[ch]));
const map = L.map('map').setView([20, 0], 2);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
  {maxZoom: 12, attribution: '&copy; OpenStreetMap contributors'}).addTo(map);
const byC = {}; SIT.forEach(s => byC[s.cluster] = s);
EV.forEach(e => {
  const s = byC[e.c];
  const col = !s ? '#9e9e9e' : (s.growing ? '#c62828' : '#ef6c00');
  L.circleMarker([e.lat, e.lon], {radius: Math.max(2, (e.mag - 1.5) * 2.2), color: col,
    weight: 1, fillOpacity: s ? 0.6 : 0.3})
   .bindPopup(`M${e.mag.toFixed(1)} ${esc(e.place)}<br>${e.t}`).addTo(map);
});
const list = document.getElementById('list');
SIT.forEach(s => {
  const d = document.createElement('div');
  d.className = 's' + (s.growing ? ' grow' : '');
  let f = '';
  if (s.forecast) f = `<div>Aftershock forecast: about <b>${s.forecast.next7d_mean}</b> M4+ in the next 7 days
    (90% range ${s.forecast.next7d_90[0]}&ndash;${s.forecast.next7d_90[1]}); ${s.forecast.m4_so_far} so far.</div>`;
  d.innerHTML = `<b>M${s.max_mag.toFixed(1)}</b> ${esc(s.place)} ${s.growing ? '<span class="tag">growing</span>' : ''}
    <div class="muted">${s.n} quakes, ${s.n_last24h} in last 24 h (before that ${s.prior_per_day}/day)</div>${f}`;
  d.onclick = () => map.setView([s.lat, s.lon], 7);
  list.appendChild(d);
});
</script></body></html>
"""


def _js(obj) -> str:
    return json.dumps(obj).replace("</", "<\\/")


def write_report(path: Path | str, events: pd.DataFrame, sits: list[dict], as_of: pd.Timestamp,
                 days: float, min_mag: float) -> Path:
    ev = [{"lat": round(float(r.latitude), 3), "lon": round(float(r.longitude), 3), "mag": float(r.mag),
           "place": str(r.place), "t": r.time.strftime("%Y-%m-%d %H:%M"), "c": int(r.cluster)}
          for r in events.itertuples()]
    page = (TEMPLATE.replace("__EVENTS__", _js(ev)).replace("__SITS__", _js(sits))
            .replace("__ASOF__", html.escape(as_of.strftime("%Y-%m-%d %H:%M")))
            .replace("__MINMAG__", f"{min_mag:g}").replace("__DAYS__", f"{days:g}")
            .replace("__NEV__", str(len(ev))).replace("__NSIT__", str(len(sits))))
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(page, encoding="utf-8")
    return p
