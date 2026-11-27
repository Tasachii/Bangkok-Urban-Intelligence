'use strict';

const $ = id => document.getElementById(id);
const svgNS = 'http://www.w3.org/2000/svg';
const fmt = new Intl.NumberFormat('en-US');
const decimal = new Intl.NumberFormat('en-US', { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const labels = { total: 'All POIs', healthcare: 'Healthcare', education: 'Education', food: 'Food', shopping: 'Shopping', public_service: 'Public services', recreation: 'Recreation' };
const categories = Object.keys(labels).filter(key => key !== 'total');
const colours = ['#84a2ad', '#76b7bf', '#7cdbbf', '#e4d88c', '#ffb46b'];
const plot = { x: 58, y: 34, w: 626, h: 646 };
const view = { w: 740, h: 742 };
let data, rows = [], visible = [], selected = null, metric = 'total', max = 1, zoom = 1;
let points = new Map(), buttons = new Map();

function el(tag, classes, content) {
  const node = document.createElement(tag);
  if (classes) node.className = classes;
  if (content !== undefined) node.textContent = content;
  return node;
}
function svg(tag, attrs, content) {
  const node = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  if (content !== undefined) node.textContent = content;
  return node;
}
function nameOf(row) { return row.name || 'Unnamed transit feature'; }
function colorIndex(value) {
  if (value === 0) return 0;
  return Math.max(1, Math.min(4, Math.ceil(value / max * 4)));
}
function color(value) { return colours[colorIndex(value)]; }
function project(row) {
  const b = data.metadata.bounds;
  return [plot.x + (row.lon - b.west) / (b.east - b.west) * plot.w,
    plot.y + (b.north - row.lat) / (b.north - b.south) * plot.h];
}
function metersPerPlot() {
  const b = data.metadata.bounds;
  const lat = (b.north + b.south) * Math.PI / 360;
  // Local equirectangular illustration, not the database's distance calculation.
  return { x: (b.east - b.west) * 111320 * Math.cos(lat), y: (b.north - b.south) * 110574 };
}
function drawGrid() {
  const b = data.metadata.bounds;
  const lines = $('grid-lines'), axes = $('axis-labels');
  for (let i = 0; i <= 6; i++) {
    const lon = b.west + (b.east - b.west) * i / 6;
    const lat = b.north - (b.north - b.south) * i / 6;
    const x = plot.x + plot.w * i / 6, y = plot.y + plot.h * i / 6;
    lines.append(svg('line', {x1:x, y1:plot.y, x2:x, y2:plot.y+plot.h, class:'grid-line'}),
      svg('line', {x1:plot.x, y1:y, x2:plot.x+plot.w, y2:y, class:'grid-line'}));
    axes.append(svg('text', {x, y:plot.y+plot.h+22, 'text-anchor':'middle', class:'axis-label'}, `${lon.toFixed(3)}°E`),
      svg('text', {x:plot.x-9, y:y+3, 'text-anchor':'end', class:'axis-label'}, `${lat.toFixed(3)}°N`));
  }
  const meters = metersPerPlot();
  $('scale-line').setAttribute('d', `M0 -5V0 H${500/meters.x*plot.w} V-5`);
}
function setSummary() {
  const { metadata: m } = data;
  $('stat-transit').textContent = fmt.format(m.transit_count);
  $('stat-pois').textContent = fmt.format(m.poi_count);
  $('stat-pairs').textContent = fmt.format(rows.reduce((sum, row) => sum + row.total, 0));
  $('snapshot-time').textContent = m.upstream_timestamp_utc.replace('T', ' ').replace('Z', '');
  const b = m.bounds;
  $('snapshot-bounds').textContent = `${b.south.toFixed(2)}–${b.north.toFixed(2)}°N · ${b.west.toFixed(2)}–${b.east.toFixed(2)}°E`;
}
function drawLegend() {
  $('legend-title').textContent = `${labels[metric]} per transit feature`;
  const legend = $('legend-scale');
  legend.replaceChildren();
  const ranges = ['0'];
  for (let i = 0; i < 4; i++) {
    const from = Math.floor(max * i / 4) + 1, to = Math.floor(max * (i + 1) / 4);
    ranges.push(from > to ? '' : from === to ? `${from}` : `${from}–${to}`);
  }
  ranges.forEach((range, i) => {
    if (!range) return;
    const item = el('span', 'legend-item');
    const dot = el('i'); dot.style.backgroundColor = colours[i];
    item.append(dot, document.createTextNode(range)); legend.append(item);
  });
}
function applyZoom() {
  let x = 0, y = 0;
  const w = view.w / zoom, h = view.h / zoom;
  if (zoom > 1) {
    const [cx, cy] = selected ? project(selected) : [view.w/2, view.h/2];
    x = Math.min(view.w - w, Math.max(0, cx - w/2));
    y = Math.min(view.h - h, Math.max(0, cy - h/2));
  }
  $('map').setAttribute('viewBox', `${x} ${y} ${w} ${h}`);
  $('zoom-in').disabled = zoom >= 3;
  $('zoom-out').disabled = zoom <= 1;
  $('zoom-reset').disabled = zoom <= 1;
}
function drawMarkers() {
  const layer = $('markers'); layer.replaceChildren(); points = new Map();
  [...visible].sort((a,b) => a[metric] - b[metric] || a.id.localeCompare(b.id)).forEach(row => {
    const [cx, cy] = project(row);
    const marker = svg('circle', {cx, cy, r:4.5, fill:color(row[metric]), class:'poi-marker', 'data-id':row.id});
    marker.append(svg('title', {}, `${nameOf(row)} · ${fmt.format(row[metric])} ${labels[metric].toLowerCase()}`));
    marker.addEventListener('click', () => select(row, true));
    layer.append(marker); points.set(row.id, marker);
  });
  $('map-count').textContent = fmt.format(visible.length);
  $('map-empty').hidden = visible.length !== 0;
}
function sortRows(items) {
  const sort = $('sort').value;
  const compare = (a,b) => {
    if (sort === 'metric-desc') return b[metric] - a[metric];
    if (sort === 'metric-asc') return a[metric] - b[metric];
    if (sort === 'name') return nameOf(a).localeCompare(nameOf(b));
    return (a.nearest_m ?? Infinity) - (b.nearest_m ?? Infinity);
  };
  return items.sort((a,b) => compare(a,b) || a.id.localeCompare(b.id));
}
function drawList() {
  const list = $('location-list'); list.replaceChildren(); buttons = new Map();
  $('list-count').textContent = `${fmt.format(visible.length)} / ${fmt.format(rows.length)}`;
  if (!visible.length) { list.append(el('p', 'list-empty', 'No matching locations. Try another search or clear the filters.')); return; }
  const fragment = document.createDocumentFragment();
  for (const row of visible) {
    const button = el('button', 'location-row'); button.type = 'button'; button.dataset.id = row.id;
    button.setAttribute('aria-current', String(selected?.id === row.id));
    button.setAttribute('aria-label', `${nameOf(row)}, ${row.id}, ${fmt.format(row[metric])} ${labels[metric].toLowerCase()}`);
    const dot = el('span', 'location-dot'); dot.style.backgroundColor = color(row[metric]);
    const heading = el('span', 'location-name', nameOf(row)); heading.append(el('span','location-id',row.id));
    button.append(dot, heading, el('span','location-count',fmt.format(row[metric])));
    button.addEventListener('click', () => select(row, false));
    fragment.append(button); buttons.set(row.id, button);
  }
  list.append(fragment);
}
function drawSelection() {
  const panel = $('detail'); panel.replaceChildren();
  $('radius-ring').replaceChildren(); $('selected-marker').replaceChildren();
  for (const [id, button] of buttons) button.setAttribute('aria-current', String(selected?.id === id));
  if (!selected) {
    const title = el('h3', '', 'No location selected'); title.id = 'selection-title';
    panel.append(title, el('p','','Clear filters or search for a different transit feature.'));
    applyZoom(); return;
  }
  const row = selected;
  const title = el('h3','',nameOf(row)); title.id = 'selection-title';
  panel.append(title, el('p','detail-id',`${row.id} · ${row.lat.toFixed(5)}°N, ${row.lon.toFixed(5)}°E`));
  const metrics = el('div','detail-metrics');
  const total = el('div','detail-metric'); total.append(el('b','',fmt.format(row.total)),el('span','','POIs within 800 m'));
  const nearest = el('div','detail-metric'); nearest.append(el('b','',row.nearest_m === null ? '—' : `${decimal.format(row.nearest_m)} m`),el('span','','Nearest mapped POI'));
  metrics.append(total,nearest); panel.append(metrics);
  const bars = el('div','category-bars');
  for (const key of categories) {
    const bar = el('div',`bar-row${metric === key ? ' active' : ''}`);
    const track = el('div','bar-track'), fill = el('div','bar-fill');
    fill.style.width = `${row.total ? row[key] / row.total * 100 : 0}%`;
    track.append(fill); bar.append(el('span','',labels[key]),track,el('b','',fmt.format(row[key]))); bars.append(bar);
  }
  panel.append(bars);
  const [cx, cy] = project(row); const meters = metersPerPlot();
  $('radius-ring').append(svg('ellipse',{cx,cy, rx:row.radius/meters.x*plot.w, ry:row.radius/meters.y*plot.h,class:'circle-radius'}));
  $('selected-marker').append(svg('circle',{cx,cy,r:10,class:'selected-halo'}),svg('circle',{cx,cy,r:4.5,class:'selected-center'}));
  applyZoom();
}
function select(row, fromMap) {
  selected = row; drawSelection();
  if (fromMap) {
    const item = buttons.get(row.id), list = $('location-list');
    if (item) list.scrollTop = Math.max(0, item.offsetTop - list.offsetTop - list.clientHeight/2 + item.clientHeight/2);
  }
}
function filter() {
  const query = $('search').value.trim().toLocaleLowerCase();
  const threshold = Number($('minimum').value);
  $('minimum-value').textContent = fmt.format(threshold);
  visible = sortRows(rows.filter(row => row[metric] >= threshold && (`${nameOf(row)} ${row.id}`).toLocaleLowerCase().includes(query)));
  if (!visible.some(row => row.id === selected?.id)) selected = visible[0] || null;
  drawMarkers(); drawList(); drawSelection();
}
function setMetric() {
  metric = $('metric').value;
  max = Math.max(1,...rows.map(row => row[metric]));
  $('minimum').max = String(max); $('minimum').value = '0';
  drawLegend(); filter();
}
function clearFilters() {
  $('search').value = ''; $('metric').value = 'total'; $('sort').value = 'metric-desc'; zoom = 1;
  selected = null; setMetric();
}
async function init() {
  try {
    const response = await fetch('data/transit.json');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    data = await response.json();
    if (!Array.isArray(data.transit) || !data.transit.length || data.metadata.source_kind !== 'actual_osm_overpass') throw new Error('Invalid dataset');
    rows = data.transit;
    drawGrid(); setSummary(); setMetric();
    $('metric').addEventListener('change',setMetric);
    $('minimum').addEventListener('input',filter);
    $('search').addEventListener('input',filter);
    $('sort').addEventListener('change',filter);
    $('reset-filters').addEventListener('click',clearFilters);
    $('zoom-in').addEventListener('click',() => { zoom = Math.min(3,zoom*1.5); applyZoom(); });
    $('zoom-out').addEventListener('click',() => { zoom = Math.max(1,zoom/1.5); applyZoom(); });
    $('zoom-reset').addEventListener('click',() => { zoom = 1; applyZoom(); });
    $('load-status').hidden = true; $('explorer-grid').hidden = false;
  } catch (error) {
    console.error('Unable to load dashboard data:',error);
    $('load-status').classList.add('error');
    $('load-status').textContent = 'Could not load the saved dataset. Reload the page or preview it through a local HTTP server.';
  }
}
init();
