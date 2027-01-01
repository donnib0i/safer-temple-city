// Printed school handouts fit one sheet: node scripts/mockup_checks/onepage.mjs <url> <site folder> <how many of the longest pages> es vi
import {chromium} from 'playwright-core';import fs from 'fs';
const [,,base,dir,n,...langs]=process.argv,b=await chromium.launch({channel:'msedge',headless:true});const jobs=[];
for(const L of langs){const d=L==='en'?`${dir}/schools`:`${dir}/${L}/schools`;
 const all=fs.readdirSync(d,{withFileTypes:true}).filter(e=>e.isDirectory()).map(e=>{const t=fs.readFileSync(`${d}/${e.name}/index.html`,'utf8');return [e.name,t.slice(t.indexOf('class="sheet"')).replace(/<svg[\s\S]*?<\/svg>/g,'').replace(/<[^>]*>/g,'').length]}).sort((a,b)=>b[1]-a[1]).slice(0,+n);
 jobs.push(...all.map(x=>(L==='en'?'':'/'+L)+`/schools/${x[0]}/`))}
const bad=[],total=jobs.length;await Promise.all([1,2].map(async()=>{const p=await b.newPage();await p.goto(base+"/schools/",{waitUntil:"networkidle"});for(let j;j=jobs.shift();){await p.goto(base+j,{waitUntil:'networkidle'});if(!await p.evaluate(()=>[...document.styleSheets].length)){jobs.push(j);continue}await p.evaluate(()=>document.fonts.ready);const f=await p.pdf({preferCSSPageSize:true,format:'Letter'});const k=(f.toString('latin1').match(/\/Type\s*\/Page[^s]/g)||[]).length;if(k!==1)bad.push(j+' '+k)}}));
await b.close();console.log(`${total} handouts, ${bad.length} over one page`,bad.slice(0,8));process.exit(bad.length?1:0);
