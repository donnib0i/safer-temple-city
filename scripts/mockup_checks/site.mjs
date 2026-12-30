// Safer SGV checks on the built site: node scripts/mockup_checks/site.mjs http://localhost:8123 <out-folder> [slug ...]
// Every page: no console errors, no sideways scroll, no failed requests. City pages also: filter counts = data, tap,
// Escape, layers, heat, full screen, keyboard, reduced motion, tap-target size. One browser, one page at a time.
import {chromium} from 'playwright-core';
const [,,base,out,...slugs]=process.argv;const b=await chromium.launch({channel:'msedge',headless:true});let bad=0;
const PHONE={viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true},DESK={viewport:{width:1440,height:900}};
async function open(o,path){const c=await b.newContext(o),p=await c.newPage(),errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>m.type()==='error'&&errs.push(m.text()));p.on('response',r=>r.status()>=400&&errs.push(r.status()+' '+r.url()));
 await p.goto(base+path);await p.waitForTimeout(3600);return{c,p,errs}}
const say=(n,r)=>{const f=Object.entries(r).filter(([,v])=>v===false||(typeof v==='string'&&v.startsWith('BAD'))||(Array.isArray(v)&&v.length));if(f.length)bad++;console.log((f.length?'FAIL ':'ok   ')+n,JSON.stringify(f.length?Object.fromEntries(f):r))};
const wide=p=>p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth);
const small=p=>p.evaluate(()=>[...document.querySelectorAll('button,a,input,label')].filter(e=>{const r=e.getBoundingClientRect();return r.height&&!e.closest('svg,p,.skip,.sr')&&!e.matches('.leaflet-container a,#layers input,#find label')&&(r.height<43.5||r.width<43.5)}).map(e=>e.outerHTML.slice(0,60)));
async function whole(p,f){const H=await p.evaluate(()=>document.body.scrollHeight);for(let y=0;y<H;y+=600){await p.evaluate(y=>scrollTo({top:y,behavior:'instant'}),y);await p.waitForTimeout(120)}await p.waitForTimeout(1700);await p.evaluate(()=>scrollTo({top:0,behavior:'instant'}));await p.waitForTimeout(300);await p.screenshot({path:f,fullPage:true})}
for(const s of slugs){const r={};
 {const {c,p,errs}=await open(PHONE,s==='home'?'/':`/${s}/`);await p.screenshot({path:`${out}/${s}-phone.png`});r.fits=await wide(p);r.small=await small(p);
 if(s!=='home'){
  r.filters=await p.evaluate(()=>{const B={all:0,walkbike:3,after:32,kids:8,seniors:16,dark:64};const x=Object.keys(B).map(v=>{const b=document.querySelector(`[data-view=${v}]`);if(!b)return CITY.rows.some(r=>r[3]&B[v])?v+' has crashes but no button':'';b.click();const s=+document.querySelector('#count b').textContent.replace(/,/g,''),w=CITY.rows.filter(r=>!B[v]||r[3]&B[v]).length;return s===w&&app.dots.filter(d=>d.on).length===w?'':v+' '+s+'/'+w}).join('');document.querySelector('[data-view=all]').click();return x?'BAD '+x:'match'});
  if(await p.locator('.first button').count()){await p.click('.first button');await p.waitForTimeout(2400);r.corner=await p.evaluate(()=>document.querySelector('.cc h3')?.textContent===CITY.corners[0].name);await p.screenshot({path:`${out}/${s}-phone-corner.png`});await p.keyboard.press('Escape');await p.waitForTimeout(400);r.esc=await p.evaluate(()=>!document.querySelector('.cc'))}
  await p.click('#layersbtn');await p.click('#layers [value=heat]');if(await p.locator('#layers [name=schools]').count())await p.click('#layers [name=schools]');await p.waitForTimeout(200);await p.screenshot({path:`${out}/${s}-phone-layers.png`});await p.keyboard.press('Escape');r.panelEsc=await p.evaluate(()=>document.getElementById('layers').hidden&&document.activeElement.id==='layersbtn');
  await p.evaluate(()=>app.city());await p.waitForTimeout(1500);await p.screenshot({path:`${out}/${s}-phone-heat.png`});
  await p.click('#layersbtn');await p.click('#layers [value=lights]');await p.keyboard.press('Escape');
  await p.click('#explore');await p.waitForTimeout(500);r.full=await p.evaluate(()=>document.body.classList.contains('full')&&app.map.dragging.enabled()&&app.map.getSize().y===innerHeight);
  const pt=await p.evaluate(()=>{const q=app.map.getSize();const c=app.dots.map(d=>({d,p:app.map.latLngToContainerPoint([d.r[0],d.r[1]])})).filter(({d,p})=>p.x>70&&p.x<q.x-80&&p.y>190&&p.y<q.y-120&&d.spot.length===1&&![...app.corners,...app.schools].some(m=>{const t=app.map.latLngToContainerPoint([m.o.lat,m.o.lon]);return Math.hypot(t.x-p.x,t.y-p.y)<45}))[0];return c?[c.p.x,c.p.y]:null});
  if(pt){await p.touchscreen.tap(...pt);await p.waitForTimeout(700);r.tap=await p.evaluate(()=>{const e=document.querySelector('.cc');return !!e&&document.activeElement===e});await p.keyboard.press('Escape');await p.waitForTimeout(300)}else r.tap='no clear dot';
  await p.keyboard.press('Escape');await p.waitForTimeout(300);r.fullEsc=await p.evaluate(()=>!document.body.classList.contains('full'))}
 else{await p.fill('#q','san g');await p.waitForTimeout(200);r.search=await p.evaluate(()=>[...document.querySelectorAll('#list li:not([hidden]) b')].map(e=>e.textContent).join()==='San Gabriel');await p.screenshot({path:`${out}/home-phone-search.png`});await p.fill('#q','zzz');r.empty=await p.evaluate(()=>!document.getElementById('none').hidden);await p.fill('#q','')}
 await whole(p,`${out}/${s}-phone-full.png`);r.errors=errs;await c.close()}
 {const {c,p,errs}=await open(DESK,s==='home'?'/':`/${s}/`);await p.screenshot({path:`${out}/${s}-desk.png`});r.fitsDesk=await wide(p);await whole(p,`${out}/${s}-desk-full.png`);r.errorsDesk=errs;await c.close()}
 {const {c,p,errs}=await open({viewport:{width:1280,height:800},reducedMotion:'reduce'},s==='home'?'/':`/${s}/`);
 if(s!=='home'){await p.focus('#map');await p.keyboard.press('Enter');await p.waitForTimeout(400);r.keyEnter=await p.evaluate(()=>!!document.querySelector('.cc'));await p.keyboard.press('Escape');r.reduced=await p.evaluate(()=>getComputedStyle(document.querySelector('.ease')).opacity==='1');r.redrawMs=await p.evaluate(()=>{const t=performance.now();for(let i=0;i<10;i++)app.redraw();return Math.round((performance.now()-t)/10)})}
 else{await p.fill('#q','el monte');await p.keyboard.press('Enter');await p.waitForTimeout(800);r.enter=p.url().endsWith('/el-monte/')}
 r.errorsKeys=errs;await c.close()}
 say(s,r)}
await b.close();console.log(bad?bad+' FAILED':'all ok');process.exit(bad?1:0);
