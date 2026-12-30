import {chromium} from 'playwright-core';const B=process.argv[2];
const b=await chromium.launch({channel:'msedge',headless:true});
for(const s of ['pasadena','el-monte','san-marino']){const c=await b.newContext({viewport:{width:390,height:844},deviceScaleFactor:3,isMobile:true,hasTouch:true});const p=await c.newPage();let bytes=0,crash=0;p.on('crash',()=>crash=1);
 const d=await c.newCDPSession(p);await d.send('Network.enable');d.on('Network.loadingFinished',e=>bytes+=e.encodedDataLength);await d.send('Emulation.setCPUThrottlingRate',{rate:4});
 const t=Date.now();await p.goto(`${B}/${s}/`);await p.waitForTimeout(1500);const load=Date.now()-t-1500;
 await p.tap('#explore');await p.waitForTimeout(700);
 let worst=0;for(let i=0;i<4;i++){const t0=Date.now();await p.evaluate(i=>{const x=document.querySelectorAll('.chips button');x[i%x.length].click();return new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))},i+1);worst=Math.max(worst,Date.now()-t0)}
 await d.send('HeapProfiler.collectGarbage');const h=await d.send('Runtime.getHeapUsage');
 const cv=await p.evaluate(()=>[...document.querySelectorAll('canvas')].reduce((a,c)=>a+c.width*c.height*4,0)/1e6);
 console.log(s,{KB:Math.round(bytes/1024),loadMs:load,filterMs:worst,heapMB:Math.round(h.usedSize/1e6),canvasMB:Math.round(cv),domNodes:await p.evaluate(()=>document.querySelectorAll('*').length),crash});await c.close()}
await b.close();
