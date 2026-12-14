
// ---------- views ----------
const planStr=pe=>{const c=CAT[pe.ex],u=c[1]==='hold'?' s':'',r=pe.reps[0]===pe.reps[1]?pe.reps[0]:pe.reps[0]+'–'+pe.reps[1];
 const w=pe.weight_kg!=null?(Array.isArray(pe.weight_kg)?pe.weight_kg.join('–'):pe.weight_kg)+' kg'+(c[2]==='hand'?'/hand':'')+(c[1]==='rw'&&c[2]==='total'?' total':''):'BW';return pe.sets+' × '+r+u+' · '+w+(pe.per_side?' · each side':'')};
// Exercise name with the ab roller variant label (Sage §A2)
const exLabel=e=>CAT[e.ex][0]+(e.var&&ABVAR[e.var]?' · '+ABVAR[e.var]:'');
const dayDone=ds=>{const a=sess().find(s=>s.date===ds&&s.session!=='baseline'),c=kind('cardio').find(x=>x.date===ds);return a||c};
function weekCells(){const m=nowDate();m.setDate(m.getDate()-((m.getDay()+6)%7));const wk=planFor(iso(m));return Array.from({length:7},(_,i)=>{const d=new Date(m);d.setDate(m.getDate()+i);const ds=iso(d),k=DOW[d.getDay()],x=dayDone(ds),today=ds===iso(nowDate());let st='';
 if(x){st='done';const day=wk.days[k]||{};if(x.ex&&day.exercises&&x.ex.reduce((a,e)=>a+e.sets.length,0)<day.exercises.reduce((a,e)=>a+e.sets,0))st='part';if(x.duration_min&&x.duration_min<24&&x.mode)st='part'}
 return{ds,l:DN[d.getDay()][0],st,today,fl:x&&x.warmup&&x.warmup.status==='done'}})}
