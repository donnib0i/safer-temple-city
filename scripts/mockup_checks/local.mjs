// Safer SGV school + road page checks on the built site (serve it first, see README):
//   node scripts/mockup_checks/local.mjs http://127.0.0.1:8123 <out-folder> schools/<slug> commute/<slug> schools commute ...
// Each page at 390px and desktop: no sideways scroll, no console errors or failed requests, tap targets, reduced motion.
// Schools also: prints on one page, the print sheet shows the map. Roads also: filter counts = data, corner button, Escape, keyboard.
import {chromium} from 'playwright-core';
import {mkdirSync} from 'node:fs';
const [,,base,out,...pages]=process.argv;mkdirSync(out,{recursive:true});const b=await chromium.launch({channel:'msedge',headless:true});let bad=0;
const PHONE={viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true},DESK={viewport:{width:1440,height:900}};
async function open(o,path){const c=await b.newContext(o),p=await c.newPage(),errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>m.type()==='error'&&errs.push(m.text()));p.on('response',r=>r.status()>=400&&errs.push(r.status()+' '+r.url()));
 await p.goto(base+'/'+path+'/');await p.waitForTimeout(path.startsWith('commute/')?3300:500);return{c,p,errs}}
const wide=p=>p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth||'BAD '+document.documentElement.scrollWidth+' '+[...document.querySelectorAll('main *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1&&!e.closest('svg,.chips,.leaflet-container')).slice(0,3).map(e=>e.className||e.tagName));
const small=p=>p.evaluate(()=>[...document.querySelectorAll('button,a,input,select,summary')].filter(e=>{const r=e.getBoundingClientRect();return r.height&&!e.closest('svg,.skip,.sr,.sheet')&&!e.matches('.leaflet-container a,#layers input')&&(r.height<43.5||r.width<40)}).map(e=>e.outerHTML.slice(0,60)));
async function whole(p,f){const H=await p.evaluate(()=>document.body.scrollHeight);for(let y=0;y<H;y+=600){await p.evaluate(y=>scrollTo({top:y,behavior:'instant'}),y);await p.waitForTimeout(80)}await p.waitForTimeout(1200);await p.evaluate(()=>scrollTo({top:0,behavior:'instant'}));await p.waitForTimeout(200);await p.screenshot({path:f,fullPage:true})}
for(const s of pages){const r={},f=out+'/'+s.replace('/','-');
 {const {c,p,errs}=await open(PHONE,s);await p.screenshot({path:f+'-phone.png'});r.fits=await wide(p);r.small=await small(p);
  if(s.startsWith('commute/')){
   r.filters=await p.evaluate(()=>{const B={all:0,am:128,pm:256,walkbike:3,dark:64};const x=Object.keys(B).map(v=>{document.querySelector(`[data-view=${v}]`).click();const s=+document.querySelector('#count b').textContent.replace(/,/g,''),w=CITY.rows.filter(r=>!B[v]||r[3]&B[v]).length;return s===w&&app.dots.filter(d=>d.on).length===w?'':v+' '+s+'/'+w}).join('');document.querySelector('[data-view=all]').click();return x?'BAD '+x:'match'});
   await p.click('#corners li:first-child button');await p.waitForTimeout(2300);r.corner=await p.evaluate(()=>document.querySelector('.cc h3')?.textContent===CITY.corners[0].name);await p.screenshot({path:f+'-phone-corner.png'});
   await p.keyboard.press('Escape');await p.waitForTimeout(400);r.esc=await p.evaluate(()=>!document.querySelector('.cc'));await p.evaluate(()=>app.city());await p.waitForTimeout(1400)}
  if(s==='schools'){await p.fill('#sq','payne');r.search=await p.evaluate(()=>[...document.querySelectorAll('.town:not([hidden]) li:not([hidden])')].length===1&&document.querySelector('#sn').textContent==='1 school');await p.fill('#sq','');await p.selectOption('#sc','azusa');r.city=await p.evaluate(()=>[...document.querySelectorAll('.town:not([hidden])')].map(e=>e.id).join()==='azusa');await p.screenshot({path:f+'-phone-azusa.png'});await p.fill('#sq','zzz');r.empty=await p.evaluate(()=>!document.getElementById('none').hidden);await p.fill('#sq','');await p.selectOption('#sc','');
   await p.goto(base+'/schools/#el-monte');await p.reload();await p.waitForTimeout(300);r.hash=await p.evaluate(()=>document.querySelector('#sc').value==='el-monte'&&document.querySelectorAll('.town:not([hidden])').length===1);await p.goto(base+'/schools/');await p.waitForTimeout(300)}
  const sh=p.locator('[data-share]').first();if(await sh.count()){await c.grantPermissions(['clipboard-read','clipboard-write']);await p.evaluate(()=>{delete Navigator.prototype.share});await sh.click();await p.waitForTimeout(200);r.copied=(await p.locator('[data-said]').first().textContent())==='Link copied'&&(await p.evaluate(()=>navigator.clipboard.readText()))===p.url()}
  await whole(p,f+'-phone-full.png');r.errors=errs;await c.close()}
 {const {c,p,errs}=await open(DESK,s);await p.screenshot({path:f+'-desk.png'});r.fitsDesk=await wide(p);if(s==='schools'||s==='commute')r.rows=await p.evaluate(()=>[...document.querySelectorAll('.picks li')].every(e=>e.offsetWidth>300&&e.querySelector('.ct').getBoundingClientRect().left>e.querySelector('b').getBoundingClientRect().left+150));await whole(p,f+'-desk-full.png');
  if(s.startsWith('schools/')){const pdf=await p.pdf({preferCSSPageSize:true,path:f+'-print.pdf'});r.printPages=(pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length;if(r.printPages!==1)r.onePage=false;
   await p.emulateMedia({media:'print'});await p.setViewportSize({width:729,height:970});await p.screenshot({path:f+'-print.png'})}
  r.errorsDesk=errs;await c.close()}
 {const {c,p,errs}=await open({viewport:{width:1280,height:800},reducedMotion:'reduce'},s);await p.keyboard.press('Tab');r.skip=await p.evaluate(()=>document.activeElement.className==='skip');
  if(s.startsWith('commute/')){await p.focus('#map');await p.keyboard.press('Enter');await p.waitForTimeout(400);r.keyEnter=await p.evaluate(()=>!!document.querySelector('.cc'));r.reduced=await p.evaluate(()=>getComputedStyle(document.querySelector('.ease')).opacity==='1')}
  r.errorsKeys=errs;await c.close()}
 const no=Object.entries(r).filter(([,v])=>v===false||(typeof v==='string'&&v.startsWith('BAD'))||(Array.isArray(v)&&v.length));if(no.length)bad++;console.log((no.length?'FAIL ':'ok   ')+s,JSON.stringify(no.length?Object.fromEntries(no):r))}
await b.close();console.log(bad?bad+' FAILED':'all ok');process.exit(bad?1:0);
