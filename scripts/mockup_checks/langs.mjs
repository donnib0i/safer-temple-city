// Translated pages: node scripts/mockup_checks/langs.mjs http://127.0.0.1:8125 <shots folder> xx   (or es vi zh-hant zh-hans)
// Same page in the other language, keyboard, 320 px, crash cards, search boxes, the shared school map, one printed page, no errors.
// Plain street and city names are data and may stay as they are.
// With xx (build with --pseudo) it also proves every word JavaScript writes comes from the catalogue.
import {chromium} from 'playwright-core';
const [,,base,out,...langs]=process.argv,b=await chromium.launch({channel:'msedge',headless:true});let bad=0;
const PAGES={home:'/',city:'/pasadena/',temple:'/temple-city/',schools:'/schools/',school:'/schools/willard-f-payne-elementary/',commute:'/commute/',road:'/commute/valley-blvd/'};
const say=(n,r)=>{const f=Object.entries(r).filter(([,v])=>v===false||(Array.isArray(v)&&v.length));if(f.length)bad++;console.log((f.length?'FAIL ':'ok   ')+n,JSON.stringify(f.length?Object.fromEntries(f):Object.keys(r)))};
const outside=(L,s)=>{if(L!=='xx')return[];let t;while((t=s.replace(/⟦[^⟦⟧]*⟧/g,''))!==s)s=t;return s.match(/[A-Za-z]{2,}/g)||[]};
for(const L of langs)for(const [name,path] of Object.entries(PAGES)){
 const r={},errs=[],c=await b.newContext({viewport:{width:320,height:568},deviceScaleFactor:2,isMobile:true,hasTouch:true}),p=await c.newPage();
 p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>m.type()==='error'&&!/_vercel/.test(m.text()+m.location().url)&&errs.push(m.text()));p.on('response',x=>x.status()>=400&&!/_vercel/.test(x.url())&&errs.push(x.status()+' '+x.url()));
 await p.goto(`${base}${path}`);await p.focus(`.langs a[href="/${L}${path}"]`);await p.keyboard.press('Enter');await p.waitForURL(`**/${L}${path}`);await p.waitForTimeout(1500);
 r.lang=await p.evaluate(()=>document.documentElement.lang===document.querySelector('.langs [aria-current]').hreflang);
 r.fits=await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth);
 r.bar=await p.evaluate(()=>{const a=[...document.querySelectorAll('.langs a')].map(e=>e.getBoundingClientRect());return a.every(x=>x.height>=43.5&&x.width>=30&&x.left>=0&&x.right<=innerWidth)&&(a.length>5||new Set(a.map(x=>x.top)).size===1)});
 r.tiny=await p.evaluate(()=>[...document.querySelectorAll('body *')].filter(e=>[...e.childNodes].some(t=>t.nodeType===3&&t.textContent.trim())&&e.getBoundingClientRect().height>1&&!e.closest('svg,.sr')&&parseFloat(getComputedStyle(e).fontSize)<12).slice(0,4).map(e=>e.outerHTML.slice(0,70)));
 r.leaves=await p.evaluate(L=>[...document.querySelectorAll('a[href^="/"]')].filter(a=>!a.closest('.langs,.ai')&&!a.getAttribute('href').startsWith(`/${L}/`)&&!a.querySelector('.eng')).slice(0,4).map(a=>a.outerHTML.slice(0,90)),L);
 await p.screenshot({path:`${out}/${L}-${name}-320.png`});await p.screenshot({path:`${out}/${L}-${name}-320-full.png`,fullPage:true});
 if(['city','temple','road'].includes(name)){
  const said=[];for(const v of await p.evaluate(()=>[...document.querySelectorAll('[data-view]')].map(x=>x.dataset.view))){await p.evaluate(v=>document.querySelector(`[data-view=${v}]`).click(),v);said.push(await p.textContent('#count'))}
  await p.evaluate(()=>document.querySelector('[data-view=all]').click());
  // one card of every kind there is: every who/collision text, the odd place wordings, then a corner and a school
  const cards=await p.evaluate(()=>{const seen=new Set(),o=[];for(const d of app.dots){const w=CITY.who[d.r[8]],k=w.replace(/\d+/g,'#');const q=/block|end\)|ft of/.test(CITY.places[d.r[5]])?'b':'';if(seen.has(k)&&!q)continue;seen.add(k);app.open(d);const e=document.querySelector('.cc');const h=e.querySelector('h3').textContent,raw=CITY.places[d.r[5]];o.push([h===raw&&!/ block| end\)| ft /.test(raw)?e.innerText.replace(h,''):e.innerText,e.getAttribute('aria-label'),...[...e.querySelectorAll('[aria-label]')].map(x=>x.getAttribute('aria-label')),document.querySelector('.leaflet-popup-close-button').getAttribute('aria-label')].join('\n'))}return o});
  await p.evaluate(()=>app.open(app.dots[0]));await p.waitForTimeout(700);await p.screenshot({path:`${out}/${L}-${name}-320-card.png`});
  await p.evaluate(()=>app.corner(1));await p.waitForTimeout(2200);const corner=await p.evaluate(()=>{const e=document.querySelector('.cc').cloneNode(true),c=CITY.corners[0];e.querySelectorAll('h3,.cc-sev').forEach(x=>{if([c.name,(c.city||'').split(/, | and /).join(', ')].includes(x.textContent))x.remove()});return e.textContent});await p.screenshot({path:`${out}/${L}-${name}-320-corner.png`});
  r.cards=cards.length>3;r.words=outside(L,[...said,...cards].join('\n')).filter(w=>L==='xx'&&w!=='x').slice(0,8);r.corner=outside(L,corner).slice(0,5);
  r.bold=await p.evaluate(()=>!!document.querySelector('#count b'));
  await p.keyboard.press('Escape');await p.click('#explore');r.explore=outside(L,await p.textContent('#explore'));await p.click('#explore');
 }
 if(name==='home'){await p.fill('#q','san g');r.search=await p.evaluate(()=>[...document.querySelectorAll('#list li:not([hidden])')].length===1&&!document.getElementById('pick').hidden);r.pick=(await p.getAttribute('#pick','href'))===`/${L}/san-gabriel/`;r.words=outside(L,(await p.textContent('#pick'))+(await p.textContent('#found')));
  if(L.startsWith('zh')){await p.fill('#q','天普');r.chinese=await p.evaluate(()=>document.querySelectorAll('#list li:not([hidden])').length===1)}}
 if(name==='schools'){await p.fill('#sq','willard payne');r.search=await p.evaluate(()=>document.querySelectorAll('.town li:not([hidden])').length===1);r.words=outside(L,await p.textContent('#sn'));await p.press('#sq','Enter');await p.waitForTimeout(800);r.enter=p.url().includes(`/${L}/schools/willard-f-payne-elementary/`)}
 if(name==='school'){r.map=await p.evaluate(()=>{const u=document.querySelector('.hmap use').getBBox();return u.width>700&&u.height>700});
  await p.emulateMedia({media:'print'});await p.setViewportSize({width:816,height:1056});await p.screenshot({path:`${out}/${L}-school-print.png`,fullPage:true});const pdf=await p.pdf({format:'Letter'});r.onePage=(pdf.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length===1;
  await p.emulateMedia({media:'screen'})}
 r.errors=errs;await c.close();
 {const c=await b.newContext({viewport:{width:1440,height:900}}),p=await c.newPage();await p.goto(`${base}/${L}${path}`);await p.waitForTimeout(3300);r.fitsDesk=await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth);await p.screenshot({path:`${out}/${L}-${name}-1440.png`});await c.close()}
 say(`${L} ${name}`,r)}
await b.close();console.log(bad?bad+' FAILED':'all ok');process.exit(bad?1:0);