function streak(){let n=0;const d=nowDate();if(dayDone(iso(d)))n++;for(d.setDate(d.getDate()-1);;d.setDate(d.getDate()-1)){if(iso(d)<'2026-12-14')break;if(dayDone(iso(d)))n++;else break}return n}
const weekHtml=()=>'<div class="week" role="list" aria-label="This week">'+weekCells().map(c=>'<div class="wd '+c.st+(c.today?' today':'')+'" role="listitem" aria-label="'+c.ds+' '+(c.st||'none')+'"><span>'+c.l+'</span><i>'+(c.st==='done'?ic('i-check',20):'')+'</i>'+(c.fl?'<b></b>':'')+'</div>').join('')+'</div>';
function vToday(){const k=S.day,wk=planFor(iso(nowDate())),day=wk.days[k]||PLAN.days[k],isC=!!day.cardio,chg=new Set((wk.diff[k]||[]).map(x=>x.ex)),abs=abState(),abt=abPass(abs),dr=S.draft,exs=day.exercises||[],last=sess().filter(s=>s.session!=='baseline').pop();
 let h='<div class="scr">'+hdr('Today',fd(iso(nowDate())),conn());
 if(wk.weekNo)h+='<button class="chip wk" data-a="wkopen" aria-haspopup="dialog">'+esc(wkTxt(wk))+ic('i-chev',16)+'</button>';
 const rir=wk.deload?'<div class="sm rir">RIR 2–3 · stay 2–3 reps from failure</div>':'';
 if(dr)h+='<div class="banner" role="alert">'+ic('i-alert',24)+'<div class="sp"><b>Unfinished '+esc(snm(dr.wo.session))+'</b><span class="sm">Saved on this phone · '+Math.max(1,Math.round((clk()-dr.at)/60000))+' min ago</span></div><button data-a="resume">Resume</button><button class="g" data-a="discard">Discard</button></div>';
 if(isC){const c=day.cardio;h+='<div class="dark hero"><div class="cap">'+esc(snm(day.session))+' · cardio</div><h2>'+(c.mode==='intervals'?'Jog / walk intervals':c.mode==='easy_walk'?'Easy walk':'Incline walk')+'</h2><div class="mut sm" style="color:#9CA3AF">'+c.duration_min+' min · '+c.speed_kmh.join('–')+' km/h · '+c.incline_pct.join('–')+' % incline</div><div class="tiles">'+tile(c.mode==='intervals'?'ex-treadmill-run':'ex-treadmill',56)+'</div><button class="btn" data-a="tab" data-v="cardio">Log cardio</button></div>'}
 else{const est=Math.round(exs.reduce((a,e)=>a+e.sets*(e.rest_s+40)/60,0)/5)*5,bs=exs.map(e=>[e,bump(e)]).filter(x=>x[1]);
  h+='<div class="dark hero"><div class="cap">'+esc(snm(day.session))+' · '+DN[DOW.indexOf(k)]+'</div><h2>'+exs.length+' exercises</h2><div class="sm" style="color:#9CA3AF">~'+est+' min + 10 min flexibility</div>'+rir+'<div class="tiles">'+exs.map(e=>tile(CAT[e.ex][4],48)).join('')+'</div>'+(bs.length?'<div style="margin:-4px 0 14px;display:flex;gap:6px;flex-wrap:wrap">'+bs.map(x=>'<span class="badge">'+ic('i-bolt',14)+CAT[x[0].ex][0].split(' ').slice(-2).join(' ')+' · '+x[1].replace('Ready to bump ','').replace('Ready: ','')+'</span>').join('')+'</div>':'')+'<button class="btn" data-a="start">Start Workout</button></div>'}
 h+='<div class="card sec"><div class="row"><h2 class="sp">This week</h2><span class="pill">Streak '+streak()+'</span></div>'+weekHtml()+'<div style="height:14px"></div></div>'+abCard(false);
 if(!isC)h+='<div class="card sec"><h2>Plan</h2>'+exs.map(e=>'<div class="ex">'+tile(CAT[e.ex][4])+'<div class="sp"><b>'+exLabel(e)+(dis(e.ex)?' (disabled)':'')+'</b><small>'+planStr(e)+(e.ss?' · superset':'')+(chg.has(e.ex)&&!e.lad?' · <span class="tag">Changed</span>':'')+'</small>'+(e.lad&&abt?'<span class="badge" style="height:22px;font-size:12px;margin-top:4px">'+abt+'</span>':'')+(bump(e)?'<span class="badge" style="height:22px;font-size:12px;margin-top:4px">'+bump(e)+'</span>':'')+'</div><small style="text-align:right;white-space:nowrap">↻ '+lastTxt(e.ex)+'</small></div>').join('')+'</div>';
 if(last)h+='<div class="card sec"><div class="cap">Last session</div><div class="row" style="margin-top:6px"><h2 class="sp">'+esc(SN[last.session]||last.session||'')+'</h2><span class="mut sm">'+esc(fd(last.date))+'</span></div><div class="mut sm" style="margin-top:4px">'+last.ex.length+' exercises · '+nf(volume(last))+' kg · '+esc(last.duration_min)+' min · RPE '+esc(last.effort_rpe||'–')+'</div></div>';
 if(!isC)h+='<button class="btn out sec" style="margin-top:16px" data-a="tab" data-v="cardio">Log cardio instead</button>';
 return h+'</div>'+tabs()}
function topBar(){const{w,st,pe}=cur(),n=w.steps.length,d=S.screen==='rest'?w.si+1:w.si,pct=Math.round(d/n*100);
 return '<div class="top"><span class="setc" aria-label="Set">'+(st.s+1)+'/'+pe.sets+'</span><div class="pbar" role="progressbar" aria-valuenow="'+pct+'" aria-valuemin="0" aria-valuemax="100"><i style="width:'+pct+'%"></i><b>'+pct+'%</b><span class="tile" style="left:max('+pct+'%,84px)">'+ic(CAT[pe.ex][4],16,'ic')+'</span></div><span class="el" id="el">'+mmss(elapsed())+'</span><button class="xb" data-a="quit" aria-label="Close workout">'+ic('i-x',26)+'</button></div>'}
