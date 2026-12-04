/* Carte scolaire Sud 92 - améliorations V4
 * Charger APRES Leaflet et AVANT app.js.
 * Fonctionne sans modifier app.js : capture des GeoJSON, filtre par gare,
 * secteurs officiels et indicateurs de résultats explicites.
 */
(function (root, factory) {
  const api = factory(root || {});
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.CarteScolaireV4 = api;
})(typeof window !== 'undefined' ? window : globalThis, function (root) {
  'use strict';

  const SOURCES = {
    antony: 'https://www.ville-antony.fr/recherche-ecole',
    sceaux: 'https://www.sceaux.fr/sites/default/files/2023-12/plan-de-sceaux-secteurs-2024.pdf',
    blr: 'https://www.espace-citoyens.net/bourg-la-reine/espace-citoyens/App_Ressources/fichiers_mairie/documents/Enfance/planscolaire2026V2.pdf',
    collegePage: 'https://www.hauts-de-seine.fr/mon-departement/les-hauts-de-seine/missions-et-actions/colleges-et-education/carte-scolaire',
    collegeMap: 'https://experience.arcgis.com/experience/7d810cf362f44b0ab5d41f7158b4eda9',
    collegeData: 'https://opendata.hauts-de-seine.fr/explore/dataset/fr-229200506-carte-scolaire-colleges-publics-secteurs/download/?format=geojson&timezone=Europe%2FParis&lang=fr',
    collegeDataFallback: 'https://opendata.hauts-de-seine.fr/api/explore/v2.1/catalog/datasets/fr-229200506-carte-scolaire-colleges-publics-secteurs/exports/geojson?lang=fr&timezone=Europe%2FParis',
    depp: 'https://www.education.gouv.fr/depp/les-indicateurs-de-resultats-des-colleges-et-des-lycees-377729'
  };

  const state = {
    map: null,
    schools: [],
    sectors: null,
    collegeSectors: null,
    isoEntries: [],
    selectedStation: 'all',
    control: null,
    stationSelect: null,
    collegeLayer: null,
    collegeVisible: false
  };

  function normalize(value) {
    return String(value || '')
      .normalize('NFD').replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[’']/g, ' ')
      .replace(/[-–—]/g, ' ')
      .replace(/\bsaint\b/g, 'st')
      .replace(/[^a-z0-9]+/g, ' ')
      .trim().replace(/\s+/g, ' ');
  }

  function sameParityRange(number, min, max) {
    if (!Number.isFinite(number)) return false;
    if (number < min || (max !== null && number > max)) return false;
    if (max !== null && min % 2 === max % 2) return number % 2 === min % 2;
    return true;
  }

  function rule(school, streets, ranges) {
    return { school, streets: streets.map(normalize), ranges: ranges || [] };
  }

  const BLR = {
    elementaire: [
      rule('École La Faïencerie — élémentaire', [
        'Allée Lafayette','Avenue Aristide Briand','Avenue de Bellevue','Avenue des Vergers','Avenue du Panorama','Avenue de Mirebeau','Passage Alixia','Rue Caroline','Rue Charles Péguy','Rue de la Bièvre','Rue de Plaisance','Rue des Peupliers','Rue du 25 Août 1944','Rue du Clos Saint Cyr','Rue du Maréchal Lyautey','Rue du Port Galand','Rue du Président Roosevelt','Rue Jean Mermoz','Rue Jean Roger Thorelle','Rue Léon Bloy','Rue Massenet','Rue Oger','Rue Paul Doumer','Rue Pertuizot','Rue Varengue','Rue Violette','Square JP Brissot','Square William Wilberforce','Villa Jeanne d Arc','Villa Maurice'
      ], [
        { street: normalize('Avenue du Général Leclerc'), min: 1, max: 75 },
        { street: normalize('Avenue du Général Leclerc'), min: 58, max: 82 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 49, max: 69 }
      ]),
      rule('École élémentaire Pierre-Loti', [
        'Allée Thaddy','Avenue de Montrouge','Passage Oudin','Place de la Gare','Rue Armand Millet','Rue Arnoux','Rue Auboin','Rue Cécile Vallet','Rue de Dîneur','Rue de Fontenay','Rue de la Bergerie','Rue de la Sarrazine','Rue des Bas-Coquarts','Rue des Blagis','Rue des Plantes','Rue des Rosiers','Rue du 8 mai 1945','Rue du Colonel Candelot','Rue du Lycée Lakanal','Rue Elie Le Galais','Rue Ferdinand Jamin','Rue Georges Bizet','Rue Georges Lafenestre','Rue Jacques Margottin','Rue Jean Bastatt','Rue Jeanne','Rue Paul Henri Thilloy','Rue Pierre Loti','Rue Van Gennep','Rue Yvonne','Square Jean-Baptiste Colbert'
      ], [
        { street: normalize('Avenue du Général Leclerc'), min: 22, max: 56 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 1, max: 45 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 2, max: 68 }
      ]),
      rule('École élémentaire République', [
        'Avenue des Cottages','Avenue du Château','Avenue du Petit Chambord','Avenue Galois','Avenue Victor Hugo','Boulevard Carnot','Place Condorcet','Rue Alfred Nomblot','Rue André Theuriet','Rue Auguste Demmler','Rue Bobière de Vallière','Rue Brun','Rue Carrière Marlé','Rue du Châteaufort','Rue de La Fontaine Grelot','Rue de la Villa Flamande','Rue de Lisieux','Rue du Clos Saint Jacques','Rue François Villon','Rue Henri IV','Rue Hoffman','Rue Laurin','Rue le Bouvier','Rue Pasteur','Rue Pierre Langlade','Rue René Roeckel','Square Evariste Galois','Allée Françoise Dolto'
      ], [
        { street: normalize('Avenue de la République'), min: 16, max: 38 },
        { street: normalize('Avenue de la République'), min: 25, max: 39 },
        { street: normalize('Avenue du Général Leclerc'), min: 84, max: null, parity: 0 },
        { street: normalize('Avenue du Général Leclerc'), min: 75, max: null, parity: 1 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 70, max: 118 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 71, max: 99 }
      ])
    ],
    maternelle: [
      rule('École La Faïencerie — maternelle', [
        'Avenue Aristide Briand','Avenue de Bellevue','Avenue Mirebeau','Avenue du Panorama','Avenue des Vergers','Passage Alixia','Place de la Gare','Rue Caroline','Rue Charles Péguy','Rue du Clos Saint Cyr','Rue de la Bièvre','Rue de Plaisance','Rue des Peupliers','Rue du 25 Août','Rue du 8 Mai 1945','Rue Jacques Margottin','Rue Jean Mermoz','Rue Jean Roger Thorelle','Rue Léon Bloy','Rue du Maréchal Lyautey','Rue Massenet','Rue du Président Roosevelt','Rue Oger','Rue Paul Doumer','Rue Pertuizot','Rue Varengue','Rue Violette','Square Jean-Baptiste Colbert'
      ], [
        { street: normalize('Avenue du Général Leclerc'), min: 1, max: 61 },
        { street: normalize('Avenue du Général Leclerc'), min: 18, max: 56 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 1, max: 69 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 50, max: 68 },
        { street: normalize('Rue de Dîneur'), min: 1, max: 9 },
        { street: normalize('Rue de Dîneur'), min: 2, max: 6 },
        { street: normalize('Rue Elie Le Galais'), min: 2, max: 4 },
        { street: normalize('Rue Elie Le Galais'), min: 1, max: 17 }
      ]),
      rule('École maternelle des Bas-Coquarts', [
        'Allée Albert Camus','Allée Lafayette','Allée Thaddy','Avenue de Montrouge','Rue Armand Millet','Rue Arnold Van Gennep','Rue Arnoux','Rue Auboin','Rue des Bas-Coquarts','Rue des Blagis','Rue des Bruyères','Rue Cécile Vallet','Rue du Colonel Candelot','Rue de la Faïencerie','Rue Ferdinand Jamin','Rue de Fontenay','Rue Georges Bizet','Rue Georges Lafenestre','Rue Jeanne','Rue Jean Bastart','Rue de la Bergerie','Rue Paul-Henry Thilloy','Rue Pierre Loti','Rue des Plantes','Rue du Pré Hilduin','Rue de la Sarrazine','Rue des Rosiers','Rue Yvonne'
      ], [
        { street: normalize('Avenue du Général Leclerc'), min: 2, max: 16 },
        { street: normalize('Boulevard du Maréchal Joffre'), min: 2, max: 48 },
        { street: normalize('Rue de Dîneur'), min: 8, max: 28 },
        { street: normalize('Rue de Dîneur'), min: 11, max: 31 },
        { street: normalize('Rue Elie Le Galais'), min: 6, max: 16 },
        { street: normalize('Rue Elie Le Galais'), min: 9, max: 19 }
      ])
    ]
  };

  function lookupBlr(level, street, number) {
    const normalizedStreet = normalize(street);
    const n = Number.parseInt(number, 10);
    const rules = BLR[level] || [];
    const exact = [];
    let rangedStreetSeen = false;
    rules.forEach((entry) => {
      if (entry.streets.includes(normalizedStreet)) exact.push(entry.school);
      entry.ranges.forEach((range) => {
        if (range.street !== normalizedStreet) return;
        rangedStreetSeen = true;
        const parityOk = range.parity === undefined || !Number.isFinite(n) || n % 2 === range.parity;
        if (parityOk && sameParityRange(n, range.min, range.max)) exact.push(entry.school);
      });
    });
    const unique = Array.from(new Set(exact));
    if (unique.length === 1) return { status: 'match', school: unique[0], source: SOURCES.blr };
    if (unique.length > 1) return { status: 'ambiguous', schools: unique, source: SOURCES.blr };
    if (rangedStreetSeen && !Number.isFinite(n)) return { status: 'number-required', source: SOURCES.blr };
    return { status: 'not-found', source: SOURCES.blr };
  }

  function pointInRing(point, ring) {
    const x = point[0], y = point[1];
    let inside = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const xi = ring[i][0], yi = ring[i][1];
      const xj = ring[j][0], yj = ring[j][1];
      const intersects = ((yi > y) !== (yj > y)) &&
        (x < (xj - xi) * (y - yi) / ((yj - yi) || Number.EPSILON) + xi);
      if (intersects) inside = !inside;
    }
    return inside;
  }

  function pointInPolygon(point, coordinates) {
    if (!coordinates || !coordinates.length || !pointInRing(point, coordinates[0])) return false;
    for (let i = 1; i < coordinates.length; i += 1) {
      if (pointInRing(point, coordinates[i])) return false;
    }
    return true;
  }

  function pointInGeometry(point, geometry) {
    if (!geometry) return false;
    if (geometry.type === 'Polygon') return pointInPolygon(point, geometry.coordinates);
    if (geometry.type === 'MultiPolygon') return geometry.coordinates.some((poly) => pointInPolygon(point, poly));
    return false;
  }

  function getProperty(properties, candidates) {
    const entries = Object.entries(properties || {});
    for (const candidate of candidates) {
      const target = normalize(candidate).replace(/ /g, '');
      const hit = entries.find(([key]) => normalize(key).replace(/ /g, '').includes(target));
      if (hit && hit[1] !== null && hit[1] !== '') return String(hit[1]);
    }
    return '';
  }

  function collegeAt(point, geojson) {
    const feature = (geojson && geojson.features || []).find((item) => pointInGeometry(point, item.geometry));
    if (!feature) return null;
    const p = feature.properties || {};
    return {
      name: getProperty(p, ['nom college','college','etablissement','nom']) || 'Collège de secteur indiqué par la couche officielle',
      commune: getProperty(p, ['commune','ville']),
      properties: p
    };
  }

  function qualityModel(properties) {
    const p = properties || {};
    const m = p.metrics || {};
    const level = normalize(p.level);
    if (!Object.keys(m).length) {
      return {
        title: 'Repères qualitatifs',
        official: false,
        note: 'Non noté : aucun résultat standardisé officiel n’est publié ici pour cet établissement.',
        items: [],
        context: p.justification || p.assessment || ''
      };
    }
    const items = [];
    if (level.includes('college')) {
      if (m.dnb_success_pct != null) items.push({ label: 'Réussite au brevet', value: m.dnb_success_pct, max: 100, suffix: '%' });
      if (m.written_score_20 != null) items.push({ label: 'Écrit moyen', value: m.written_score_20, max: 20, suffix: '/20' });
      if (m.access_6e_3e_pct != null) items.push({ label: 'Accès 6e → 3e', value: m.access_6e_3e_pct, max: 100, suffix: '%' });
      if (m.value_added_success_points != null) items.push({ label: 'Valeur ajoutée réussite', value: m.value_added_success_points, delta: true, suffix: ' pt' });
      if (m.value_added_written_points != null) items.push({ label: 'Valeur ajoutée écrit', value: m.value_added_written_points, delta: true, suffix: ' pt' });
    } else if (level.includes('lycee')) {
      if (m.bac_success_pct != null) items.push({ label: 'Réussite au bac', value: m.bac_success_pct, max: 100, suffix: '%' });
      if (m.access_2de_bac_pct != null) items.push({ label: 'Accès 2de → bac', value: m.access_2de_bac_pct, max: 100, suffix: '%' });
      if (m.mentions_pct != null) items.push({ label: 'Mentions', value: m.mentions_pct, max: 100, suffix: '%' });
      if (m.value_added_access_points != null) items.push({ label: 'Valeur ajoutée accès', value: m.value_added_access_points, delta: true, suffix: ' pt' });
      if (m.value_added_mentions_points != null) items.push({ label: 'Valeur ajoutée mentions', value: m.value_added_mentions_points, delta: true, suffix: ' pt' });
    }
    return {
      title: `Indicateurs officiels ${m.year || ''}`.trim(),
      official: true,
      note: 'Profil multidimensionnel : pas de note globale opaque. Les résultats bruts et la valeur ajoutée doivent être lus ensemble.',
      items,
      context: p.justification || ''
    };
  }

  function escapeHtml(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (char) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[char]);
  }

  function qualityHtml(properties) {
    const model = qualityModel(properties);
    const rows = model.items.map((item) => {
      const sign = item.delta && Number(item.value) > 0 ? '+' : '';
      const display = `${sign}${item.value}${item.suffix || ''}`;
      if (item.delta) {
        const cls = Number(item.value) > 0 ? 'positive' : Number(item.value) < 0 ? 'negative' : 'neutral';
        return `<div class="csv4-metric"><span>${escapeHtml(item.label)}</span><strong class="csv4-delta ${cls}">${escapeHtml(display)}</strong></div>`;
      }
      const pct = Math.max(0, Math.min(100, Number(item.value) / Number(item.max || 100) * 100));
      return `<div class="csv4-metric csv4-metric-bar"><div><span>${escapeHtml(item.label)}</span><strong>${escapeHtml(display)}</strong></div><div class="csv4-bar"><i style="width:${pct.toFixed(1)}%"></i></div></div>`;
    }).join('');
    return `<section class="csv4-quality" data-csv4-quality="true">
      <header><span>${model.official ? 'Données officielles' : 'Évaluation prudente'}</span><strong>${escapeHtml(model.title)}</strong></header>
      ${rows}
      <p>${escapeHtml(model.note)}</p>
      ${model.context ? `<small>${escapeHtml(model.context)}</small>` : ''}
      ${model.official ? `<a href="${SOURCES.depp}" target="_blank" rel="noopener">Méthode DEPP ↗</a>` : ''}
    </section>`;
  }

  function isoMeta(feature) {
    const p = feature && feature.properties || {};
    const station = p.station_id || p.station_name || p.station || p.name;
    const band = String(p.band || p.range || p.value || '');
    if (!station || (!band.includes('10') && !band.includes('15') && Number(band) !== 600 && Number(band) !== 900)) return null;
    const range = band === '0-10' || Number(band) === 600 || Number(band) === 10 ? 10 : 15;
    return { stationId: normalize(p.station_id || station), stationName: String(p.station_name || station), range };
  }

  function applyStationFilter() {
    state.isoEntries.forEach((entry) => {
      if (!entry.parent || !entry.layer) return;
      const wanted = state.selectedStation === 'all' || entry.meta.stationId === state.selectedStation;
      const present = entry.parent.hasLayer(entry.layer);
      if (wanted && !present) entry.parent.addLayer(entry.layer);
      if (!wanted && present) entry.parent.removeLayer(entry.layer);
    });
    reorderIsochrones();
  }

  function reorderIsochrones() {
    root.setTimeout(() => {
      state.isoEntries.filter((entry) => entry.meta.range === 15).forEach((entry) => {
        if (entry.parent && entry.parent.hasLayer(entry.layer) && entry.layer.bringToFront) entry.layer.bringToFront();
      });
      state.isoEntries.filter((entry) => entry.meta.range === 10).forEach((entry) => {
        if (entry.parent && entry.parent.hasLayer(entry.layer) && entry.layer.bringToFront) entry.layer.bringToFront();
      });
    }, 0);
  }

  function updateStationSelect() {
    if (!state.stationSelect) return;
    const stations = new Map();
    state.isoEntries.forEach((entry) => stations.set(entry.meta.stationId, entry.meta.stationName));
    const current = state.stationSelect.value || 'all';
    state.stationSelect.innerHTML = '<option value="all">Toutes les gares</option>' +
      Array.from(stations.entries()).sort((a, b) => a[1].localeCompare(b[1], 'fr'))
        .map(([id, name]) => `<option value="${escapeHtml(id)}">${escapeHtml(name)}</option>`).join('');
    state.stationSelect.value = stations.has(current) || current === 'all' ? current : 'all';
  }

  function patchFetch() {
    if (!root.fetch || root.fetch.__csv4Patched) return;
    const nativeFetch = root.fetch.bind(root);
    const wrapped = function () {
      const args = arguments;
      const url = String(args[0] && args[0].url || args[0] || '');
      return nativeFetch.apply(null, args).then((response) => {
        if (/schools\.(geojson|json)/i.test(url)) {
          response.clone().json().then((data) => { state.schools = data.features || []; }).catch(() => {});
        }
        if (/sectors\.(geojson|json)/i.test(url)) {
          response.clone().json().then((data) => { state.sectors = data; }).catch(() => {});
        }
        return response;
      });
    };
    wrapped.__csv4Patched = true;
    wrapped.__csv4Native = nativeFetch;
    root.fetch = wrapped;
  }

  function patchLeaflet() {
    const L = root.L;
    if (!L || L.__csv4Patched) return false;
    L.__csv4Patched = true;

    const nativeMap = L.map;
    L.map = function () {
      const map = nativeMap.apply(this, arguments);
      state.map = map;
      map.on('overlayadd layeradd', reorderIsochrones);
      root.setTimeout(installControl, 0);
      return map;
    };

    const nativeGeoJSON = L.geoJSON;
    L.geoJSON = function (data) {
      const layer = nativeGeoJSON.apply(this, arguments);
      const feature = data && data.type === 'Feature' ? data : data && data.features && data.features.length === 1 ? data.features[0] : null;
      const meta = isoMeta(feature);
      if (meta) layer.__csv4IsoMeta = meta;
      return layer;
    };

    const nativeAddLayer = L.LayerGroup.prototype.addLayer;
    L.LayerGroup.prototype.addLayer = function (layer) {
      const result = nativeAddLayer.call(this, layer);
      if (layer && layer.__csv4IsoMeta && !state.isoEntries.some((entry) => entry.layer === layer)) {
        state.isoEntries.push({ layer, parent: this, meta: layer.__csv4IsoMeta });
        updateStationSelect();
        applyStationFilter();
      }
      return result;
    };
    return true;
  }

  function sourceLinksHtml(city) {
    const key = normalize(city);
    const local = key.includes('antony') ? SOURCES.antony : key.includes('bourg') ? SOURCES.blr : key.includes('sceaux') ? SOURCES.sceaux : null;
    return `<div class="csv4-source-links">
      ${local ? `<a href="${local}" target="_blank" rel="noopener">Source officielle communale ↗</a>` : ''}
      <a href="${SOURCES.collegeMap}" target="_blank" rel="noopener">Carte officielle des collèges ↗</a>
    </div>`;
  }

  async function fetchCollegeSectors() {
    if (state.collegeSectors) return state.collegeSectors;
    let lastError = null;
    for (const url of [SOURCES.collegeData, SOURCES.collegeDataFallback]) {
      try {
        const response = await root.fetch(url, { cache: 'no-store' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        if (!data || !Array.isArray(data.features)) throw new Error('GeoJSON invalide');
        state.collegeSectors = data;
        return data;
      } catch (error) {
        lastError = error;
      }
    }
    throw lastError || new Error('Couche indisponible');
  }

  function localSectorAt(point, level) {
    const feature = (state.sectors && state.sectors.features || []).find((item) => {
      const p = item.properties || {};
      const featureLevel = normalize(p.level || p.type || '');
      return (!featureLevel || featureLevel.includes(normalize(level))) && pointInGeometry(point, item.geometry);
    });
    if (!feature) return null;
    const p = feature.properties || {};
    return {
      school: p.school || p.school_name || p.etablissement || p.name || p.sector || 'Secteur local',
      official: normalize(p.source_status || p.status).includes('officiel') || /sceaux\.fr|ville-antony\.fr|bourg-la-reine/i.test(p.official_url || p.source_url || ''),
      source: p.official_url || p.source_url || ''
    };
  }

  function renderPrimaryResult(city, addressProps, level, point) {
    const cityKey = normalize(city);
    if (cityKey.includes('bourg la reine')) {
      const result = lookupBlr(level, addressProps.street || addressProps.name, addressProps.housenumber);
      if (result.status === 'match') return `<div class="csv4-result ok"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><strong>${escapeHtml(result.school)}</strong><small>Correspondance rue/numéro selon la carte officielle 2026.</small></div>`;
      if (result.status === 'number-required') return `<div class="csv4-result warn"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><span>Numéro de voie nécessaire pour départager le secteur.</span></div>`;
      if (result.status === 'ambiguous') return `<div class="csv4-result warn"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><span>${escapeHtml(result.schools.join(' / '))} — vérifier le numéro et la parité.</span></div>`;
      return `<div class="csv4-result warn"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><span>Voie non reconnue dans la carte officielle intégrée. Vérification municipale requise.</span></div>`;
    }
    const local = localSectorAt(point, level);
    if (local && local.official) return `<div class="csv4-result ok"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><strong>${escapeHtml(local.school)}</strong><small>Polygone marqué comme officiel dans sectors.geojson.</small></div>`;
    if (local) return `<div class="csv4-result warn"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><strong>${escapeHtml(local.school)}</strong><small>Résultat de la couche locale non certifiée : confirmer sur la carte officielle.</small></div>`;
    if (cityKey.includes('antony')) return `<div class="csv4-result info"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><span>Utiliser le moteur officiel de la Ville d’Antony (lien ci-dessous) : la commune ne publie pas ici de GeoJSON réutilisable.</span></div>`;
    if (cityKey.includes('sceaux')) return `<div class="csv4-result info"><b>${level === 'maternelle' ? 'Maternelle' : 'Élémentaire'}</b><span>Consulter le plan officiel de Sceaux (PDF) : absence de polygones officiels réutilisables dans cette version.</span></div>`;
    return `<div class="csv4-result info"><b>${level}</b><span>Commune hors du périmètre documenté.</span></div>`;
  }

  async function analyzeAddress(form) {
    const input = form.querySelector('input');
    const output = form.querySelector('.csv4-address-output');
    const query = input.value.trim();
    if (!query) return;
    output.innerHTML = '<p class="csv4-loading">Recherche de l’adresse…</p>';
    try {
      const url = `https://api-adresse.data.gouv.fr/search/?limit=1&q=${encodeURIComponent(query)}`;
      const response = await root.fetch(url);
      const data = await response.json();
      const feature = data.features && data.features[0];
      if (!feature) throw new Error('Adresse introuvable');
      const props = feature.properties || {};
      const point = feature.geometry.coordinates;
      const city = props.city || props.context || '';
      const maternal = renderPrimaryResult(city, props, 'maternelle', point);
      const elementary = renderPrimaryResult(city, props, 'elementaire', point);
      let collegeHtml = '<div class="csv4-result info"><b>Collège</b><span>Chargement de la couche départementale officielle…</span></div>';
      output.innerHTML = `<p class="csv4-found"><b>Adresse retenue</b>${escapeHtml(props.label || query)}</p>${maternal}${elementary}${collegeHtml}${sourceLinksHtml(city)}<p class="csv4-legal">Résultats indicatifs : l’affectation administrative et la délibération compétente font foi.</p>`;
      try {
        const collegeData = await fetchCollegeSectors();
        const college = collegeAt(point, collegeData);
        collegeHtml = college
          ? `<div class="csv4-result ok"><b>Collège public</b><strong>${escapeHtml(college.name)}</strong><small>Point inclus dans la couche Open Data du Département.</small></div>`
          : '<div class="csv4-result warn"><b>Collège public</b><span>Aucun polygone trouvé : ouvrir la carte officielle et vérifier la délibération.</span></div>';
      } catch (error) {
        collegeHtml = '<div class="csv4-result warn"><b>Collège public</b><span>Couche officielle indisponible. Utiliser la carte départementale.</span></div>';
      }
      output.innerHTML = `<p class="csv4-found"><b>Adresse retenue</b>${escapeHtml(props.label || query)}</p>${maternal}${elementary}${collegeHtml}${sourceLinksHtml(city)}<p class="csv4-legal">Résultats indicatifs : l’affectation administrative et la délibération compétente font foi.</p>`;
      if (state.map) {
        state.map.setView([point[1], point[0]], Math.max(state.map.getZoom(), 15));
      }
    } catch (error) {
      output.innerHTML = `<div class="csv4-result warn"><b>Recherche impossible</b><span>${escapeHtml(error.message || error)}</span></div>`;
    }
  }

  async function toggleCollegeLayer(checked) {
    state.collegeVisible = checked;
    if (!state.map || !root.L) return;
    if (!checked) {
      if (state.collegeLayer && state.map.hasLayer(state.collegeLayer)) state.map.removeLayer(state.collegeLayer);
      return;
    }
    try {
      const data = await fetchCollegeSectors();
      if (!state.collegeLayer) {
        state.collegeLayer = root.L.geoJSON(data, {
          style: { color: '#7251b5', weight: 1.5, fillColor: '#a78bfa', fillOpacity: 0.08 },
          onEachFeature: (feature, layer) => {
            const result = collegeAt(feature.geometry.type === 'Point' ? feature.geometry.coordinates : [0, 0], { features: [feature] });
            const p = feature.properties || {};
            const name = result && result.name || getProperty(p, ['nom college','college','etablissement','nom']) || 'Secteur de collège';
            layer.bindPopup(`<strong>${escapeHtml(name)}</strong><br><small>Couche officielle des Hauts-de-Seine — résultat indicatif.</small>`);
          }
        });
      }
      state.collegeLayer.addTo(state.map);
    } catch (error) {
      const box = root.document && root.document.querySelector('.csv4-address-output');
      if (box) box.insertAdjacentHTML('beforeend', '<div class="csv4-result warn"><span>La couche des collèges n’a pas pu être chargée. Utilisez le lien officiel.</span></div>');
    }
  }

  function installControl() {
    if (!root.document || !root.L || !state.map || state.control) return;
    const Control = root.L.Control.extend({
      options: { position: 'topright' },
      onAdd: function () {
        const container = root.L.DomUtil.create('section', 'leaflet-control csv4-control');
        container.innerHTML = `<details open>
          <summary>Gare et secteurs officiels</summary>
          <div class="csv4-block">
            <label for="csv4-station">Isochrones affichés</label>
            <select id="csv4-station"><option value="all">Toutes les gares</option></select>
            <small>Le vert 0–10 min reste toujours au-dessus du jaune 10–15 min.</small>
          </div>
          <form class="csv4-address-form">
            <label for="csv4-address">Écoles de secteur pour une adresse</label>
            <div><input id="csv4-address" type="search" autocomplete="street-address" placeholder="12 rue…, commune" required><button type="submit">Vérifier</button></div>
            <label class="csv4-check"><input type="checkbox" class="csv4-college-toggle"> Afficher les secteurs de collèges officiels</label>
            <output class="csv4-address-output"></output>
          </form>
        </details>`;
        root.L.DomEvent.disableClickPropagation(container);
        root.L.DomEvent.disableScrollPropagation(container);
        state.stationSelect = container.querySelector('#csv4-station');
        state.stationSelect.addEventListener('change', (event) => {
          state.selectedStation = event.target.value;
          applyStationFilter();
        });
        container.querySelector('form').addEventListener('submit', (event) => {
          event.preventDefault(); analyzeAddress(event.currentTarget);
        });
        container.querySelector('.csv4-college-toggle').addEventListener('change', (event) => toggleCollegeLayer(event.target.checked));
        updateStationSelect();
        return container;
      }
    });
    state.control = new Control();
    state.control.addTo(state.map);
  }

  function findSchoolFromText(text) {
    const haystack = normalize(text);
    return state.schools.find((feature) => {
      const name = normalize(feature.properties && feature.properties.name);
      return name && haystack.includes(name);
    });
  }

  function enhancePopups() {
    if (!root.document || !root.MutationObserver) return;
    const observer = new root.MutationObserver(() => {
      root.document.querySelectorAll('.leaflet-popup-content').forEach((popup) => {
        if (popup.querySelector('[data-csv4-quality]')) return;
        const school = findSchoolFromText(popup.textContent);
        if (school) popup.insertAdjacentHTML('beforeend', qualityHtml(school.properties));
      });
    });
    observer.observe(root.document.documentElement, { childList: true, subtree: true });
  }

  function start() {
    if (!root.document) return;
    patchFetch();
    if (!patchLeaflet()) {
      const timer = root.setInterval(() => {
        if (patchLeaflet()) root.clearInterval(timer);
      }, 50);
      root.setTimeout(() => root.clearInterval(timer), 10000);
    }
    enhancePopups();
  }

  start();

  return {
    version: '4.0.0',
    sources: SOURCES,
    normalize,
    lookupBlr,
    pointInGeometry,
    collegeAt,
    qualityModel,
    qualityHtml,
    _state: state
  };
});
