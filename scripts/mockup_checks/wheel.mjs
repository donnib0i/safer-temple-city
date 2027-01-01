// Mouse wheel on the crash maps: node scripts/mockup_checks/wheel.mjs <url> /pasadena/ /temple-city/ ...
import {chromium} from 'playwright-core';
const [,,base,...pages]=process.argv,b=await chromium.launch({channel:'msedge',headless:true});let bad=0;
for(const u of pages){const p=await b.newPage({viewport:{width:1440,height:900}}),errs=[];p.on('pageerror',e=>errs.push(String(e)));await p.goto(base+u);await p.waitForTimeout(2500);
 const at=()=>p.evaluate(()=>[app.map.getZoom(),Math.round(scrollY)]),turn=async(d,n)=>{for(let i=0;i<n;i++){await p.mouse.wheel(0,d);await p.waitForTimeout(350)}return at()};
 const r=await p.evaluate(()=>{const e=app.map.getContainer();e.scrollIntoView({block:'start',behavior:'instant'});scrollBy(0,-100);const q=e.getBoundingClientRect();return [q.x+q.width*.5,q.y+Math.min(q.height,700)*.5]});await p.mouse.move(...r);await p.waitForTimeout(300);
 const a=await at(),i=await turn(-120,4);let o=i,k=0;while(o[1]===a[1]&&k++<30)o=await turn(120,1);await p.waitForTimeout(500);const end=await at();
 const ok={zoomsIn:i[0]>a[0]+.5,pageStill:i[1]===a[1],backToWholeCity:Math.abs(end[0]-a[0])<.6,thenPageScrolls:end[1]>a[1],noErrors:!errs.length};
 const pass=Object.values(ok).every(Boolean);bad+=!pass;console.log(pass?'ok  ':'FAIL',u,JSON.stringify(ok),'zoom',a[0],'>',i[0],'>',end[0],'notches out',k);await p.close()}
await b.close();process.exit(bad?1:0);