const wpills=(sel,ix)=>'<div class="wts" role="group" aria-label="Weight in kg">'+[5,10,15,20,25].map(v=>'<button data-a="wt" data-v="'+v+'" data-i="'+ix+'" aria-pressed="'+(sel===v)+'">'+v+'</button>').join('')+'<button data-a="cust" data-i="'+ix+'" aria-label="Custom weight" aria-pressed="'+([5,10,15,20,25].indexOf(sel)<0)+'">…</button></div>'+((S.wo.cust[ix]||[5,10,15,20,25].indexOf(sel)<0)?'<div class="cust"><button data-a="cw" data-v="-0.5" data-i="'+ix+'" aria-label="Minus 0.5 kg">'+ic('i-minus',24)+'</button><span>'+fk(sel)+' kg</span><button data-a="cw" data-v="0.5" data-i="'+ix+'" aria-label="Plus 0.5 kg">'+ic('i-plus',24)+'</button></div>':'');
function vActive(){const{w,st,pe,ex}=cur(),c=CAT[ex],t=c[1],tg=target(pe,st.s),bp=bump(pe),wk=w.wt[st.e],pb=best(ex);
 let ss='';if(pe.ss){const o=w.exs.filter(e=>e.ss===pe.ss);ss='<div class="ss"><span class="pill" style="background:#fff">'+ic('i-bolt',14)+'Superset '+(pe.ex===o[0].ex?'A':'B')+' ⇄ '+(pe.ex===o[0].ex?'B':'A')+'</span></div>'}
 const big=t==='rw'?'<span>'+fk(wk)+'</span><small>kg</small><span style="font-size:36px;color:#9CA3AF">×</span><span>'+tg+'</span>':t==='hold'?'<span id="hold">'+(S.hold?mmss(Math.max(0,(S.hold-clk())/1000)):tg)+'</span><small>s</small>':'<span>'+tg+'</span><small>x</small>';
 const rg=pe.reps[0]===pe.reps[1]?pe.reps[0]:pe.reps[0]+'–'+pe.reps[1];
 return '<div class="full">'+topBar()+'<div class="stage">'+ss+'<svg class="ic" style="width:auto;height:min(30dvh,250px);aspect-ratio:1"><use href="#'+c[4]+'"/></svg></div>'+
 '<div class="sheet"><div class="row"><h2 class="sp">'+exLabel(pe)+'</h2>'+(pe.per_side?'<span class="badge">Each side</span>':'')+'</div>'+(w.deload?'<div class="sm rir" style="margin-top:6px">RIR 2–3 · stay 2–3 reps from failure</div>':'')+(bp?'<div style="margin-top:6px"><span class="badge">'+ic('i-bolt',14)+bp+'</span></div>':'')+
 '<div class="tgt">'+big+'</div><div class="meta"><span>Range '+rg+(t==='hold'?' s':'')+'</span>'+(pb?'<span class="pb">'+ic('i-star',18)+' '+pbTxt(ex)+'</span>':'')+'<span>'+ic('i-redo',16)+' '+lastTxt(ex)+'</span>'+(c[2]==='hand'?'<span>per hand</span>':'')+'</div>'+
 (t==='rw'?wpills(wk,st.e):'')+(t==='hold'?'<button class="btn sec2" style="background:var(--d2);margin-bottom:12px;height:48px" data-a="hold">'+(S.hold?'Stop timer':'▶ Start '+tg+' s timer')+'</button>':'')+
 '<button class="btn" data-a="done" aria-label="Complete set">'+ic('i-check',34)+'</button></div></div>'}
const picker=(i)=>{const w=S.wo,st=w.steps[i],pe=w.exs[st.e],t=CAT[pe.ex][1],r=w.log[st.e][st.s],v=t==='hold'?r.duration_sec:r.reps,[lo,hi]=pe.reps;let vals=[];
 if(t==='hold'){for(let x=Math.max(5,lo-20);x<=hi+20;x+=5)vals.push(x)}else for(let x=Math.max(0,lo-3);x<=hi+3;x++)vals.push(x);
 if(vals.indexOf(v)<0){vals.push(v);vals.sort((a,b)=>a-b)}
 return '<div class="picker" role="group" aria-label="'+(t==='hold'?'Seconds held':'Reps done')+'">'+vals.map(x=>'<button data-a="pick" data-v="'+x+'" data-i="'+i+'" aria-pressed="'+(x===v)+'">'+x+'</button>').join('')+'</div>'};
// Slice 5 L/R logging (Sage §B, Wren §2): Left/Right pickers, Right follows Left until touched.
const lrRows=i=>{const w=S.wo,st=w.steps[i],pe=w.exs[st.e],r=w.log[st.e][st.s],[lo,hi]=pe.reps,on=(w.lr||{})[pe.ex]!==false,fol=!(w.rt||{})[i];
 const chip='<div class="lrh"><button class="chip" data-a="lrtg" data-i="'+i+'" aria-pressed="'+on+'" aria-label="Log left and right separately, '+(on?'on':'off')+'">L/R</button></div>';
 if(!on)return chip+picker(i);
 const row=(sd,l,v)=>{const vals=[];for(let x=Math.max(0,lo-3);x<=hi+3;x++)vals.push(x);if(vals.indexOf(v)<0){vals.push(v);vals.sort((a,b)=>a-b)}
  return '<div class="lrr"><span>'+l+'</span><div class="picker lp" role="group" aria-label="'+l+' reps'+(sd==='r'&&fol?', Right follows Left':'')+'">'+vals.map(x=>'<button data-a="pick" data-sd="'+sd+'" data-v="'+x+'" data-i="'+i+'" aria-pressed="'+(x===v)+'">'+x+'</button>').join('')+'</div></div>'};
 return chip+row('l','Left',r.reps_l)+row('r','Right',r.reps_r)};
