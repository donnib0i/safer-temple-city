import {chromium} from 'playwright-core';import {pathToFileURL} from 'url';import path from 'path';
const [,,root,out,...only]=process.argv;const b=await chromium.launch({channel:'msedge',headless:true});
const files={a:'a-until-morning',b:'b-the-crossing',c:'c-street-atlas'};
await Promise.all(Object.entries(files).filter(([k])=>!only.length||only.includes(k)).flatMap(([k,f])=>[['phone',{viewport:{width:390,height:844},deviceScaleFactor:2,isMobile:true,hasTouch:true}],['desk',{viewport:{width:1440,height:900}}]].map(async([n,o])=>{
 const c=await b.newContext(o),p=await c.newPage(),errs=[];p.on('pageerror',e=>errs.push(e.message));p.on('console',m=>m.type()==='error'&&errs.push(m.text()));
 await p.goto(pathToFileURL(path.resolve(root,f+'.html')).href);await p.waitForTimeout(4600);await p.screenshot({path:`${out}/${k}-${n}-1hero.png`});
 const over=await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
 await p.evaluate(()=>{const a=window.app;a.corner(CITY.corners[0].name)});await p.waitForTimeout(2600);await p.screenshot({path:`${out}/${k}-${n}-2card.png`});
 const card=await p.evaluate(()=>document.querySelector('.cc')?.innerText.replace(/\n+/g,' | '));
 await p.keyboard.press('Escape');
 const H=await p.evaluate(()=>document.body.scrollHeight);for(let y=0;y<H;y+=500){await p.evaluate(y=>scrollTo({top:y,behavior:'instant'}),y);await p.waitForTimeout(180)}
 await p.waitForTimeout(n==='desk'?5000:5000);await p.evaluate(()=>{app.city();scrollTo({top:0,behavior:'instant'})});await p.waitForTimeout(1800);
 await p.screenshot({path:`${out}/${k}-${n}-3full.png`,fullPage:true});
 console.log(k,n,'height',H,'overflow',over,'errors',errs,'card:',card);await c.close();})));await b.close();
