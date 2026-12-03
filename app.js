/* Carte scolaire Sud 92 — V1 fiable : aucune affectation sans polygone officiel. */
'use strict';

const state = {
  map:null, schools:null, stations:null, sources:[], sourceById:{},
  layerGroups:{}, sectorFeatures:{maternelle:[],elementaire:[],college:[],lycee:[]},
  isochrones:{10:[],15:[]}, addressMarkers:[], orsKey:'',
};

const COLORS={
  public_maternelle:'#2f8f5b',public_elementaire:'#137c78',public_college:'#315e9b',public_lycee:'#173a5e',
  private_maternelle:'#9b6fc4',private_elementaire:'#8750ad',private_college:'#6d3f99',private_lycee:'#542b80',
  stations:'#173a5e',iso10:'#43a047',iso15:'#e0b321',sector_maternelle:'#39a96b',sector_elementaire:'#1696a7',sector_college:'#5b61a8',sector_lycee:'#b64b45',favorable:'#e46f61'
};
const LABELS={
  stations:'Gares RER B',iso10:'Isochrones ≤ 10 min',iso15:'Isochrones 10–15 min',
  public_maternelle:'Public · maternelles',public_elementaire:'Public · élémentaires',public_college:'Public · collèges',public_lycee:'Public · lycées',
  private_maternelle:'Privé · maternelles',private_elementaire:'Privé · élémentaires',private_college:'Privé · collèges',private_lycee:'Privé · lycées',
  sector_maternelle:'Secteurs officiels · maternelles',sector_elementaire:'Secteurs officiels · élémentaires',sector_college:'Secteurs officiels · collèges',sector_lycee:'Secteurs officiels · lycées',
  favorable:'Intersections favorables vérifiées'
};
const GROUPS=[
  ['Transports',['stations','iso10','iso15']],
  ['Établissements publics',['public_maternelle','public_elementaire','public_college','public_lycee']],
  ['Établissements privés',['private_maternelle','private_elementaire','private_college','private_lycee']],
  ['Sectorisation publique',['sector_maternelle','sector_elementaire','sector_college','sector_lycee','favorable']]
];