// Ladder sets only: Clean reps / Form broke (Wren §1.6)
const cleanSeg=i=>{const w=S.wo,st=w.steps[i],ok=w.log[st.e][st.s].clean!==false,b=(v,on,t,c)=>'<button role="radio" data-a="clean" data-v="'+v+'" data-i="'+i+'" aria-checked="'+on+'" aria-pressed="'+on+'"'+(c?' class="'+c+'"':'')+'>'+t+'</button>';
 return '<div class="seg cl" role="radiogroup" aria-label="Form">'+b(1,ok,'✓ Clean reps')+b(0,!ok,'✗ Form broke','brk')+'</div>'+(ok?'':'<div class="mut sm" style="margin-top:6px">Doesn’t count toward passing the level.</div>')};
const setTxt=(t,s)=>(t==='hold'?s.duration_sec+'s':lrTxt(s)||s.reps+'x')+(s.clean===false?' <i class="mut">form broke</i>':'');
function vRest(){const{w,st,pe}=cur(),fin=w.si>=w.steps.length-1,nx=w.steps[w.si+1],npe=nx&&w.exs[nx.e],nex=npe&&npe.ex,pend=w.pend;
 let nxt;if(fin)nxt='<div class="cap">Next:</div><div class="row" style="gap:16px;margin-top:8px">'+tile('fx-hamstring',72)+'<div class="sp"><h1 style="margin:0">Cool-down</h1><div class="mut">'+PL().blocks.cooldown.length+' stretches · 5–10 min</div></div></div>';
 else nxt='<div class="cap">Next:</div><div class="row" style="gap:16px;margin:8px 0 14px">'+tile(CAT[nex][4],72)+'<div class="sp"><h1 style="margin:0;font-size:26px">'+CAT[nex][0]+'</h1><div class="mut">'+(nx.e===st.e?'Set '+(nx.s+1)+' of '+npe.sets:'Set 1 of '+npe.sets)+' · '+(npe.reps[0]===npe.reps[1]?npe.reps[0]:npe.reps.join('–'))+(CAT[nex][1]==='hold'?' s':' reps')+'</div></div></div><div class="row" style="gap:20px;font-weight:700"><span>'+ic('i-star',20)+' '+pbTxt(nex)+'</span><span class="mut">'+ic('i-redo',18)+' '+lastTxt(nex)+'</span></div>';
 const prompt=pend.length>1?'How many did you do?':'How '+(CAT[pe.ex][1]==='hold'?'long did you hold the ':'many ')+CAT[pe.ex][0]+(CAT[pe.ex][1]==='hold'?'':' did you do')+'?';
 return '<div class="full">'+topBar()+'<div class="nx">'+nxt+'</div><div class="sheet" style="padding-top:16px"><button class="xb mute" data-a="mute" aria-pressed="'+S.mute+'" aria-label="'+(S.mute?'Unmute alert sound':'Mute alert sound')+'">'+ic(S.mute?'i-bellx':'i-bell',24)+'</button>'+
 (fin?'<div class="cd" style="font-size:44px;margin:6px 0 14px">Last set done<small>NICE WORK</small></div><button class="skip go" data-a="next">COOL-DOWN</button>':
 '<div class="cd" id="rest" style="margin-top:0">'+Math.max(0,Math.ceil((w.restEnd-clk())/1000))+'<small>SECONDS REST</small></div><button class="skip'+(w.restEnd<=clk()?' go':'')+'" id="skip" data-a="next">'+(w.restEnd<=clk()?'NEXT SET':'SKIP REST')+'</button>')+
 '<div class="pr">'+esc(prompt)+'</div>'+pend.map(i=>{const s2=w.steps[i],e2=w.exs[s2.e];return (pend.length>1?'<div class="lbl">'+CAT[e2.ex][0]+' · set '+(s2.s+1)+'</div>':'')+(isLR(e2.ex)&&CAT[e2.ex][1]!=='hold'?lrRows(i):picker(i))+(e2.lad?cleanSeg(i):'')+(CAT[e2.ex][1]==='rw'?wpills(w.log[s2.e][s2.s].weight_kg,s2.e+'.'+s2.s):'')}).join('')+'</div></div>'}
