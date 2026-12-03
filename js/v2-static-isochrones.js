/* Carte scolaire Sud 92 — V2 static walking isochrones
 * Load this file AFTER Leaflet and BEFORE the existing application script.
 * It performs no routing request from the browser.
 */
(() => {
  'use strict';
  const DATA_URL = 'data/isochrones-pietons.geojson';
  const STATIONS = [
    ['robinson', 'Robinson', 2.281111, 48.780278],
    ['sceaux', 'Sceaux', 2.297143, 48.781471],
    ['bourg-la-reine', 'Bourg-la-Reine', 2.312222, 48.780278],
    ['parc-de-sceaux', 'Parc de Sceaux', 2.310278, 48.770833],
    ['la-croix-de-berny', 'La Croix de Berny', 2.304722, 48.762500],
    ['antony', 'Antony', 2.300717, 48.754378]
  ];
  const nativeFetch = window.fetch.bind(window);
  let mapInstance = null;
  let layer10 = null;
  let layer15 = null;
  let layerControl = null;

  const dataPromise = nativeFetch(DATA_URL, { cache: 'no-store' }).then(async (r) => {
    if (!r.ok) throw new Error(`HTTP ${r.status} pour ${DATA_URL}`);
    const data = await r.json();
    validateData(data);
    window.__STATIC_ISOCHRONES_V2__ = data;
    return data;
  });

  function validateData(data) {
    if (!data || data.type !== 'FeatureCollection') throw new Error('GeoJSON invalide');
    if (data.metadata?.status !== 'GENERATED') throw new Error(data.metadata?.message || 'Isochrones non encore générés');
    if (!Array.isArray(data.features) || data.features.length !== 18) throw new Error('18 géométries attendues (3 × 6 gares)');
    const ids = new Set(data.features.map(f => f.properties?.station_id));
    if (ids.size !== 6) throw new Error('Six gares distinctes attendues');
    for (const f of data.features) {
      if (!['Polygon', 'MultiPolygon'].includes(f.geometry?.type)) throw new Error('Polygone ou multipolygone attendu');
    }
  }

  function nearestStation(lon, lat) {
    let best = null;
    for (const s of STATIONS) {
      const d = (s[2] - lon) ** 2 + (s[3] - lat) ** 2;
      if (!best || d < best.d) best = { id: s[0], d };
    }
    return best;
  }

  function orsLikeResponse(data, requestBody) {
    const coords = requestBody?.locations?.[0];
    if (!Array.isArray(coords) || coords.length < 2) throw new Error('Coordonnées ORS absentes');
    const station = nearestStation(Number(coords[0]), Number(coords[1]));
    if (!station || station.d > 0.0002) throw new Error('Aucune gare V2 proche de la requête');
    const features = data.features
      .filter(f => f.properties?.station_id === station.id && f.properties?.kind === 'cumulative')
      .map(f => ({
        type: 'Feature', geometry: f.geometry,
        properties: { ...f.properties, value: Number(f.properties.minutes) * 60, group_index: 0 }
      }));
    return new Response(JSON.stringify({ type: 'FeatureCollection', features }), {
      status: 200, headers: { 'Content-Type': 'application/geo+json' }
    });
  }

  // Compatibility bridge: if the V1 code still calls ORS after the user presses
  // its old button, answer locally with the precomputed cumulative polygons.
  // No API key or cross-origin request is sent.
  window.fetch = async (input, init = {}) => {
    const url = typeof input === 'string' ? input : (input?.url || '');
    if (!url.includes('api.openrouteservice.org/v2/isochrones')) return nativeFetch(input, init);
    const data = await dataPromise;
    let body = {};
    try { body = typeof init.body === 'string' ? JSON.parse(init.body) : (init.body || {}); }
    catch { throw new Error('Corps de requête isochrone illisible'); }
    return orsLikeResponse(data, body);
  };

  function style10(f) {
    return { color: '#247a46', weight: 1.5, fillColor: '#42a66a', fillOpacity: 0.26 };
  }
  function style15(f) {
    return { color: '#b07b00', weight: 1.5, fillColor: '#e2b93f', fillOpacity: 0.25 };
  }
  function tooltip(feature) {
    const p = feature.properties || {};
    const access = p.access_confidence === 'osm_station_entrances'
      ? `${p.access_count} accès OSM` : 'centre de gare accroché au réseau — accès exact non vérifié';
    return `<strong>${p.station_name}</strong><br>${p.band} min à pied<br><small>${access}</small>`;
  }

  function addStaticLayers(data) {
    if (!mapInstance || !window.L) return;
    if (layer10) return;
    const ten = data.features.filter(f => f.properties?.kind === 'cumulative' && f.properties?.band === '0-10');
    const fifteenBand = data.features.filter(f => f.properties?.kind === 'band' && f.properties?.band === '10-15');
    layer15 = L.geoJSON({ type: 'FeatureCollection', features: fifteenBand }, {
      style: style15, onEachFeature: (f, l) => l.bindTooltip(tooltip(f), { sticky: true })
    }).addTo(mapInstance);
    layer10 = L.geoJSON({ type: 'FeatureCollection', features: ten }, {
      style: style10, onEachFeature: (f, l) => l.bindTooltip(tooltip(f), { sticky: true })
    }).addTo(mapInstance);
    layerControl = L.control.layers(null, {
      'À pied ≤ 10 min (réseau)': layer10,
      'À pied 10–15 min (réseau)': layer15
    }, { collapsed: true, position: 'topright' }).addTo(mapInstance);
    mapInstance.fire('isochrones:loaded', { data, layer10, layer15 });
    window.dispatchEvent(new CustomEvent('isochrones:loaded', { detail: { data } }));
  }

  function showStatus(message, kind = 'warning') {
    const host = document.querySelector('#globalStatus') || document.querySelector('header') || document.body;
    let box = document.querySelector('#v2IsochroneStatus');
    if (!box) {
      box = document.createElement('div');
      box.id = 'v2IsochroneStatus';
      box.style.cssText = 'margin:8px 0;padding:8px 10px;border-radius:7px;font:12px/1.35 system-ui;background:#fff3cd;color:#5f4c00;border:1px solid #ead489';
      if (host === document.body) host.prepend(box);
      else host.insertAdjacentElement('afterend', box);
    }
    box.dataset.kind = kind;
    if (kind === 'ok') box.style.cssText += ';background:#dff3e7;color:#225b39;border-color:#b9dfc8';
    box.textContent = message;
  }

  function modernizeOldControls(data) {
    const inputs = [...document.querySelectorAll('input')];
    for (const input of inputs) {
      const text = `${input.name || ''} ${input.id || ''} ${input.placeholder || ''}`.toLowerCase();
      if (text.includes('ors') || text.includes('openroute') || text.includes('api')) {
        input.value = 'STATIC-V2-NO-KEY';
        const row = input.closest('label, .field, .form-group') || input;
        row.style.display = 'none';
      }
    }
    const buttons = [...document.querySelectorAll('button')];
    const button = buttons.find(b => /calculer\s*10\/?15|min.*isochrone/i.test(b.textContent || ''));
    if (button) {
      button.textContent = 'Recharger les isochrones pré-calculés';
      button.title = 'Lecture locale du GeoJSON — aucun appel ORS depuis le navigateur';
      if (!button.dataset.v2Triggered) {
        button.dataset.v2Triggered = '1';
        // Populate V1 internal state through the local fetch bridge when possible.
        setTimeout(() => button.click(), 150);
      }
    }
    const fallbackNames = data.metadata?.access_fallback_stations || [];
    const suffix = fallbackNames.length
      ? ` Accès exact non vérifié pour : ${fallbackNames.join(', ')}.` : ' Accès de gare issus d’OpenStreetMap.';
    showStatus(`V2 : isochrones piétons statiques chargés, sans appel ORS.${suffix}`, fallbackNames.length ? 'warning' : 'ok');
  }

  // Capture the Leaflet map even if the existing app keeps it in a local const.
  if (window.L?.map) {
    const originalMap = window.L.map;
    const wrapped = function (...args) {
      const map = originalMap.apply(this, args);
      mapInstance = map;
      window.__SCHOOL_MAP_V2__ = map;
      dataPromise.then(addStaticLayers).catch(err => showStatus(`V2 non chargée : ${err.message}`));
      return map;
    };
    Object.assign(wrapped, originalMap);
    window.L.map = wrapped;
  }

  document.addEventListener('DOMContentLoaded', () => {
    dataPromise.then(data => {
      addStaticLayers(data);
      setTimeout(() => modernizeOldControls(data), 500);
    }).catch(err => showStatus(`Isochrones V2 indisponibles : ${err.message}. Consultez l’onglet Actions du dépôt.`, 'warning'));
  });
})();
