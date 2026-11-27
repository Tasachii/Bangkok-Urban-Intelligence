'use strict';

const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat('en-US');
const decimal = new Intl.NumberFormat('en-US', {maximumFractionDigits: 2});
const svgNS = 'http://www.w3.org/2000/svg';
const metrics = {
  poi_density_km2: ['POI density', '/ km²'], poi_count: ['Mapped POIs', ''],
  transit_count: ['Transit features', ''], transit_density_km2: ['Transit density', '/ km²'],
  poi_near_transit_pct: ['POIs near transit', '%'], mean_pois_per_transit: ['Mean POIs per transit', ''],
  mean_nearest_poi_m: ['Mean nearest mapped POI', 'm'], healthcare_count: ['Healthcare', ''],
  education_count: ['Education', ''], food_count: ['Food', ''], shopping_count: ['Shopping', ''],
  public_service_count: ['Public services', ''], recreation_count: ['Recreation', '']
};
metrics.poi_outside_transit_count = ['POIs beyond 800 m', ''];
metrics.poi_outside_transit_pct = ['POIs beyond 800 m', '%'];
const categories = ['healthcare_count','education_count','food_count','shopping_count','public_service_count','recreation_count'];
for (const key of categories) metrics[key.replace('_count','_density')] = [`${metrics[key][0]} density`, '/ km²'];
const colours = ['#d9ece8','#a7d1c9','#67aca8','#378e94','#176778'];
let data, districts = [], visible = [], selected = null, metric = 'poi_density_km2', thresholds = [];
let paths = new Map(), buttons = new Map(), zoom = 1;

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}
function svg(tag, attrs) {
  const node = document.createElementNS(svgNS, tag);
  for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
  return node;
}
function metricText(value, key=metric, includeUnit=true) {
  if (value === null || value === undefined) return '—';
  const unit = metrics[key][1];
  return decimal.format(value) + (includeUnit && unit ? (unit === '%' ? '%' : ` ${unit}`) : '');
}
function colour(value) {
  if (value === null) return '#c3cdd1';
  const index = thresholds.findIndex(cutoff => value <= cutoff);
  return colours[index < 0 ? colours.length-1 : index];
}
function polygons(geometry) {
  return geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates;
}
function extent(geometries) {
  let minX=Infinity,minY=Infinity,maxX=-Infinity,maxY=-Infinity;
  for(const geometry of geometries) for(const polygon of polygons(geometry)) for(const ring of polygon) for(const [x,y] of ring) {
    minX=Math.min(minX,x);maxX=Math.max(maxX,x);minY=Math.min(minY,y);maxY=Math.max(maxY,y);
  }
  return [minX,minY,maxX,maxY];
}
function projection(geometries) {
  const [west,south,east,north] = extent(geometries);
  const cos = Math.cos((south+north)*Math.PI/360);
  const width = (east-west)*cos, height = north-south;
  const scale = Math.min(720/width,595/height);
  const x0=(790-width*scale)/2,y0=(660-height*scale)/2;
  $('scale-line').setAttribute('d',`M0 -6V0 H${5000/111320*scale} V-6`);
  return ([lon,lat]) => [x0+(lon-west)*cos*scale,y0+(north-lat)*scale];
}
function pathData(geometry, project) {
  return polygons(geometry).map(polygon => polygon.map(ring => ring.map((point,index) => {
    const [x,y]=project(point); return `${index===0?'M':'L'}${x.toFixed(2)},${y.toFixed(2)}`;
  }).join(' ')+' Z').join(' ')).join(' ');
}
function updateSummary() {
  const m=data.metadata,c=m.candidate_counts;
  $('snapshot-time').textContent=m.source.upstream_timestamp_utc.replace('T',' ').replace('Z','');
  $('kpi-districts').textContent=number.format(m.district_count);
  $('kpi-transit').textContent=number.format(c.transit_count);
  $('kpi-poi').textContent=number.format(c.poi_count);
  $('kpi-coverage').textContent=decimal.format(100*m.poi_near_transit_count/c.poi_count)+'%';
  $('city-area').textContent=decimal.format(m.city_area_km2);
  $('district-area').textContent=decimal.format(m.district_union_area_km2);
  $('gap-area').textContent=decimal.format(m.unassigned_city_area_km2);
  $('unmatched').textContent=number.format(c.unmatched_inside_city);
  $('outside').textContent=number.format(c.outside_city);
  $('ties').textContent=number.format(c.border_ties);
  $('pair-total').textContent=number.format(m.transit_poi_pairs);
  $('near-poi-total').textContent=number.format(m.poi_near_transit_count);
  $('near-transit-total').textContent=number.format(m.transit_with_poi_count);
  $('hash-label').textContent=`Source SHA-256: ${m.source.sha256}`;
}
function addComparisonMetrics(d) {
  d.poi_outside_transit_count = d.poi_count - d.poi_near_transit_count;
  d.poi_outside_transit_pct = d.poi_count ? 100 * d.poi_outside_transit_count / d.poi_count : null;
  for (const key of categories) d[key.replace('_count','_density')] = d.area_km2 ? d[key] / d.area_km2 : null;
  return d;
}
function median(key) {
  const values = districts.map(d=>d[key]).filter(Number.isFinite).sort((a,b)=>a-b);
  if (!values.length) return null;
  const middle = Math.floor(values.length/2);
  return values.length%2 ? values[middle] : (values[middle-1]+values[middle])/2;
}
function drawLegend() {
  const values=districts.map(d=>d[metric]).filter(v=>v!==null).sort((a,b)=>a-b);
  thresholds=colours.map((_,i)=>values[Math.max(0,Math.ceil(values.length*(i+1)/colours.length)-1)]);
  $('legend-title').textContent=`${metrics[metric][0]} ${metrics[metric][1]}`.trim();
  const legend=$('legend-items');legend.replaceChildren();
  thresholds.forEach((cutoff,i)=>{
    const item=element('span','legend-item');const swatch=element('i');swatch.style.backgroundColor=colours[i];
    item.append(swatch,document.createTextNode(`≤ ${metricText(cutoff,metric,false)}`));legend.append(item);
  });
}
function showTooltip(event,district) {
  const tooltip=$('map-tooltip'), stage=event.currentTarget.ownerSVGElement.parentElement;
  const rect=stage.getBoundingClientRect();
  tooltip.textContent=`${district.name_th} · ${metricText(district[metric])}`;
  tooltip.hidden=false;
  const x=Math.min(rect.width-tooltip.offsetWidth-6,Math.max(6,event.clientX-rect.left+12));
  const y=Math.min(rect.height-tooltip.offsetHeight-6,Math.max(6,event.clientY-rect.top+12));
  tooltip.style.left=`${x}px`;tooltip.style.top=`${y}px`;
}
function drawMap() {
  const showCity=$('show-city').checked;
  const layers=districts.map(d=>d.geometry);
  const project=projection(showCity?[...layers,data.city_geometry]:layers);
  $('city-outline').replaceChildren();
  if(showCity) $('city-outline').append(svg('path',{d:pathData(data.city_geometry,project),class:'city-outline','fill-rule':'evenodd'}));
  const map=$('district-shapes');map.replaceChildren();paths=new Map();
  const visibleIds=new Set(visible.map(d=>d.district_id));
  for(const district of districts){
    const active=visibleIds.has(district.district_id), isSelected=selected?.district_id===district.district_id;
    const path=svg('path',{d:pathData(district.geometry,project),fill:colour(district[metric]),'fill-rule':'evenodd',class:`district-shape${active?'':' filtered'}`,
      'data-id':district.district_id,role:'button',tabindex:active?0:-1,'aria-pressed':String(isSelected),'aria-disabled':String(!active),
      'aria-label':`${district.name_th}, ${district.name_en||''}, ${metricText(district[metric])}`});
    if(active){
      path.addEventListener('click',()=>selectDistrict(district,true));
      path.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();selectDistrict(district,true);}});
      path.addEventListener('mousemove',event=>showTooltip(event,district));
      path.addEventListener('mouseleave',()=>{$('map-tooltip').hidden=true;});
    }
    map.append(path);paths.set(district.district_id,path);
  }
  $('map-tooltip').hidden=true;
  $('visible-map').textContent=number.format(visible.length);
  $('map-empty').hidden=visible.length!==0;
  drawSelectedOutline();
  applyZoom();
}
function sortRows(rows) {
  const order=$('sort').value;
  return rows.sort((a,b)=>{
    if(order==='name')return a.name_th.localeCompare(b.name_th,'th')||a.district_id-b.district_id;
    if(a[metric]===null||b[metric]===null)return (a[metric]===null)-(b[metric]===null)||a.district_id-b.district_id;
    return (order==='asc'?a[metric]-b[metric]:b[metric]-a[metric])||a.district_id-b.district_id;
  });
}
function drawList() {
  const list=$('district-list');list.replaceChildren();buttons=new Map();
  $('visible-list').textContent=`${visible.length} / ${districts.length}`;
  if(!visible.length){list.append(element('p','list-empty','No matches. Try a different name or reset filters.'));return;}
  const fragment=document.createDocumentFragment();
  visible.forEach((district,index)=>{
    const button=element('button','district-row');button.type='button';button.dataset.id=district.district_id;
    button.setAttribute('aria-current',String(selected?.district_id===district.district_id));
    button.setAttribute('aria-label',`${district.name_th}, ${district.name_en||''}, ${metricText(district[metric])}`);
    const rank=element('span','rank',String(index+1).padStart(2,'0'));
    const swatch=element('span','swatch');swatch.style.backgroundColor=colour(district[metric]);
    const name=element('span','district-name',district.name_th);name.append(element('span','district-en',district.name_en||''));
    button.append(rank,swatch,name,element('span','metric-value',metricText(district[metric])));
    button.addEventListener('click',()=>selectDistrict(district,false));
    fragment.append(button);buttons.set(district.district_id,button);
  });
  list.append(fragment);
}
function detailMetric(value,label) {
  const node=element('div','detail-metric');node.append(element('strong','',value),element('span','',label));return node;
}
function drawSelectedOutline(){
  const outline=$('selected-outline');outline.replaceChildren();
  const path=selected&&paths.get(selected.district_id);
  if(path)outline.append(svg('path',{d:path.getAttribute('d'),class:'selected-outline','fill-rule':'evenodd'}));
}
function applyZoom(){
  const map=$('district-map'),w=790/zoom,h=660/zoom;
  let x=0,y=0;
  if(zoom>1){
    const box=selected&&paths.get(selected.district_id)?.getBBox();
    const cx=box?box.x+box.width/2:395,cy=box?box.y+box.height/2:330;
    x=Math.max(0,Math.min(790-w,cx-w/2));y=Math.max(0,Math.min(660-h,cy-h/2));
  }
  map.setAttribute('viewBox',`${x} ${y} ${w} ${h}`);
  $('zoom-in').disabled=zoom>=4;$('zoom-out').disabled=zoom<=1;$('zoom-reset').disabled=zoom<=1;
}
function drawDetail() {
  const panel=$('district-detail');panel.replaceChildren();
  const title=element('h3','',selected?.name_th||'No district selected');title.id='detail-title';panel.append(title);
  for(const [id,path] of paths)path.setAttribute('aria-pressed',String(selected?.district_id===id));
  for(const [id,button] of buttons)button.setAttribute('aria-current',String(selected?.district_id===id));
  drawSelectedOutline();applyZoom();
  if(!selected){panel.append(element('p','detail-sub','Clear filters to select a district.'));return;}
  const d=selected;
  panel.append(element('p','detail-sub',d.name_en||''),element('p','detail-id',`OSM relation ${d.district_id} · ${decimal.format(d.area_km2)} km²`));
  const cards=element('div','detail-metrics');cards.append(detailMetric(number.format(d.poi_count),'Mapped POIs'),detailMetric(number.format(d.transit_count),'Mapped transit features'),detailMetric(metricText(d.poi_near_transit_pct,'poi_near_transit_pct'),'POIs within 800 m of transit'),detailMetric(metricText(d.mean_nearest_poi_m,'mean_nearest_poi_m'),'Mean nearest POI (within 800 m)'));
  panel.append(cards);
  const comparison = element('div','coverage-comparison');
  const total = data.metadata.candidate_counts.poi_count;
  const overall = total ? 100 * data.metadata.poi_near_transit_count / total : null;
  comparison.append(element('strong','','Mapped POIs and transit proximity'),
    element('span','',`${number.format(d.poi_near_transit_count)} within 800 m · ${number.format(d.poi_outside_transit_count)} beyond`),
    element('span','',`District: ${metricText(d.poi_near_transit_pct,'poi_near_transit_pct')} · All 50 districts: ${metricText(overall,'poi_near_transit_pct')}`));
  panel.append(comparison);
  const chosen=element('div','selected-metric');chosen.append(element('span','',`Map metric · ${metrics[metric][0]}`),element('strong','',metricText(d[metric])));panel.append(chosen);
  const benchmark = element('p','metric-benchmark',`Median of 50 districts: ${metricText(median(metric))}`);
  benchmark.id='metric-benchmark';panel.append(benchmark);
  panel.append(element('p','bar-title','POI category mix'));
  const bars=element('div','bars');
  categories.forEach(key=>{const row=element('div','bar-row');const track=element('div','bar-track');const fill=element('div','bar-fill');fill.style.width=`${d.poi_count?100*d[key]/d.poi_count:0}%`;track.append(fill);row.append(element('span','',metrics[key][0]),track,element('b','',number.format(d[key])));bars.append(row);});
  panel.append(bars);
}
function selectDistrict(district,fromMap) {
  selected=district;drawDetail();$('map-tooltip').hidden=true;
  if(fromMap){const button=buttons.get(district.district_id), list=$('district-list');if(button){const buttonRect=button.getBoundingClientRect(),listRect=list.getBoundingClientRect();list.scrollTop+=buttonRect.top-listRect.top-list.clientHeight/2+button.clientHeight/2;}}
}
function filter() {
  const query=$('search').value.trim().toLocaleLowerCase(),minimum=Number($('minimum').value);
  $('min-value').textContent=metricText(minimum,metric,false);
  visible=sortRows(districts.filter(d=>((d[metric]??0)>=minimum)&&`${d.name_th} ${d.name_en||''} ${d.district_id}`.toLocaleLowerCase().includes(query)));
  if(!visible.some(d=>d.district_id===selected?.district_id))selected=visible[0]||null;
  drawMap();drawList();drawDetail();
}
function setMetric(){metric=$('metric').value;$('minimum').max=String(Math.max(1,Math.ceil(Math.max(...districts.map(d=>d[metric]??0)))));$('minimum').value='0';drawLegend();filter();}
function chooseQuestion(key) {
  selected=null;zoom=1;$('search').value='';$('sort').value='desc';$('metric').value=key;setMetric();
}
function reset(){selected=null;zoom=1;$('metric').value='poi_density_km2';$('search').value='';$('sort').value='desc';$('show-city').checked=false;setMetric();}
async function init(){
  try{
    const response=await fetch('data/districts.json');if(!response.ok)throw new Error(`HTTP ${response.status}`);
    data=await response.json();districts=data.districts;if(!Array.isArray(districts)||districts.length!==50)throw new Error('Invalid district dataset');
    districts=districts.map(addComparisonMetrics);
    updateSummary();setMetric();
    $('metric').addEventListener('change',setMetric);$('minimum').addEventListener('input',filter);$('search').addEventListener('input',filter);$('sort').addEventListener('change',filter);$('show-city').addEventListener('change',()=>{zoom=1;drawMap();});$('reset').addEventListener('click',reset);
    document.querySelectorAll('.question-buttons button').forEach(button=>button.addEventListener('click',()=>chooseQuestion(button.dataset.metric)));
    $('zoom-in').addEventListener('click',()=>{zoom=Math.min(4,zoom*1.5);applyZoom();});
    $('zoom-out').addEventListener('click',()=>{zoom=Math.max(1,zoom/1.5);applyZoom();});
    $('zoom-reset').addEventListener('click',()=>{zoom=1;applyZoom();});
    $('load-status').hidden=true;$('content').hidden=false;
  }catch(error){console.error('Unable to load district data:',error);$('load-status').classList.add('error');$('load-status').textContent='Could not load the district dataset. Reload the page or preview it through a local HTTP server.';}
}
init();