// ---------- guided warm-up / cool-down (hardware item 3) ----------
// One ordered list of steps per block; a per-side timed item becomes one step per side, in SIDE_ORDER.
const SIDE_ORDER=['L','R'];   // the ONLY place the side order is defined (Left then Right)
const SIDE_NAME={L:'Left',R:'Right'};
function gSteps(w,b){const out=[];blockItems(w,b).forEach(id=>{const f=FX[id];if(f[2]&&f[4])SIDE_ORDER.forEach(side=>out.push({id,side,timed:1}));else out.push({id,side:null,timed:!!f[2]})});return out}
const gAlt=(w,id)=>{const al=ALT[id];return al&&w.alt[id]};
const gName=(w,st)=>{const f=FX[st.id];return (gAlt(w,st.id)?ALT[st.id][0]:f[0])+(st.side?' · '+SIDE_NAME[st.side]:'')};
const gSvg=(w,st)=>gAlt(w,st.id)?ALT[st.id][1]:FX[st.id][3];
const gSecs=(w,id)=>w.fsecs[id]||FX[id][2];
function gTop(w,b,k,n){const pct=Math.round(k/n*100);
 return '<div class="top"><span class="setc" aria-label="Item">'+(k+1)+'/'+n+'</span><div class="pbar" role="progressbar" aria-valuenow="'+pct+'" aria-valuemin="0" aria-valuemax="100"><i style="width:'+pct+'%"></i><b>'+pct+'%</b></div><span class="el" id="el">'+mmss(elapsed())+'</span><button class="xb" data-a="quit" aria-label="Close workout">'+ic('i-x',26)+'</button></div>'}
// Running countdown: the rest screen's layout (Next: … + big countdown), without any skip button
function vGuideRun(w,b,steps){const nx=steps[w.gi+1],last=b==='warmup'?'First set':'Finish';
 const nm=nx?gName(w,nx):last,svg=nx?gSvg(w,nx):(b==='warmup'?CAT[w.exs[0].ex][4]:'');
 return '<div class="full">'+gTop(w,b,w.gi,steps.length)+'<div class="nx"><div class="cap">Next:</div><div class="row" style="gap:16px;margin-top:8px">'+(svg?tile(svg,72):'')+'<div class="sp"><h1 style="margin:0">'+esc(nm)+'</h1><div class="mut">'+(b==='warmup'?'Warm-up':'Cool-down')+'</div></div></div></div>'+
 '<div class="sheet" style="padding-top:16px"><button class="xb mute" data-a="mute" aria-pressed="'+S.mute+'" aria-label="'+(S.mute?'Unmute alert sound':'Mute alert sound')+'">'+ic(S.mute?'i-bellx':'i-bell',24)+'</button>'+
 '<div class="cd" id="grest" style="margin-top:0">'+Math.max(0,Math.ceil((w.gEnd-clk())/1000))+'<small>'+(b==='warmup'?'WARM-UP':'COOL-DOWN')+'</small></div>'+
 '<div class="pr">'+esc(gName(w,steps[w.gi]))+'</div></div></div>'}
// Ready (timed) and rep items: the working-set layout (stage sprite + sheet), with Ready or the ✓ button
function vFlex(){const w=S.wo,b=w.blk,steps=gSteps(w,b);
 if(!steps.length)return '<div class="full"></div>';
 if(w.gph==='run')return vGuideRun(w,b,steps);
 const st=steps[w.gi]||steps[0],f=FX[st.id],al=ALT[st.id],k=w.gi+'';
 const chips=(al?'<button class="chip" data-a="alt" data-v="'+st.id+'" aria-pressed="'+!gAlt(w,st.id)+'">Dead hang</button><button class="chip" data-a="alt" data-v="'+st.id+'" aria-pressed="'+!!gAlt(w,st.id)+'">Lat / chest</button>':'')+
  (st.timed&&f[1].indexOf('30–45')>=0?'<button class="chip" data-a="fs" data-v="'+st.id+'" aria-label="Hold length">'+gSecs(w,st.id)+' s</button>':'');
 const big=st.timed?'<span>'+gSecs(w,st.id)+'</span><small>s</small>':'<span style="font-size:40px">'+esc(f[1])+'</span>';
 return '<div class="full">'+gTop(w,b,w.gi,steps.length)+'<div class="stage"><svg class="ic" style="width:auto;height:min(30dvh,250px);aspect-ratio:1"><use href="#'+gSvg(w,st)+'"/></svg></div>'+
 '<div class="sheet"><div class="row"><h2 class="sp">'+esc(gName(w,st))+'</h2><span class="badge">'+(b==='warmup'?'Warm-up':'Cool-down')+'</span></div>'+
 (chips?'<div style="margin-top:8px;display:flex;gap:6px">'+chips+'</div>':'')+
 '<div class="tgt">'+big+'</div><div class="meta"><span>'+esc(f[1])+'</span></div>'+
 (st.timed?'<button class="btn" data-a="gready" data-v="'+k+'" aria-label="Ready, start timer">Ready</button>':'<button class="btn" data-a="gdone" data-v="'+k+'" aria-label="Complete item">'+ic('i-check',34)+'</button>')+
 '</div></div>'}
