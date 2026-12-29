// interaction checks on every mockup: filters match the data, tap, paging, keyboard, full screen, reduced motion
import {chromium} from 'playwright-core';import {pathToFileURL} from 'url';import path from 'path';
const b=await chromium.launch({channel:'msedge',headless:true});
for(const f of ['a-until-morning','b-the-crossing','c-street-atlas']){const u=pathToFileURL(path.resolve('mockups/'+f+'.html')).href;
 const c=await b.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,deviceScaleFactor:2}),p=await c.newPage();await p.goto(u);await p.waitForTimeout(4300);const r={};
 r.filters=await p.evaluate(()=>{const F=CITY.figures,B={all:0,walkbike:3,after:32,kids:8,seniors:16,dark:64};return Object.keys(B).map(v=>{document.querySelector(`[data-view=${v}]`).click();const s=+document.querySelector('#count b').textContent.replace(/,/g,''),w=CITY.rows.filter(r=>!B[v]||r[3]&B[v]).length;return v+':'+s+(s===w?' ok':' BAD '+w)}).join(' ')});
 await p.click('[data-view=all]');
 const pt=await p.evaluate(()=>{const s=document.getElementById('stage');s.scrollIntoView({block:'center',behavior:'instant'});const q=app.map.getSize(),m=document.getElementById('map').getBoundingClientRect();const c=app.dots.map(d=>app.map.latLngToContainerPoint([d.r[0],d.r[1]])).filter(p=>p.x>q.x*.35&&p.x<q.x*.6&&p.y>q.y*.45&&p.y<q.y*.6)[0];return[m.left+c.x,m.top+c.y]});
 await p.touchscreen.tap(...pt);await p.waitForTimeout(700);r.tap=await p.evaluate(()=>{const e=document.querySelector('.cc'),w=document.querySelector('.leaflet-popup-content-wrapper')?.getBoundingClientRect();return !!e&&document.activeElement===e&&`card ${Math.round(w.width)}x${Math.round(w.height)}`});
 await p.keyboard.press('Escape');await p.waitForTimeout(400);r.esc=await p.evaluate(()=>!document.querySelector('.cc'));
 await p.click('#explore');await p.waitForTimeout(500);r.full=await p.evaluate(()=>document.body.classList.contains('full')&&app.map.dragging.enabled()&&app.map.getSize().y===innerHeight);await p.click('#explore');
 r.small=await p.evaluate(()=>[...document.querySelectorAll('button,header a,.btn')].filter(e=>e.offsetHeight&&(e.offsetHeight<44||e.offsetWidth<44)).length);await c.close();
 const d=await b.newContext({viewport:{width:1280,height:800},reducedMotion:'reduce'}),q=await d.newPage();await q.goto(u);await q.waitForTimeout(700);await q.focus('#map');await q.keyboard.press('Enter');await q.waitForTimeout(300);r.keyEnter=await q.evaluate(()=>!!document.querySelector('.cc'));r.reduced=await q.evaluate(()=>getComputedStyle(document.querySelector('.ease')).opacity==='1');
 const a=await d.newPage();await a.goto(u);await a.waitForTimeout(500);r.redrawMs=await a.evaluate(()=>{const t=performance.now();for(let i=0;i<20;i++)app.redraw();return Math.round((performance.now()-t)/20)});
 console.log(f,JSON.stringify(r));await d.close();}
await b.close();
