// Every page type at phone sizes: sideways overflow, tiny text, small tap targets, zooming inputs, load errors.
// node scripts/mockup_checks/mobile.mjs <shots folder> <base url> 320,390,430,844
import {chromium} from 'playwright-core';
const B=process.argv[3],O=process.argv[2];
const P={home:'/',city:'/temple-city/',irw:'/irwindale/',corners:'/temple-city/corners/',report:'/temple-city/las-tunas-dr-and-rosemead-blvd/',street:null,compare:'/compare/',schools:'/schools/',school:'/schools/willard-f-payne-elementary/',commute:'/commute/',road:'/commute/valley-blvd/',corridor:'/rosemead/corridor/del-mar-ave/',nf:'/404.html'};
const b=await chromium.launch({channel:'msedge',headless:true});
const UA='Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1';
for(const [w,h] of [[320,568],[390,844],[430,932],[844,390]].filter(x=>process.argv[4].split(",").includes(String(x[0])))){
 const c=await b.newContext({viewport:{width:w,height:h},deviceScaleFactor:2,isMobile:true,hasTouch:true,userAgent:UA});
const E=Object.entries(P).filter(([,u])=>u);for(let k=0;k<E.length;k+=2)await Promise.all(E.slice(k,k+2).map(async([n,u])=>{const p=await c.newPage();const er=[];p.on('pageerror',e=>er.push(String(e).slice(0,90)));p.on('requestfailed',r=>er.push('fail '+r.url().slice(-50)));
  await p.goto(B+u,{waitUntil:'load'});await p.waitForTimeout(1200);
  const r=await p.evaluate(()=>{const W=document.documentElement.clientWidth,q=e=>(e.tagName+'.'+(e.className?.baseVal??e.className)+' '+(e.textContent||'').trim().slice(0,28)).replace(/\s+/g,' ');
   const vis=e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();return s.visibility!='hidden'&&s.display!='none'&&r.width>1&&r.height>1};
   const scr=e=>{for(let x=e.parentElement;x;x=x.parentElement){const o=getComputedStyle(x).overflowX;if(o=='auto'||o=='scroll'||o=='hidden'||o=='clip')return true}return false};
   const all=[...document.body.querySelectorAll('*')].filter(vis);
   return{sw:document.documentElement.scrollWidth-W,over:all.filter(e=>e.getBoundingClientRect().right>W+1&&!scr(e)).slice(0,4).map(q),
    tiny:[...new Set(all.filter(e=>[...e.childNodes].some(t=>t.nodeType==3&&t.textContent.trim())&&parseFloat(getComputedStyle(e).fontSize)<12).map(e=>q(e)+' '+getComputedStyle(e).fontSize))].slice(0,5),
    tap:[...new Set(all.filter(e=>e.matches('button,select,input,nav a,a.btn,a.rep,a.more')&&(e.getBoundingClientRect().height<36||e.getBoundingClientRect().width<30)).map(e=>q(e)+' '+Math.round(e.getBoundingClientRect().width)+'x'+Math.round(e.getBoundingClientRect().height)))].slice(0,8),
    inputs:all.filter(e=>e.matches('input[type=search],input[type=text],input:not([type]),select')&&parseFloat(getComputedStyle(e).fontSize)<16).map(q),clip:all.filter(e=>e.matches('h1,h2,h3,button,.nm,.mt,.ct,b')&&e.scrollWidth>e.clientWidth+2&&getComputedStyle(e).display!='inline').slice(0,4).map(q)}});
  await p.screenshot({path:`${O}/${n}-${w}.png`});
  console.log(w,n,JSON.stringify(r),er.length?er:'');await p.close()}));await c.close()}
await b.close();