function resRows(){const w=S.wo;return w.exs.map((e,i)=>{const L=w.log[i].filter(Boolean);if(!L.length)return'';const c=CAT[e.ex],t=c[1],v=L.map(s=>setTxt(t,s)).join(L.some(lrTxt)?', ':' '),tot=L.reduce((a,s)=>a+(t==='hold'?s.duration_sec:s.reps),0);
 return '<div class="ex">'+tile(c[4])+'<div class="sp"><b>'+exLabel(e)+'</b><span class="sets">'+(t==='rw'&&L[0].weight_kg?fk(L[0].weight_kg)+' kg · ':'')+v+(L.length<e.sets?' <i>('+L.length+' of '+e.sets+')</i>':'')+'</span></div><div class="tot">'+tot+(t==='hold'?'s':'x')+'</div></div>'}).join('')}
function vResult(){const w=S.wo,ln=sessionLine(),ab0=abState(),ab1=ab0&&ab0.started&&!ab0.passed?abState(ln):null,abB=ab1&&ab1.passed?abPass(ab1):'',done=ln.ex.reduce((a,e)=>a+e.sets.length,0),plan=w.steps.length,pct=Math.round(done/plan*100),rt=(k,v)=>'<div class="rate" role="group" aria-label="'+k+'">'+[1,2,3,4,5].map(n=>'<button data-a="rate" data-k="'+k+'" data-v="'+n+'" aria-pressed="'+(v===n)+'">'+n+'</button>').join('')+'</div>';
 return '<div class="full" style="padding:0"><div class="rhd"><div class="row"><h1 class="sp">Workout Result</h1><button class="xb" data-a="quit" aria-label="Close" style="color:#fff">'+ic('i-x',26)+'</button></div><div style="color:#D1D5DB;margin-top:2px">'+SN[w.session]+' · '+fd(iso(nowDate()))+'</div><div class="st"><div><b>'+nf(volume(ln))+'</b><span>kg volume</span></div><div><b>'+pct+'%</b><span>completed</span></div><div><b>'+mmss(elapsed())+'</b><span>duration</span></div></div></div>'+
 '<div class="rb">'+(abB?'<div class="banner ok" role="status">'+ic('i-star',24)+'<div class="sp"><b>'+abB+'</b></div>'+(ab1.goal?'':'<button data-a="abup" data-v="r">Move up</button>')+'</div>':'')+'<h2 style="margin-bottom:8px">Workout notes</h2><textarea id="nt" data-i="notes" maxlength="500" placeholder="How did it feel?" aria-label="Workout notes">'+esc(w.notes||'')+'</textarea><div class="ct" id="ntc">'+(w.notes||'').length+'/500</div>'+
 '<div class="sec">'+resRows()+'</div><div class="sec"><div class="cap" style="margin-bottom:8px">Effort (RPE 1–5)</div>'+rt('rpe',w.rpe)+'<div class="cap" style="margin:14px 0 8px">Energy (1–5)</div>'+rt('energy',w.energy)+'</div>'+
 '<div class="sec row" style="flex-wrap:wrap"><span class="pill">Warm-up: '+ln.warmup.status+'</span><span class="pill">Cool-down: '+ln.cooldown.status+'</span></div><details class="sec"><summary class="mut sm" style="min-height:44px;display:flex;align-items:center">Log line (JSON)</summary><pre>'+esc(JSON.stringify(ln))+'</pre></details></div>'+
 '<div class="cta"><button class="btn" data-a="finish">Save &amp; Close</button></div></div>'}