const esc=v=>String(v??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const fmt=v=>v===null||v===undefined||v===''?'Non disponible':esc(v);
const pct=v=>v===null||v===undefined?'Non disponible':`${esc(v)} %`;
const signed=v=>v===null||v===undefined?'Non disponible':`${v>0?'+':''}${esc(v)} pt${Math.abs(v)===1?'':'s'}`;

async function loadJSON(url){const r=await fetch(url);if(!r.ok)throw new Error(`${url}: HTTP ${r.status}`);return r.json();}

async function init(){
  const status=document.getElementById('globalStatus');
  if(typeof L==='undefined'){status.className='status error';status.textContent='Leaflet n’a pas pu être chargé. Vérifiez la connexion Internet.';return;}
  try{
    const [schools,stations,sources,sectors]=await Promise.all([
      loadJSON('data/schools.geojson'),loadJSON('data/stations.geojson'),loadJSON('data/sources.json'),loadJSON('data/sectors.geojson')
    ]);
    state.schools=schools;state.stations=stations;state.sources=sources;state.sourceById=Object.fromEntries(sources.map(s=>[s.id,s]));
    createMap();createLayerControls();renderSchools();renderStations();renderSources();bindUI();
    if(sectors.features?.length) ingestSectorGeoJSON(sectors,'Empaqueté',true);
    restoreIsochrones();
    status.className='status ok';status.textContent=`V1 chargée · ${schools.features.length} points scolaires · affectations prudentes`;
    loadOfficialCollegeSectors();
  }catch(e){console.error(e);status.className='status error';status.textContent='Erreur de chargement des données locales : '+e.message;}
}

function createMap(){
  state.map=L.map('map',{zoomControl:true,minZoom:11,maxZoom:19}).setView([48.7758,2.3020],13);
  L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; contributeurs OpenStreetMap'}).addTo(state.map);
  Object.keys(LABELS).forEach(k=>state.layerGroups[k]=L.layerGroup());
  ['stations','public_maternelle','public_elementaire','public_college','public_lycee','private_maternelle','private_elementaire','private_college','private_lycee'].forEach(k=>state.layerGroups[k].addTo(state.map));
  setTimeout(()=>state.map.invalidateSize(),100);
}

function createLayerControls(){
  const host=document.getElementById('layerControls');
  GROUPS.forEach(([title,keys])=>{
    const box=document.createElement('div');box.className='layergroup';
    box.innerHTML=`<h3>${esc(title)}</h3>`;
    keys.forEach(key=>{
      const row=document.createElement('label');row.className='layeritem';
      const checked=state.map.hasLayer(state.layerGroups[key]);
      row.innerHTML=`<input type="checkbox" data-layer="${key}" ${checked?'checked':''}><span class="swatch" style="background:${COLORS[key]}"></span><span>${esc(LABELS[key])}</span>`;
      box.appendChild(row);
    });host.appendChild(box);
  });
  host.addEventListener('change',e=>{const key=e.target.dataset.layer;if(!key)return;e.target.checked?state.layerGroups[key].addTo(state.map):state.map.removeLayer(state.layerGroups[key]);});
}

function levelLetter(level,sector){if(sector==='private')return 'P';return ({maternelle:'M',elementaire:'E',college:'C',lycee:'L'})[level]||'•';}
function schoolLayerKey(p){return `${p.sector}_${p.level}`;}
function schoolIcon(p){const key=schoolLayerKey(p);return L.divIcon({className:'',html:`<div class="school-icon" style="background:${COLORS[key]}">${levelLetter(p.level,p.sector)}</div>`,iconSize:[26,26],iconAnchor:[13,13]});}
function sourceLinks(ids=[]){return ids.map(id=>state.sourceById[id]).filter(Boolean).map(s=>`<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.publisher)}</a>`).join(' · ')||'Source non renseignée';}
function metricsHTML(p){const m=p.metrics||{};if(!Object.keys(m).length)return '<p><em>Aucun palmarès primaire officiel comparable.</em></p>';
  if(p.level==='college')return `<div class="metrics"><strong>IVAC ${fmt(m.year)}</strong><br>DNB : ${pct(m.dnb_success_pct)} · écrit : ${fmt(m.written_score_20)}/20<br>VA réussite : ${signed(m.value_added_success_points)} · VA écrit : ${signed(m.value_added_written_points)}<br>Mentions : ${pct(m.mentions_pct)} · accès 6e–3e : ${pct(m.access_6e_3e_pct)}</div>`;
  if(p.level==='lycee')return `<div class="metrics"><strong>IVAL ${fmt(m.year)}</strong><br>Bac : ${pct(m.bac_success_pct)} · mentions : ${pct(m.mentions_pct)}<br>Accès 2de–bac : ${pct(m.access_2de_bac_pct)} (VA ${signed(m.value_added_access_points)})<br>VA mentions : ${signed(m.value_added_mentions_points)}</div>`;
  return '';
}
function schoolPopup(p){return `<div class="popup"><h3>${esc(p.name)}</h3><span class="badge ${p.sector==='private'?'private':'good'}">${esc(p.sector)} · ${esc(p.level)}</span><p>${esc(p.address)} — ${esc(p.commune)}</p>${metricsHTML(p)}<p><strong>Appréciation :</strong> ${fmt(p.assessment)}</p><p>${fmt(p.justification)}</p>${p.status?`<p><strong>Statut :</strong> ${esc(p.status)}</p>`:''}${p.admission?`<p><strong>Admission :</strong> ${esc(p.admission)}</p>`:''}${p.fees?`<p><strong>Frais :</strong> ${esc(p.fees)}</p>`:''}<p class="small"><strong>Position :</strong> ${fmt(p.coord_note)}<br><strong>Sources :</strong> ${sourceLinks(p.source_ids)}</p></div>`;}
function renderSchools(){state.schools.features.forEach(f=>{const p=f.properties,key=schoolLayerKey(p);if(!state.layerGroups[key])return;L.marker([f.geometry.coordinates[1],f.geometry.coordinates[0]],{icon:schoolIcon(p),title:p.name}).bindPopup(schoolPopup(p),{maxWidth:340}).addTo(state.layerGroups[key]);});}
function renderStations(){state.stations.features.forEach(f=>{const p=f.properties;L.marker([f.geometry.coordinates[1],f.geometry.coordinates[0]],{icon:L.divIcon({className:'',html:'<div class="station-icon">RER</div>',iconSize:[29,29],iconAnchor:[14,14]}),title:p.name}).bindPopup(`<div class="popup"><h3>${esc(p.name)}</h3><p>${esc(p.line)} · ${esc(p.entrance)}</p><p class="small">Source : ${sourceLinks(p.source_ids)}</p></div>`).addTo(state.layerGroups.stations);});}

function renderSources(){const host=document.getElementById('sourceList');host.innerHTML=state.sources.map(s=>`<div class="sourceitem"><a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a><div class="meta">${esc(s.publisher)} · ${esc(s.year)} · consulté le ${esc(s.consulted)}<br>${esc(s.reliability)}</div></div>`).join('');}

function bindUI(){
  document.querySelectorAll('.tab').forEach(btn=>btn.addEventListener('click',()=>{document.querySelectorAll('.tab,.tabpane').forEach(x=>x.classList.remove('active'));btn.classList.add('active');document.getElementById('tab-'+btn.dataset.tab).classList.add('active');}));
  document.getElementById('panelToggle').addEventListener('click',()=>{document.getElementById('panel').classList.toggle('open');setTimeout(()=>state.map.invalidateSize(),230);});
  document.getElementById('orsKey').value=sessionStorage.getItem('orsKey')||'';
  document.getElementById('orsKey').addEventListener('input',e=>{state.orsKey=e.target.value.trim();sessionStorage.setItem('orsKey',state.orsKey);});state.orsKey=document.getElementById('orsKey').value.trim();
  document.getElementById('buildIso').addEventListener('click',buildIsochrones);
  document.getElementById('downloadIso').addEventListener('click',downloadIsochrones);
  document.getElementById('sectorFile').addEventListener('change',importSectorFile);
  document.getElementById('buildFavorable').addEventListener('click',buildFavorableZones);
  document.getElementById('analyseForm').addEventListener('submit',async e=>{e.preventDefault();await runSingleAnalysis(document.getElementById('addressA').value);});
  document.getElementById('compareForm').addEventListener('submit',async e=>{e.preventDefault();await runComparison(document.getElementById('compareA').value,document.getElementById('compareB').value);});
}

async function buildIsochrones(){
  const key=document.getElementById('orsKey').value.trim(),btn=document.getElementById('buildIso'),status=document.getElementById('isoStatus');
  if(!key){status.textContent='Clé ORS requise. Aucun cercle approximatif ne sera produit.';return;}
  state.orsKey=key;btn.disabled=true;status.textContent='Calcul ORS en cours…';clearIsochrones();
  const merged={type:'FeatureCollection',features:[],metadata:{provider:'OpenRouteService foot-walking',generated:new Date().toISOString(),ranges_seconds:[600,900]}};
  let ok=0;
  for(const st of state.stations.features){
    try{
      const c=st.geometry.coordinates;
      const r=await fetch('https://api.openrouteservice.org/v2/isochrones/foot-walking',{method:'POST',headers:{Authorization:key,'Content-Type':'application/json'},body:JSON.stringify({locations:[c],range:[600,900],range_type:'time',location_type:'start',attributes:['area','reachfactor']})});
      if(!r.ok)throw new Error(`HTTP ${r.status}`);const g=await r.json();
      g.features.forEach(f=>{f.properties={...(f.properties||{}),station_id:st.properties.id,station_name:st.properties.name,provider:'OpenRouteService',profile:'foot-walking'};merged.features.push(f);drawIsoFeature(f);});ok++;
    }catch(e){console.warn(st.properties.name,e);status.textContent=`Échec pour ${st.properties.name} (${e.message}). ${ok} gare(s) déjà calculée(s).`;}
  }
  if(merged.features.length){localStorage.setItem('schoolMapIsochrones',JSON.stringify(merged));status.textContent=`${ok}/${state.stations.features.length} gares calculées sur le réseau piéton ORS.`;setLayerChecked('iso10',true);setLayerChecked('iso15',true);}
  btn.disabled=false;
}
function isoRange(f) {
  const p = f.properties || {};

  if (p.band === '0-10') return 10;
  if (p.band === '10-15') return 15;

  const seconds = Number(
    p.max_seconds ?? p.value ?? p.range
  );

  if (seconds === 600) return 10;
  if (seconds === 900) return 15;

  return null;
}
function drawIsoFeature(f){const range=isoRange(f),key=range===10?'iso10':'iso15',style=range===10?{color:'#2f8f5b',fillColor:'#43a047',weight:1.5,fillOpacity:.23}:{color:'#c89813',fillColor:'#e0b321',weight:1.3,fillOpacity:.19};L.geoJSON(f,{style,onEachFeature:(x,l)=>l.bindPopup(`<strong>${esc(f.properties.station_name)}</strong><br>Isochrone ${range} min — ORS foot-walking`)}).addTo(state.layerGroups[key]);state.isochrones[range].push(f);}
async function loadLocalIsochrones() {
  try {
    const response = await fetch(
      'data/isochrones-pietons.geojson',
      { cache: 'no-cache' }
    );

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    const geojson = await response.json();

    if (!Array.isArray(geojson.features)) {
      throw new Error('Format GeoJSON invalide');
    }

    let loaded = 0;

    for (const feature of geojson.features) {
      const range = isoRange(feature);

      if (range !== 10 && range !== 15) continue;

      drawIsoFeature(feature);
      loaded++;
    }

    console.log(`${loaded} isochrones V3 chargés`);

  } catch (error) {
    console.error('Erreur chargement isochrones V3 :', error);
  }
}
function clearIsochrones(){['iso10','iso15'].forEach(k=>state.layerGroups[k].clearLayers());state.isochrones={10:[],15:[]};}loadLocalIsochrones();
function restoreIsochrones(){try{const saved=JSON.parse(localStorage.getItem('schoolMapIsochrones'));if(saved?.features?.length){saved.features.forEach(drawIsoFeature);document.getElementById('isoStatus').textContent=`Isochrones ORS restaurés (${saved.metadata?.generated||'date inconnue'}).`;}}catch(e){console.warn(e);}}
function downloadIsochrones(){const features=[...state.isochrones[10],...state.isochrones[15]];if(!features.length){document.getElementById('isoStatus').textContent='Aucun isochrone à exporter.';return;}downloadJSON({type:'FeatureCollection',features},'isochrones-rer-b-ors.geojson');}
function setLayerChecked(key,on){const c=document.querySelector(`[data-layer="${key}"]`);if(c){c.checked=on;on?state.layerGroups[key].addTo(state.map):state.map.removeLayer(state.layerGroups[key]);}}

function isPreferredSector(f){
  const p=f.properties||{},name=String(sectorName(p)).toLowerCase();
  if(p.priority===true||p.preferred===true)return true;
  return ['petit-chambord','clos-saint-marcel','centre','pierre-loti','la faïencerie','faïencerie','république','bas-coquarts','velpeau','la fontaine','andré-pasquier','lakanal','évariste-galois','evariste galois','françois-furet'].some(x=>name.includes(x));
}
function turfIntersect(a,b){try{return turf.intersect(turf.featureCollection([a,b]));}catch(e){console.warn('Intersection',e);return null;}}
function buildFavorableZones(){
  const status=document.getElementById('favorableStatus');
  state.layerGroups.favorable.clearLayers();
  if(typeof turf==='undefined'){status.textContent='Bibliothèque géométrique indisponible : vérifiez la connexion Internet.';return;}
  const mats=state.sectorFeatures.maternelle.filter(isPreferredSector),els=state.sectorFeatures.elementaire.filter(isPreferredSector),cols=state.sectorFeatures.college.filter(isPreferredSector),isos=[...state.isochrones[10],...state.isochrones[15]];
  const missing=[];if(!mats.length)missing.push('maternelle');if(!els.length)missing.push('élémentaire');if(!cols.length)missing.push('collège');if(!isos.length)missing.push('isochrones ORS');
  if(missing.length){status.textContent=`Calcul non effectué — couches manquantes : ${missing.join(', ')}. Aucune zone approximative créée.`;return;}
  let count=0;
  for(const m of mats)for(const e of els){const me=turfIntersect(m,e);if(!me)continue;for(const c of cols){const mec=turfIntersect(me,c);if(!mec)continue;for(const iso of isos){const all=turfIntersect(mec,iso);if(!all)continue;const minutes=isoRange(iso);all.properties={type:'zone_favorable_verifiee',maternelle:sectorName(m.properties),elementaire:sectorName(e.properties),college:sectorName(c.properties),station:iso.properties?.station_name||'RER',minutes};L.geoJSON(all,{style:{color:'#b64b45',weight:2.2,fillColor:'#e46f61',fillOpacity:.28},onEachFeature:(f,l)=>l.bindPopup(`<div class="popup"><h3>Intersection vérifiée</h3><p>${esc(all.properties.maternelle)} · ${esc(all.properties.elementaire)} · ${esc(all.properties.college)}</p><p>${esc(all.properties.station)} — ${minutes} min ORS</p></div>`)}).addTo(state.layerGroups.favorable);count++;}}}
  if(count){setLayerChecked('favorable',true);status.textContent=`${count} intersection(s) réelle(s) calculée(s). Les lycées restent potentiels (Affelnet).`;}else status.textContent='Aucune intersection géométrique commune trouvée avec les secteurs retenus.';
}

async function loadOfficialCollegeSectors(){
  const status=document.getElementById('sectorStatus');
  const slug='fr-229200506-carte-scolaire-colleges-publics-secteurs';
  const urls=[`https://opendata.hauts-de-seine.fr/api/explore/v2.1/catalog/datasets/${slug}/exports/geojson?lang=fr&timezone=Europe%2FParis`,`https://opendata.hauts-de-seine.fr/explore/dataset/${slug}/download/?format=geojson&timezone=Europe%2FParis&lang=fr`];
  for(const url of urls){try{const r=await fetch(url);if(!r.ok)throw new Error(`HTTP ${r.status}`);const g=await r.json();ingestSectorGeoJSON(g,'Département des Hauts-de-Seine — chargement dynamique',true,'college');status.textContent=`${g.features.length} polygones départementaux chargés; filtrage visuel par emprise de la carte.`;return;}catch(e){console.warn('Secteurs collèges',e);}}
  status.textContent='Couche collèges officielle indisponible en ligne. Utilisez l’import GeoJSON officiel; aucune affectation n’est déduite.';
}
function ingestSectorGeoJSON(g,sourceLabel,official,forcedLevel){
  if(!g||g.type!=='FeatureCollection'||!Array.isArray(g.features))throw new Error('GeoJSON FeatureCollection attendu.');
  g.features.forEach(f=>{
    if(!f.geometry||!['Polygon','MultiPolygon'].includes(f.geometry.type))return;
    const p=f.properties=f.properties||{},level=forcedLevel||p.level;
    if(!state.sectorFeatures[level])return;
    p.level=level;p.official=official===true;p.import_source=sourceLabel;
    state.sectorFeatures[level].push(f);
    const key='sector_'+level,color=COLORS[key];
    L.geoJSON(f,{style:{color,weight:1.4,fillColor:color,fillOpacity:.12},onEachFeature:(x,l)=>l.bindPopup(sectorPopup(p))}).addTo(state.layerGroups[key]);
  });
}
function sectorPopup(p){const name=p.school_name||p.nom_etablissement||p.nom_college||p.nom||p.libelle||p.etablissement||'Secteur officiel';return `<div class="popup"><h3>${esc(name)}</h3><p>Niveau : ${esc(p.level)} · année : ${fmt(p.school_year||p.annee_scolaire||p.annee||'à vérifier')}</p><p><span class="badge ${p.official?'good':'warn'}">${p.official?'officiel déclaré':'non certifié'}</span></p><p class="small">${esc(p.import_source||'')}</p></div>`;}
async function importSectorFile(e){const status=document.getElementById('sectorStatus'),file=e.target.files[0];if(!file)return;if(!document.getElementById('officialConfirm').checked){status.textContent='Import refusé : confirmez d’abord le caractère officiel du fichier.';e.target.value='';return;}try{const g=JSON.parse(await file.text()),level=document.getElementById('sectorLevel').value;ingestSectorGeoJSON(g,`Fichier utilisateur : ${file.name}`,true,level);setLayerChecked('sector_'+level,true);status.textContent=`${g.features.length} objets importés comme secteurs officiels ${level}. Vérifiez l’année dans les propriétés.`;}catch(err){status.textContent='Import impossible : '+err.message;}e.target.value='';}

async function geocodeAddress(q){
  const endpoints=[
    `https://data.geopf.fr/geocodage/search?q=${encodeURIComponent(q)}&limit=5`,
    `https://api-adresse.data.gouv.fr/search/?q=${encodeURIComponent(q)}&limit=5`
  ];
  let lastErr;
  for(const u of endpoints){try{const r=await fetch(u);if(!r.ok)throw new Error(`HTTP ${r.status}`);const d=await r.json(),f=d.features?.[0];if(f)return {label:f.properties?.label||q,coords:f.geometry.coordinates,score:f.properties?.score};}catch(e){lastErr=e;}}
  throw new Error(`Adresse introuvable (${lastErr?.message||'service indisponible'})`);
}
function haversine(a,b){const R=6371,toR=x=>x*Math.PI/180,dLat=toR(b[1]-a[1]),dLon=toR(b[0]-a[0]),la1=toR(a[1]),la2=toR(b[1]);const h=Math.sin(dLat/2)**2+Math.cos(la1)*Math.cos(la2)*Math.sin(dLon/2)**2;return 2*R*Math.asin(Math.sqrt(h));}
function nearestFeatures(point,features,n=1){return features.map(f=>({feature:f,km:haversine(point,f.geometry.coordinates)})).sort((a,b)=>a.km-b.km).slice(0,n);}
async function walkingRoute(point,station){if(!state.orsKey)return null;const coords=[point,station.geometry.coordinates];try{const r=await fetch('https://api.openrouteservice.org/v2/directions/foot-walking/geojson',{method:'POST',headers:{Authorization:state.orsKey,'Content-Type':'application/json'},body:JSON.stringify({coordinates:coords,instructions:false})});if(!r.ok)throw new Error(`HTTP ${r.status}`);const g=await r.json(),s=g.features?.[0]?.properties?.summary;if(!s)return null;return {minutes:s.duration/60,km:s.distance/1000,geometry:g.features[0]};}catch(e){console.warn('ORS route',e);return null;}}
function pointInRing(point,ring){let inside=false;const x=point[0],y=point[1];for(let i=0,j=ring.length-1;i<ring.length;j=i++){const xi=ring[i][0],yi=ring[i][1],xj=ring[j][0],yj=ring[j][1];const hit=((yi>y)!==(yj>y))&&(x<(xj-xi)*(y-yi)/((yj-yi)||1e-15)+xi);if(hit)inside=!inside;}return inside;}
function pointInGeometry(point,g){if(g.type==='Polygon')return pointInRing(point,g.coordinates[0])&&!g.coordinates.slice(1).some(r=>pointInRing(point,r));if(g.type==='MultiPolygon')return g.coordinates.some(p=>pointInRing(point,p[0])&&!p.slice(1).some(r=>pointInRing(point,r)));return false;}
function sectorName(p){return p.school_name||p.nom_etablissement||p.nom_college||p.nom||p.libelle||p.etablissement||'Secteur officiel (nom non normalisé)';}
function assignment(point,level){const hits=state.sectorFeatures[level].filter(f=>f.properties?.official===true&&pointInGeometry(point,f.geometry));if(hits.length===1)return {status:'verified',name:sectorName(hits[0].properties),feature:hits[0]};if(hits.length>1)return {status:'ambiguous',name:hits.map(h=>sectorName(h.properties)).join(' / ')};return {status:'unconfirmed',name:'Affectation à confirmer'};}
function assignmentHTML(a){return a.status==='verified'?`<span class="badge good">Polygone officiel</span> ${esc(a.name)}`:`<span class="badge warn">${a.status==='ambiguous'?'Frontière/chevauchement':'À confirmer'}</span> ${esc(a.name)}`;}
function potentialLycees(point){const lyc=state.schools.features.filter(f=>f.properties.sector==='public'&&f.properties.level==='lycee');return nearestFeatures(point,lyc,3).map(x=>`${x.feature.properties.name} (${x.km.toFixed(1)} km à vol d’oiseau)`).join('<br>');}
function nearbyPrivate(point){const priv=state.schools.features.filter(f=>f.properties.sector==='private');const dedup=new Map();nearestFeatures(point,priv,12).forEach(x=>{const base=x.feature.properties.name.split(' — ')[0];if(!dedup.has(base))dedup.set(base,{x,levels:[]});dedup.get(base).levels.push(x.feature.properties.level);});return [...dedup.values()].sort((a,b)=>a.x.km-b.x.km).slice(0,3).map(({x,levels})=>`${esc(x.feature.properties.name.split(' — ')[0])} — ${x.km.toFixed(1)} km, ${esc([...new Set(levels)].join('/'))} <span class="badge private">admission non garantie</span>`).join('<br>')||'Aucun privé documenté dans cette V1.';}
async function analyze(query,draw=true){
  const geo=await geocodeAddress(query),point=geo.coords,nearest=nearestFeatures(point,state.stations.features,1)[0],route=await walkingRoute(point,nearest.feature);
  const out={query,label:geo.label,point,geocodeScore:geo.score,station:nearest.feature.properties.name,airKm:nearest.km,route,assignments:{maternelle:assignment(point,'maternelle'),elementaire:assignment(point,'elementaire'),college:assignment(point,'college')},lycees:potentialLycees(point),privateHTML:nearbyPrivate(point)};
  if(draw){state.addressMarkers.forEach(x=>state.map.removeLayer(x));state.addressMarkers=[];const m=L.marker([point[1],point[0]],{title:geo.label}).bindPopup(`<strong>${esc(geo.label)}</strong>`).addTo(state.map);state.addressMarkers.push(m);state.map.setView([point[1],point[0]],15);if(route?.geometry){const l=L.geoJSON(route.geometry,{style:{color:'#b64b45',weight:4,opacity:.8}}).addTo(state.map);state.addressMarkers.push(l);}}
  return out;
}
function analysisHTML(a){const walk=a.route?`${a.route.minutes.toFixed(0)} min / ${a.route.km.toFixed(2)} km <span class="badge good">ORS piéton</span>`:`${a.airKm.toFixed(2)} km à vol d’oiseau <span class="badge warn">temps non calculé — clé ORS requise</span>`;return `<h3>${esc(a.label)}</h3><div class="kv"><span>Gare proche</span><strong>${esc(a.station)}</strong><span>Accès</span><span>${walk}</span><span>Maternelle</span><span>${assignmentHTML(a.assignments.maternelle)}</span><span>Élémentaire</span><span>${assignmentHTML(a.assignments.elementaire)}</span><span>Collège</span><span>${assignmentHTML(a.assignments.college)}</span><span>Lycées potentiels</span><span>${a.lycees}<br><em>Proximité seulement : Affelnet à vérifier.</em></span><span>Privé proche</span><span>${a.privateHTML}</span></div><p class="small muted">Géocodage public. Affectations exclusivement par point-dans-polygone officiel chargé. Vérifier l’année scolaire 2027-2028 avant engagement.</p>`;}
async function runSingleAnalysis(q){const host=document.getElementById('analysisResult');host.className='result loading';host.textContent='Analyse en cours…';try{const a=await analyze(q,true);host.className='result';host.innerHTML=analysisHTML(a);}catch(e){host.className='result';host.innerHTML=`<span class="status error">${esc(e.message)}</span>`;}}
async function runComparison(qa,qb){const host=document.getElementById('compareResult');host.className='result loading';host.textContent='Comparaison en cours…';try{const [a,b]=await Promise.all([analyze(qa,false),analyze(qb,false)]);const walk=x=>x.route?`${x.route.minutes.toFixed(0)} min (${x.route.km.toFixed(2)} km) — ORS`:`${x.airKm.toFixed(2)} km à vol d’oiseau`;host.className='result';host.innerHTML=`<table class="comparison"><thead><tr><th>Critère</th><th>A · ${esc(a.label)}</th><th>B · ${esc(b.label)}</th></tr></thead><tbody><tr><td>RER</td><td>${esc(a.station)}<br>${walk(a)}</td><td>${esc(b.station)}<br>${walk(b)}</td></tr><tr><td>Maternelle</td><td>${assignmentHTML(a.assignments.maternelle)}</td><td>${assignmentHTML(b.assignments.maternelle)}</td></tr><tr><td>Élémentaire</td><td>${assignmentHTML(a.assignments.elementaire)}</td><td>${assignmentHTML(b.assignments.elementaire)}</td></tr><tr><td>Collège</td><td>${assignmentHTML(a.assignments.college)}</td><td>${assignmentHTML(b.assignments.college)}</td></tr><tr><td>Lycées potentiels</td><td>${a.lycees}</td><td>${b.lycees}</td></tr><tr><td>Privé proche</td><td>${a.privateHTML}</td><td>${b.privateHTML}</td></tr></tbody></table><p class="small muted">Aucune préférence automatique : les affectations non vérifiées restent explicitement signalées.</p>`;}catch(e){host.className='result';host.innerHTML=`<span class="status error">${esc(e.message)}</span>`;}}
function downloadJSON(obj,name){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(obj,null,2)],{type:'application/geo+json'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}

document.addEventListener('DOMContentLoaded',init);
