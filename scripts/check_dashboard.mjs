// Browser smoke test on a local, isolated HTTP server. Node 22+ and Chromium/Chrome.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { createServer } from 'node:http';
import { mkdtemp, readFile, rm, mkdir, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const docs = path.join(root, 'docs');
const prefix = '/bangkok-urban-intelligence/';
const chromePath = process.env.CHROME_BIN || (process.platform === 'darwin' ? '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' : 'chromium');
const screenshots = process.argv.includes('--screenshots');
const profile = await mkdtemp(path.join(tmpdir(), 'bangkok-dashboard-'));
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const dataset = JSON.parse(await readFile(path.join(docs, 'data/transit.json'), 'utf8'));
const allowed = new Map([['sample.html',['sample.html','text/html']], ['styles.css',['styles.css','text/css']], ['app.js',['app.js','text/javascript']], ['data/transit.json',['data/transit.json','application/json']], ['favicon.ico',['favicon.ico','image/x-icon']]]);
const requests = [];
const server = createServer(async (request, response) => {
  const pathname = new URL(request.url, 'http://localhost').pathname;
  const file = pathname.startsWith(prefix) && allowed.get(pathname.slice(prefix.length));
  if (!file) { requests.push({pathname,status:404}); response.writeHead(404).end(); return; }
  const content = await readFile(path.join(docs,file[0]));
  requests.push({pathname,status:200});
  response.writeHead(200, {'Content-Type':file[1] === 'image/x-icon' ? file[1] : `${file[1]}; charset=utf-8`});
  response.end(content);
});
await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
const baseUrl = `http://127.0.0.1:${server.address().port}${prefix}`;
const url = `${baseUrl}sample.html`;
const chrome = spawn(chromePath, ['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'],{stdio:'ignore'});
let ws;
try {
  let port;
  for(let attempt=0; attempt<100 && !port; attempt++) {
    try { port = (await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]; } catch { await sleep(100); }
  }
  assert(port, 'Chrome did not start');
  const pages = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const page = pages.find(p => p.type === 'page'); assert(page);
  ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve,reject) => { ws.addEventListener('open',resolve,{once:true}); ws.addEventListener('error',reject,{once:true}); });
  let next = 1;
  const pending = new Map(), errors = [];
  ws.addEventListener('message',event => {
    const message = JSON.parse(event.data);
    if (message.id && pending.has(message.id)) {
      const {resolve,reject} = pending.get(message.id); pending.delete(message.id);
      if(message.error) reject(new Error(message.error.message)); else resolve(message.result);
    }
    if (message.method === 'Runtime.exceptionThrown') errors.push(message.params.exceptionDetails.text);
    if (message.method === 'Runtime.consoleAPICalled' && message.params.type === 'error') errors.push(message.params.args.map(a=>a.value || a.description).join(' '));
  });
  const send = (method,params={}) => new Promise((resolve,reject) => { const id=next++; pending.set(id,{resolve,reject}); ws.send(JSON.stringify({id,method,params})); });
  const run = async expression => { const value = await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true}); if(value.exceptionDetails) throw new Error(value.exceptionDetails.text); return value.result.value; };
  async function waitFor(expression) { for(let i=0;i<80;i++){if(await run(expression))return;await sleep(100);}throw new Error(`Timed out: ${expression}`); }
  async function viewport(width,height,mobile=false) { await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile,screenWidth:width,screenHeight:height}); await sleep(100); }
  async function capture(name) {
    const {cssContentSize:s} = await send('Page.getLayoutMetrics');
    const {data} = await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width:s.width,height:s.height,scale:1}});
    const output = path.join(docs,'images'); await mkdir(output,{recursive:true}); await writeFile(path.join(output,name),Buffer.from(data,'base64'));
  }
  async function checkMapFirst(width,height) {
    await run("window.scrollTo({top:0,behavior:'instant'})");
    const layout=await run(`(()=>{
      const points=[...document.querySelectorAll('.poi-marker')].map(p=>p.getBoundingClientRect());
      const top=Math.min(...points.map(r=>r.top)),bottom=Math.max(...points.map(r=>r.bottom));
      const metric=document.getElementById('metric'),search=document.getElementById('search'),map=document.getElementById('map'),stats=document.querySelector('.stats');
      return {top,bottom,visible:Math.max(0,Math.min(innerHeight,bottom)-Math.max(0,top)),
        controlsBeforeMap:[metric,search].every(el=>Boolean(el.compareDocumentPosition(map)&Node.DOCUMENT_POSITION_FOLLOWING)&&el.getBoundingClientRect().bottom<=map.getBoundingClientRect().top),
        mapBeforeStats:Boolean(map.compareDocumentPosition(stats)&Node.DOCUMENT_POSITION_FOLLOWING)&&map.getBoundingClientRect().bottom<=stats.getBoundingClientRect().top};
    })()`);
    assert(layout.controlsBeforeMap&&layout.mapBeforeStats,`Map-first DOM/layout order failed at ${width}px`);
    assert(layout.visible>=(width===390?210:width===320?150:350),`Too little transit geometry above the fold at ${width}px: ${layout.visible}`);
    const listFits=await run(`(()=>{
      const list=document.getElementById('location-list'),row=list.querySelector('.location-row'),value=row.querySelector('.location-count');
      return list.scrollWidth<=list.clientWidth+1&&value.getBoundingClientRect().right<=list.getBoundingClientRect().right;
    })()`);
    assert(listFits,`Transit ranking clipped at ${width}px`);
    if(process.env.UI_PREVIEW_DIR){
      const {data}=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
      await mkdir(process.env.UI_PREVIEW_DIR,{recursive:true});
      await writeFile(path.join(process.env.UI_PREVIEW_DIR,`sample-${width}.png`),Buffer.from(data,'base64'));
    }
    console.log(`${width}x${height}: transit markers y=${Math.round(layout.top)}–${Math.round(layout.bottom)}, ${Math.round(layout.visible)}px visible above fold; controls before map, map before totals.`);
  }
  async function checkMobileSelection(){
    const transit=dataset.transit.find(t=>t.id!==first.id);
    await run("document.getElementById('search').focus()");
    await send('Input.insertText',{text:transit.id});
    assert.equal(await run("document.querySelector('.location-row[aria-current=true]').dataset.id"),transit.id);
    await run("document.getElementById('reset-filters').click()");
    assert.equal(await run("document.querySelectorAll('.location-row').length"),dataset.transit.length);
    const target=await run(`(()=>{for(const node of document.querySelectorAll('.poi-marker')){const r=node.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;if(node.dataset.id!==${JSON.stringify(first.id)}&&document.elementFromPoint(x,y)===node)return {x,y,id:node.dataset.id};}return null;})()`);
    assert(target,'No visible clickable marker on mobile');
    await send('Input.dispatchMouseEvent',{type:'mousePressed',x:target.x,y:target.y,button:'left',clickCount:1});
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:target.x,y:target.y,button:'left',clickCount:1});
    assert.equal(await run("document.querySelector('.location-row[aria-current=true]').dataset.id"),target.id);
  }
  await send('Page.enable'); await send('Runtime.enable'); await viewport(1440,1080);
  await send('Page.navigate',{url}); await waitFor("document.querySelectorAll('.poi-marker').length > 0 && !document.getElementById('explorer-grid').hidden");
  assert.equal(await run("document.querySelector('link[rel~=icon]')?.href ?? null"),`${baseUrl}favicon.ico`);
  assert.equal(await run(`document.querySelector('.site-header nav a[href="citywide/"]').pathname`),`${prefix}citywide/`);
  for (let i=0;i<80 && !requests.some(r=>r.pathname===`${prefix}favicon.ico` && r.status===200);i++) await sleep(100);
  assert(requests.some(r=>r.pathname===`${prefix}favicon.ico` && r.status===200),'Browser did not load the project favicon');
  assert.equal(await run("document.querySelectorAll('.poi-marker').length"),dataset.transit.length);
  assert.equal(await run("document.querySelectorAll('.location-row').length"),dataset.transit.length);
  assert.equal(await run("document.getElementById('stat-pairs').textContent"),dataset.transit.reduce((sum,x)=>sum+x.total,0).toLocaleString('en-US'));
  assert.equal(await run('document.documentElement.scrollWidth <= innerWidth'),true);
  assert.equal(await run("document.getElementById('snapshot-time').textContent"),dataset.metadata.upstream_timestamp_utc.replace('T',' ').replace('Z',''));
  let first = [...dataset.transit].sort((a,b)=>b.total-a.total||a.id.localeCompare(b.id))[0];
  assert.equal(await run("document.querySelector('.location-row[aria-current=true]').dataset.id"),first.id);
  await checkMapFirst(1440,1080);
  if(screenshots) await capture('dashboard-desktop.png');
  // Click a visible map marker that is not covered by another marker.
  const target = await run(`(()=>{document.getElementById('map').scrollIntoView({block:'center',behavior:'instant'});for(const node of document.querySelectorAll('.poi-marker')){let r=node.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;if(node.dataset.id!==${JSON.stringify(first.id)} && document.elementFromPoint(x,y)===node)return {x,y,id:node.dataset.id};}return null;})()`);
  assert(target,'No visible clickable marker');
  await send('Input.dispatchMouseEvent',{type:'mousePressed',x:target.x,y:target.y,button:'left',clickCount:1});
  await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:target.x,y:target.y,button:'left',clickCount:1});
  assert.equal(await run("document.querySelector('.location-row[aria-current=true]').dataset.id"),target.id);
  const targetRow = dataset.transit.find(x=>x.id===target.id);
  assert.equal(await run("document.querySelector('#detail .detail-metric b').textContent"),targetRow.total.toLocaleString('en-US'));
  assert.equal(await run("document.querySelectorAll('#radius-ring ellipse').length"),1);
  await run("document.getElementById('zoom-in').click()");
  assert.notEqual(await run("document.getElementById('map').getAttribute('viewBox')"),'0 0 740 742');
  await run("document.getElementById('zoom-reset').click()");
  assert.equal(await run("document.getElementById('map').getAttribute('viewBox')"),'0 0 740 742');
  await run("(()=>{const m=document.getElementById('metric');m.value='healthcare';m.dispatchEvent(new Event('change'));const r=document.getElementById('minimum');r.value='20';r.dispatchEvent(new Event('input'));})()");
  const count=dataset.transit.filter(x=>x.healthcare>=20).length;
  assert.equal(await run("document.querySelectorAll('.location-row').length"),count);
  assert.equal(await run("document.querySelectorAll('.poi-marker').length"),count);
  await run("document.getElementById('reset-filters').click()");
  const search=targetRow.id;
  await run(`(()=>{const s=document.getElementById('search');s.value=${JSON.stringify(search)};s.dispatchEvent(new Event('input'));})()`);
  assert.equal(await run("document.querySelectorAll('.location-row').length"),dataset.transit.filter(x=>x.id.includes(search)).length);
  assert.equal(await run("document.querySelector('.location-row[aria-current=true]').dataset.id"),search);
  await run("(()=>{const s=document.getElementById('search');s.value='NOT-A-TRANSIT-LOCATION';s.dispatchEvent(new Event('input'));})()");
  assert.equal(await run("document.querySelectorAll('.poi-marker').length"),0);
  assert.equal(await run("document.getElementById('map-empty').hidden"),false);
  await run("document.getElementById('reset-filters').click()");
  assert.equal(await run("document.querySelectorAll('.poi-marker').length"),dataset.transit.length);
  const second = await run("(()=>{const b=document.querySelectorAll('.location-row')[1];b.focus();return b.dataset.id;})()");
  assert.equal(await run("document.activeElement.dataset.id"),second);
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',text:'\r',unmodifiedText:'\r',windowsVirtualKeyCode:13});
  await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
  assert.equal(await run("document.querySelector('.location-row[aria-current=true]').dataset.id"),second);
  await run("document.getElementById('reset-filters').click();window.scrollTo({top:0,behavior:'instant'})");
  await viewport(390,844,true);
  assert.equal(await run('document.documentElement.scrollWidth <= innerWidth'),true,'Mobile overflow');
  assert.equal(await run("window.getComputedStyle(document.getElementById('explorer-grid')).gridTemplateColumns.split(' ').length"),1);
  await send('Page.reload');await waitFor("document.querySelectorAll('.poi-marker').length > 0 && !document.getElementById('explorer-grid').hidden");
  await checkMapFirst(390,844);
  if(screenshots) await capture('dashboard-mobile.png');
  await checkMobileSelection();
  await viewport(320,700,true);
  assert.equal(await run('document.documentElement.scrollWidth <= innerWidth'),true,'320px overflow');
  await send('Page.reload');await waitFor("document.querySelectorAll('.poi-marker').length > 0 && !document.getElementById('explorer-grid').hidden");
  await checkMapFirst(320,700);
  assert.deepEqual(errors,[]);
  assert.deepEqual(requests.filter(request=>request.status>=400),[],'Unexpected failed resource requests');
  console.log(`PASS: ${dataset.transit.length} markers/rows, actual pointer selection, keyboard selection, zoom, category and threshold filter, ID search, empty state, reset, source time, totals, favicon HTTP 200, desktop/390px/320px layouts; no console errors or failed resources.`);
} finally {
  ws?.close();
  chrome.kill('SIGTERM');
  await new Promise(resolve=>{if(chrome.exitCode!==null)resolve();else chrome.once('exit',resolve);});
  await new Promise(resolve=>server.close(resolve));
  await rm(profile,{recursive:true,force:true});
}
