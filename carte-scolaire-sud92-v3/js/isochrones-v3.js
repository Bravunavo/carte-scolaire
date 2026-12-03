/* V3 — static, same-origin walking isochrones. No API key and no routing call. */
(function () {
  'use strict';
  const DATA_URL = 'data/isochrones-pietons.geojson';
  const state = { map: null, data: null, layers: {}, control: null };

  // This file must be loaded after Leaflet and before the existing app.js.
  // Capturing L.map lets V3 integrate without modifying the existing application.
  if (window.L && typeof window.L.map === 'function' && !window.L.map.__v3wrapped) {
    const original = window.L.map;
    const wrapped = function () {
      const map = original.apply(this, arguments);
      window.__schoolMapV3Map = map;
      return map;
    };
    wrapped.__v3wrapped = true;
    window.L.map = wrapped;
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>'"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
  }
  function styleFor(minutes) {
    return minutes === 10
      ? { color:'#23724a', weight:1.6, fillColor:'#2f8f5b', fillOpacity:0.24, pane:'overlayPane' }
      : { color:'#a97908', weight:1.4, fillColor:'#d6a21c', fillOpacity:0.21, pane:'overlayPane' };
  }
  function popup(feature) {
    const p = feature.properties || {};
    const label = p.minutes === 10 ? '0–10 minutes à pied' : '10–15 minutes à pied';
    return '<div class="popup v3-iso-popup"><h3>' + escapeHtml(p.station) + '</h3>' +
      '<p><strong>' + label + '</strong></p>' +
      '<p>Calcul V3 sur réseau piéton OpenStreetMap local.<br>' +
      'Accès retenus : ' + escapeHtml(p.access_count) + ' (' + escapeHtml(p.access_mode) + ').<br>' +
      'Surface : ' + escapeHtml(p.area_km2) + ' km².</p></div>';
  }
  function makeLayer(minutes) {
    const selected = { type:'FeatureCollection', features: state.data.features.filter(f => Number(f.properties && f.properties.minutes) === minutes) };
    return L.geoJSON(selected, { style: () => styleFor(minutes), onEachFeature: (f,l) => l.bindPopup(popup(f)) });
  }
  function addStatus(message, kind) {
    let el = document.getElementById('isochronesV3Status');
    if (!el) {
      el = document.createElement('div'); el.id = 'isochronesV3Status'; el.className = 'v3-status';
      const target = document.querySelector('#tab-layers') || document.querySelector('#panel') || document.body;
      target.insertBefore(el, target.firstChild || null);
    }
    el.className = 'v3-status ' + (kind || 'ok'); el.textContent = message;
  }
  function neutraliseLegacyIsochroneCard() {
    document.querySelectorAll('input,button,label,h3,summary,p').forEach(el => {
      const text = (el.textContent || '') + ' ' + (el.getAttribute && (el.getAttribute('placeholder') || ''));
      if (/OpenRouteService|clé\s*ORS|Calculer\s*10\/?15/i.test(text)) {
        const card = el.closest('.card,details,.layergroup');
        if (card && !card.dataset.v3Processed) { card.dataset.v3Processed='1'; card.style.display='none'; }
      }
    });
  }
  async function initialise() {
    if (!window.L) { addStatus('V3 : Leaflet indisponible.', 'error'); return; }
    for (let i=0; i<80 && !window.__schoolMapV3Map; i++) await new Promise(r => setTimeout(r, 100));
    state.map = window.__schoolMapV3Map;
    if (!state.map) { addStatus('V3 : carte Leaflet non détectée. Vérifier l’ordre des scripts.', 'error'); return; }
    try {
      const response = await fetch(DATA_URL, { cache:'no-cache', credentials:'same-origin' });
      if (!response.ok) throw new Error('HTTP ' + response.status);
      state.data = await response.json();
      const md = state.data.metadata || {};
      if (md.status !== 'GENERATED' || !Array.isArray(state.data.features) || state.data.features.length !== 12) {
        throw new Error('GeoJSON non généré ou incomplet');
      }
      state.layers.ten = makeLayer(10); state.layers.fifteen = makeLayer(15);
      state.layers.fifteen.addTo(state.map); state.layers.ten.addTo(state.map);
      state.control = L.control.layers(null, {
        '<span class="v3-key v3-green"></span> Isochrones 0–10 min': state.layers.ten,
        '<span class="v3-key v3-yellow"></span> Isochrones 10–15 min': state.layers.fifteen
      }, { collapsed:false, position:'topright' }).addTo(state.map);
      addStatus('V3 chargée · 6 gares · 12 polygones statiques · aucun appel de routage', 'ok');
      neutraliseLegacyIsochroneCard();
      window.dispatchEvent(new CustomEvent('isochrones-v3-ready', { detail:{ metadata:md, layers:state.layers } }));
    } catch (error) {
      console.error('Isochrones V3', error);
      addStatus('Isochrones V3 indisponibles : ' + error.message + '. Lancez le workflow de génération V3.', 'error');
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', initialise, {once:true});
  else initialise();
})();
