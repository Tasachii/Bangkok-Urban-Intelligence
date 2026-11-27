// Real browser checks for the standalone citywide atlas, using an isolated profile.
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:http';
import {mkdtemp, readFile, rm, mkdir, writeFile, access} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const docs=path.join(root,'docs/citywide');
const sitePrefix='/bangkok-urban-intelligence/';
const prefix=`${sitePrefix}citywide/`;
const browser=process.env.CHROME_BIN||(process.platform==='darwin'?'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome':'chromium');
const profile=await mkdtemp(path.join(tmpdir(),'bangkok-citywide-'));
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const dataset=JSON.parse(await readFile(path.join(docs,'data/districts.json'),'utf8'));
const allowed=new Map([['',['index.html','text/html']],['index.html',['index.html','text/html']],['styles.css',['styles.css','text/css']],['app.js',['app.js','text/javascript']],['data/districts.json',['data/districts.json','application/json']]]);
const failures=[];
const server=createServer(async(req,res)=>{
  const url=new URL(req.url,'http://localhost');
  if([sitePrefix,`${sitePrefix}index.html`].includes(url.pathname)){res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'}).end(await readFile(path.join(root,'docs/index.html')));return;}
  if(url.pathname==='/bangkok-urban-intelligence/favicon.ico'){res.writeHead(200,{'Content-Type':'image/x-icon'}).end(await readFile(path.join(root,'docs/favicon.ico')));return;}
  const file=url.pathname.startsWith(prefix)&&allowed.get(url.pathname.slice(prefix.length));
  if(!file){failures.push(url.pathname);res.writeHead(404).end();return;}
  res.writeHead(200,{'Content-Type':`${file[1]}; charset=utf-8`}).end(await readFile(path.join(docs,file[0])));
});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const url=`http://127.0.0.1:${server.address().port}${sitePrefix}`;
const chrome=spawn(browser,['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check','--disable-background-networking','--remote-debugging-port=0',`--user-data-dir=${profile}`,'about:blank'],{stdio:'ignore'});
let ws;
try{
  let port;
  for(let i=0;i<100&&!port;i++){try{port=(await readFile(path.join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0];}catch{await sleep(100);}}
  assert(port,'Chrome did not start');
  const page=(await(await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find(p=>p.type==='page');assert(page);
  ws=new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
  let next=1;const pending=new Map(),errors=[];
  ws.addEventListener('message',event=>{const m=JSON.parse(event.data);if(m.id&&pending.has(m.id)){const {resolve,reject}=pending.get(m.id);pending.delete(m.id);if(m.error)reject(new Error(m.error.message));else resolve(m.result);}if(m.method==='Runtime.exceptionThrown')errors.push(m.params.exceptionDetails.text);if(m.method==='Runtime.consoleAPICalled'&&m.params.type==='error')errors.push(m.params.args.map(a=>a.value||a.description).join(' '));});
  const send=(method,params={})=>new Promise((resolve,reject)=>{const id=next++;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
  const run=async expression=>{const result=await send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(result.exceptionDetails)throw new Error(result.exceptionDetails.text);return result.result.value;};
  async function waitFor(expression){for(let i=0;i<80;i++){if(await run(expression))return;await sleep(100);}throw new Error(`Timed out: ${expression}`);}
  async function viewport(width,height){await send('Emulation.setDeviceMetricsOverride',{width,height,deviceScaleFactor:1,mobile:width<768,screenWidth:width,screenHeight:height});await sleep(80);}
  async function screenshot(name){if(!process.argv.includes('--screenshots'))return;const {cssContentSize:s}=await send('Page.getLayoutMetrics');const {data}=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:0,width:s.width,height:s.height,scale:1}});await mkdir(path.join(docs,'images'),{recursive:true});await writeFile(path.join(docs,'images',name),Buffer.from(data,'base64'));}
  async function checkMapFirst(width,height){
    await run("window.scrollTo({top:0,behavior:'instant'})");
    const layout=await run(`(()=>{
      const shapes=[...document.querySelectorAll('.district-shape')].map(p=>p.getBoundingClientRect());
      const top=Math.min(...shapes.map(r=>r.top)), bottom=Math.max(...shapes.map(r=>r.bottom));
      const metric=document.getElementById('metric'),search=document.getElementById('search'),map=document.getElementById('district-map'),kpis=document.querySelector('.kpis');
      return {top,bottom,visible:Math.max(0,Math.min(innerHeight,bottom)-Math.max(0,top)),
        controlsBeforeMap:[metric,search].every(el=>Boolean(el.compareDocumentPosition(map)&Node.DOCUMENT_POSITION_FOLLOWING)&&el.getBoundingClientRect().bottom<=map.getBoundingClientRect().top),
        mapBeforeKpis:Boolean(map.compareDocumentPosition(kpis)&Node.DOCUMENT_POSITION_FOLLOWING)&&map.getBoundingClientRect().bottom<=kpis.getBoundingClientRect().top};
    })()`);
    assert(layout.controlsBeforeMap&&layout.mapBeforeKpis,`Map-first DOM/layout order failed at ${width}px`);
    assert(layout.visible>=(width===390?200:width===320?150:350),`Too little district geometry above the fold at ${width}px: ${layout.visible}`);
    const listFits=await run(`(()=>{
      const list=document.getElementById('district-list'),row=list.querySelector('.district-row'),value=row.querySelector('.metric-value');
      return list.scrollWidth<=list.clientWidth+1&&value.getBoundingClientRect().right<=list.getBoundingClientRect().right;
    })()`);
    assert(listFits,`District ranking clipped at ${width}px`);
    if(process.env.UI_PREVIEW_DIR){
      const {data}=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
      await mkdir(process.env.UI_PREVIEW_DIR,{recursive:true});
      await writeFile(path.join(process.env.UI_PREVIEW_DIR,`atlas-${width}.png`),Buffer.from(data,'base64'));
    }
    console.log(`${width}x${height}: district geometry y=${Math.round(layout.top)}–${Math.round(layout.bottom)}, ${Math.round(layout.visible)}px visible above fold; controls before map, map before totals.`);
  }
  async function checkMobileSelection(){
    const district=dataset.districts.find(d=>d.district_id!==selected.district_id);
    await run("document.getElementById('search').focus()");
    await send('Input.insertText',{text:String(district.district_id)});
    assert.equal(await run("document.querySelectorAll('.district-row').length"),1);
    assert.equal(await run("document.getElementById('detail-title').textContent"),district.name_th);
    await run("document.getElementById('reset').click()");
    assert.equal(await run("document.querySelectorAll('.district-row').length"),50);
    const target=await run(`(()=>{for(const node of document.querySelectorAll('.district-shape:not([aria-pressed=true])')){const r=node.getBoundingClientRect();for(let y=r.top+2;y<r.bottom;y+=3)for(let x=r.left+2;x<r.right;x+=3){if(document.elementFromPoint(x,y)===node)return {x,y,id:node.dataset.id};}}return null;})()`);
    assert(target,'No clickable district on mobile');
    await send('Input.dispatchMouseEvent',{type:'mousePressed',x:target.x,y:target.y,button:'left',clickCount:1});
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:target.x,y:target.y,button:'left',clickCount:1});
    assert.equal(await run("document.querySelector('.district-row[aria-current=true]').dataset.id"),target.id);
  }
  await send('Page.enable');await send('Runtime.enable');await viewport(1440,1080);await send('Page.navigate',{url});
  await waitFor("document.querySelectorAll('.district-shape').length===50 && !document.getElementById('content').hidden");
  assert.equal(await run('location.pathname'),prefix);
  assert.equal(await run("document.querySelectorAll('.district-row').length"),50);
  assert.equal(await run("document.querySelector('a[href=\"../sample.html\"]').pathname"),`${sitePrefix}sample.html`);
  assert.equal(await run("document.getElementById('kpi-poi').textContent"),dataset.metadata.candidate_counts.poi_count.toLocaleString('en-US'));
  assert.equal(await run("document.getElementById('kpi-transit').textContent"),dataset.metadata.candidate_counts.transit_count.toLocaleString('en-US'));
  assert.equal(await run("document.getElementById('snapshot-time').textContent"),dataset.metadata.source.upstream_timestamp_utc.replace('T',' ').replace('Z',''));
  assert.equal(await run('document.documentElement.scrollWidth <= innerWidth'),true);
  const selected=[...dataset.districts].sort((a,b)=>b.poi_density_km2-a.poi_density_km2||a.district_id-b.district_id)[0];
  assert.equal(await run("document.querySelector('.district-row[aria-current=true]').dataset.id"),String(selected.district_id));
  const format=new Intl.NumberFormat('en-US',{maximumFractionDigits:2});
  const coverage=await run("document.querySelector('.coverage-comparison').textContent");
  assert(coverage.includes(`${selected.poi_near_transit_count.toLocaleString('en-US')} within 800 m · ${(selected.poi_count-selected.poi_near_transit_count).toLocaleString('en-US')} beyond`));
  assert(coverage.includes(`All 50 districts: ${format.format(100*dataset.metadata.poi_near_transit_count/dataset.metadata.candidate_counts.poi_count)}%`));
  const values=dataset.districts.map(d=>d.poi_density_km2).sort((a,b)=>a-b);
  assert.equal(await run("document.getElementById('metric-benchmark').textContent"),`Median of 50 districts: ${format.format((values[24]+values[25])/2)} / km²`);
  await checkMapFirst(1440,1080);await screenshot('desktop.png');
  const target=await run(`(()=>{document.getElementById('district-map').scrollIntoView({block:'center',behavior:'instant'});for(const node of document.querySelectorAll('.district-shape')){if(node.dataset.id===${JSON.stringify(String(selected.district_id))})continue;const r=node.getBoundingClientRect();for(let y=r.top+r.height*.1;y<r.bottom;y+=Math.max(2,r.height/8))for(let x=r.left+r.width*.1;x<r.right;x+=Math.max(2,r.width/8))if(document.elementFromPoint(x,y)===node)return {x,y,id:node.dataset.id};}return null;})()`);
  assert(target,'No clickable district');
  await send('Input.dispatchMouseEvent',{type:'mousePressed',x:target.x,y:target.y,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',x:target.x,y:target.y,button:'left',clickCount:1});
  assert.equal(await run("document.querySelector('.district-row[aria-current=true]').dataset.id"),target.id);
  const district=dataset.districts.find(d=>String(d.district_id)===target.id);
  assert.equal(await run("document.getElementById('detail-title').textContent"),district.name_th);
  await run("document.getElementById('zoom-in').click()");assert.notEqual(await run("document.getElementById('district-map').getAttribute('viewBox')"),'0 0 790 660');
  await run("document.getElementById('zoom-reset').click()");assert.equal(await run("document.getElementById('district-map').getAttribute('viewBox')"),'0 0 790 660');
  await run("document.getElementById('show-city').click()");assert.equal(await run("document.querySelectorAll('#city-outline path').length"),1);
  await run("document.getElementById('show-city').click()");assert.equal(await run("document.querySelectorAll('#city-outline path').length"),0);
  await run("(()=>{const m=document.getElementById('metric');m.value='poi_near_transit_pct';m.dispatchEvent(new Event('change'));const range=document.getElementById('minimum');range.value='90';range.dispatchEvent(new Event('input'));})()");
  const count=dataset.districts.filter(d=>d.poi_near_transit_pct>=90).length;
  assert.equal(await run("document.querySelectorAll('.district-row').length"),count);assert.equal(await run("document.querySelectorAll('.district-shape:not(.filtered)').length"),count);
  await run("document.getElementById('reset').click()");
  await run("(()=>{const m=document.getElementById('metric');m.value='healthcare_count';m.dispatchEvent(new Event('change'));const s=document.getElementById('sort');s.value='asc';s.dispatchEvent(new Event('change'));})()");
  const first=[...dataset.districts].sort((a,b)=>a.healthcare_count-b.healthcare_count||a.district_id-b.district_id)[0];assert.equal(await run("document.querySelector('.district-row').dataset.id"),String(first.district_id));
  for(const [key,calculate] of [['poi_outside_transit_count',d=>d.poi_count-d.poi_near_transit_count],['poi_outside_transit_pct',d=>100*(d.poi_count-d.poi_near_transit_count)/d.poi_count],['healthcare_density',d=>d.healthcare_count/d.area_km2],['education_density',d=>d.education_count/d.area_km2]]){
    await run(`document.querySelector(".question-buttons button[data-metric='${key}']").click()`);
    assert.equal(await run("document.getElementById('metric').value"),key);
    const top=[...dataset.districts].sort((a,b)=>calculate(b)-calculate(a)||a.district_id-b.district_id)[0];
    assert.equal(await run("document.querySelector('.district-row').dataset.id"),String(top.district_id));
  }
  await run(`(()=>{const s=document.getElementById('search');s.value=${JSON.stringify(district.name_th)};s.dispatchEvent(new Event('input'));})()`);
  assert.equal(await run("document.querySelectorAll('.district-row').length"),1);assert.equal(await run("document.getElementById('detail-title').textContent"),district.name_th);
  await run("(()=>{const s=document.getElementById('search');s.value='not-a-district';s.dispatchEvent(new Event('input'));})()");assert.equal(await run("document.querySelectorAll('.district-row').length"),0);assert.equal(await run("document.getElementById('map-empty').hidden"),false);
  await run("document.getElementById('reset').click()");
  const id=await run("(()=>{const b=document.querySelectorAll('.district-row')[1];b.focus();return b.dataset.id;})()");
  await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',text:'\r',unmodifiedText:'\r',windowsVirtualKeyCode:13});await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});
  assert.equal(await run("document.querySelector('.district-row[aria-current=true]').dataset.id"),id);
  await run("document.getElementById('reset').click();window.scrollTo({top:0,behavior:'instant'})");
  for(const [w,h] of [[768,1024],[390,844],[320,700]]){await viewport(w,h);assert.equal(await run('document.documentElement.scrollWidth <= innerWidth'),true,`${w}px overflow`);if(w===390||w===320){await send('Page.reload');await waitFor("document.querySelectorAll('.district-shape').length===50 && !document.getElementById('content').hidden");await checkMapFirst(w,h);if(w===390){await screenshot('mobile.png');await checkMobileSelection();}}}
  assert.deepEqual(errors,[]);assert.deepEqual(failures,[]);
  console.log('PASS: root opens atlas, 50 district paths and rows, exact totals/time, derived proximity counts/category density and district median, pointer and keyboard selection, metric/threshold/search/sort/reset, zoom, wider city outline, desktop and 768/390/320 px layouts; no console errors or failed resources.');
}finally{
  ws?.close();chrome.kill('SIGTERM');
  await new Promise(resolve=>{if(chrome.exitCode!==null||chrome.signalCode!==null)resolve();else chrome.once('exit',resolve);});
  await new Promise(resolve=>server.close(resolve));
  await rm(profile,{recursive:true,force:true,maxRetries:8,retryDelay:100});
  await assert.rejects(access(profile),{code:'ENOENT'});
}
