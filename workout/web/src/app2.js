
// ---------- views ----------
const planStr=pe=>{const c=CAT[pe.ex],u=c[1]==='hold'?' s':'',r=pe.reps[0]===pe.reps[1]?pe.reps[0]:pe.reps[0]+'–'+pe.reps[1];
 const w=pe.weight_kg!=null?(Array.isArray(pe.weight_kg)?pe.weight_kg.join('–'):pe.weight_kg)+' kg'+(c[2]==='hand'?'/hand':'')+(c[1]==='rw'&&c[2]==='total'?' total':''):'BW';return pe.sets+' × '+r+u+' · '+w+(pe.per_side?' · each side':'')};
const homeSub=pe=>{const c=CAT[pe.ex],w=pe.weight_kg!=null?(Array.isArray(pe.weight_kg)?pe.weight_kg.join('–'):pe.weight_kg)+' kg'+(c[2]==='hand'?'/hand':''):'BW';return w+(pe.per_side?' · per side':'')};
const homePill=pe=>{const c=CAT[pe.ex],u=c[1]==='hold'?'s':'',r=pe.reps[0]===pe.reps[1]?pe.reps[0]:pe.reps[0]+'–'+pe.reps[1];return pe.sets+'×'+r+u};
// Exercise name with the ab roller variant label (Sage §A2)
const exLabel=e=>CAT[e.ex][0]+(e.var&&ABVAR[e.var]?' · '+ABVAR[e.var]:'');
const dayDone=ds=>{const a=sess().find(s=>s.date===ds),c=kind('cardio').find(x=>x.date===ds);return a||c};
function weekCells(){const now=nowDate(),todayIso=iso(now),m=new Date(now);m.setDate(m.getDate()-((m.getDay()+6)%7));const wk=planFor(iso(m));return Array.from({length:7},(_,i)=>{const d=new Date(m);d.setDate(m.getDate()+i);const ds=iso(d),k=DOW[d.getDay()],x=dayDone(ds),today=ds===todayIso,future=ds>todayIso;let st='';
 if(x){st='done';const day=wk.days[k]||{};if(x.ex&&day.exercises&&x.ex.reduce((a,e)=>a+e.sets.length,0)<day.exercises.reduce((a,e)=>a+e.sets,0))st='part';if(x.duration_min&&x.duration_min<24&&x.mode)st='part'}
 return{ds,k,l:DN[d.getDay()][0],full:fd(ds),st,today,future,fl:x&&x.warmup&&x.warmup.status==='done'}})}
function streak(){let n=0;const d=nowDate();if(dayDone(iso(d)))n++;for(d.setDate(d.getDate()-1);;d.setDate(d.getDate()-1)){if(iso(d)<'2026-12-14')break;if(dayDone(iso(d)))n++;else break}return n}
const weekHtml=(wc)=>'<div class="week" role="tablist" aria-label="This week">'+wc.map(c=>'<button class="wd '+c.st+(c.today?' today':'')+(c.k===S.day?' sel':'')+(c.future?' fut':'')+'" role="tab" aria-selected="'+(c.k===S.day)+'" data-a="selday" data-v="'+c.k+'" aria-label="'+esc(c.full)+', '+(c.st||'planned')+'"><span>'+c.l+'</span><i>'+(c.st==='done'?ic('i-check',13):'')+'</i></button>').join('')+'</div>';
function todayKpis(wc){const wd=wc.filter(c=>c.st==='done'||c.st==='part').length,ss=sess(),fl=ss.length?Math.round(ss.filter(s=>s.warmup&&s.warmup.status==='done').length/ss.length*100)+'%':'—';
 return '<div class="k3"><div class="g k"><div class="kt"><span class="ki">'+ic('i-bolt',14)+'</span><b>'+streak()+'</b></div><small>day streak</small></div><div class="g k"><div class="kt"><span class="ki">'+ic('i-check',14)+'</span><b>'+wd+' / 5</b></div><small>days this week</small></div><div class="g k"><div class="kt"><span class="ki">'+ic('i-redo',14)+'</span><b>'+fl+'</b></div><small>flexibility</small></div></div>'}
const DNF=['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
const swSlider=(actName,lbl,al)=>'<div class="swtrack" role="button" tabindex="0" data-a="'+actName+'" data-swipe="1" aria-label="'+al+'"><div class="swfill"></div><div class="swthumb">'+ic('i-arrow',22)+'</div><span class="swlbl">'+lbl+'</span><span class="swchev" aria-hidden="true"><i>›</i><b>›</b></span></div>';
function vToday(){const now=nowDate(),todayK=DOW[now.getDay()],k=S.day,wk=planFor(iso(now)),day=wk.days[k]||PLAN.days[k]||{session:'rest',type:'rest'},isC=!!day.cardio,chg=new Set((wk.diff[k]||[]).map(x=>x.ex)),dr=S.draft,exs=day.exercises||[],wc=weekCells(),wd=wc.filter(c=>c.st==='done'||c.st==='part').length;
 let h='<div class="scr today"><div class="hd pfhd"><div class="pfhl"><div class="cap">'+fd(iso(now))+'</div><div class="pfh2"><h1>Home</h1></div></div>'+pfChip()+'</div>';
 const rir=wk.deload?'<div class="sm rir">RIR 2–3 · stay 2–3 reps from failure</div>':'';
 if(dr)h+='<div class="banner" role="alert">'+ic('i-alert',24)+'<div class="sp"><b>Unfinished '+esc(snm(dr.wo.session))+'</b><span class="sm">Saved on this phone · '+Math.max(1,Math.round((clk()-dr.at)/60000))+' min ago</span></div><button data-a="resume">Resume</button><button class="g" data-a="discard">Discard</button></div>';
 h+='<div class="g wcard"><div class="row"><h2 class="sp" style="font-size:15px">This <em>Week</em></h2><span class="mut sm" style="font-weight:700">'+wd+' of 5 done</span></div>'+weekHtml(wc)+'</div>';
 const title=(k===todayK?'Today':DNF[DOW.indexOf(k)])+'’s <em>Session</em>',xf=S._daySwap?' xf':'';S._daySwap=0;
 const cell=wc.find(c=>c.k===k),logged=cell&&(cell.st==='done'||cell.st==='part');
 if(isC){const c=day.cardio;h+='<div class="g hero scard'+xf+'"><div class="row"><div class="cap sp">'+esc(snm(day.session))+' · '+DN[DOW.indexOf(k)]+'</div>'+(logged?'<span class="pill ok" style="height:24px;font-size:11.5px;padding:0 9px">Logged</span>':'')+'</div><h2>'+title+'</h2><div class="sm mut" style="margin-top:2px">'+(c.mode==='intervals'?'Jog / walk intervals':c.mode==='easy_walk'?'Easy walk':'Incline walk')+' · '+c.duration_min+' min · '+c.speed_kmh.join('–')+' km/h · '+c.incline_pct.join('–')+' % incline</div><div class="tiles">'+tile(c.mode==='intervals'?'ex-treadmill-run':'ex-treadmill',42)+'</div>'+swSlider('startcardio','Log Cardio','Log cardio')+'</div>'}
 else if(!exs.length){h+='<div class="g hero scard'+xf+'"><div class="cap">REST · '+k.toUpperCase()+'</div><h2>'+title+'</h2><div class="sm mut" style="margin-top:4px">Rest day — recover and get ready for the next session.</div></div>'}
 else{const est=Math.round(exs.reduce((a,e)=>a+e.sets*(e.rest_s+40)/60,0)/5)*5,bs=exs.map(e=>[e,bump(e)]).filter(x=>x[1]),wu=fxItems(day.type,'warmup'),cd=fxItems(day.type,'cooldown'),wuM=fxMins(day.type,'warmup'),cdM=fxMins(day.type,'cooldown'),po=S.phOpen||{wu:false,cd:false};
  const expBlk=(key,lbl,ids)=>'<div class="phx hp-exp'+(po[key]?' open':'')+'"><div><div class="hp-eb"><div class="hp-eh">'+lbl+'</div>'+ids.map(id=>'<div class="li2"><span>'+esc(FX[id][0])+'</span><small>'+esc(FX[id][1])+'</small></div>').join('')+'</div></div></div>';
  const rows=exs.map(e=>'<div class="hp-row"><span class="hp-ic">'+ic(CAT[e.ex][4],23,'ic')+'</span><div class="hp-main"><div class="hp-name">'+esc(exLabel(e))+(chg.has(e.ex)?' <span class="tag">Changed</span>':'')+'</div><div class="hp-sub">'+esc(homeSub(e))+'</div></div><span class="hp-pill">'+esc(homePill(e))+'</span></div>').join('');
  h+='<div class="g hero scard'+xf+'"><div class="cap">'+esc(snm(day.session))+' · '+DN[DOW.indexOf(k)]+'</div><h2>'+title+'</h2><div class="sm mut">'+exs.length+' exercises · ~'+(est+wuM+cdM)+' min</div>'+rir+(bs.length?'<div style="margin:8px 0 0;display:flex;gap:6px;flex-wrap:wrap">'+bs.map(x=>'<span class="badge">'+ic('i-bolt',14)+CAT[x[0].ex][0].split(' ').slice(-2).join(' ')+' · '+x[1].replace('Ready to bump ','').replace('Ready: ','')+'</span>').join('')+'</div>':'')+'<div class="hp-blocks"><button class="hp-bp'+(po.wu?' open':'')+'" data-a="phtg" data-v="wu" aria-expanded="'+!!po.wu+'"><span>Warm-up</span><small>· '+wuM+' min</small></button><button class="hp-bp'+(po.cd?' open':'')+'" data-a="phtg" data-v="cd" aria-expanded="'+!!po.cd+'"><span>Cool-down</span><small>· '+cdM+' min</small></button></div>'+expBlk('wu','Warm-up · '+wu.length+' items',wu)+expBlk('cd','Cool-down · '+cd.length+' stretches',cd)+'<div class="hp-rows">'+rows+'</div>'+swSlider('start','Start Workout','Start workout')+'</div>'}
 h+=todayKpis(wc);
 return h+'</div>'+tabs()}
function topBar(){const{w,st,pe}=cur(),n=w.steps.length,d=S.screen==='rest'?w.si+1:w.si,pct=Math.round(d/n*100);
 return '<div class="top dim"><span class="setc" aria-label="Set">'+(st.s+1)+'/'+pe.sets+'</span><div class="pbar" role="progressbar" aria-valuenow="'+pct+'" aria-valuemin="0" aria-valuemax="100"><i style="width:'+pct+'%"></i><b>'+pct+'%</b><span class="tile" style="left:max('+pct+'%,84px)">'+ic(CAT[pe.ex][4],16,'ic')+'</span></div><span class="el" id="el">'+mmss(elapsed())+'</span><button class="xb" data-a="quit" aria-label="Close workout">'+ic('i-x',26)+'</button></div>'}
const wpills=(sel,ix)=>'<div class="wts" role="group" aria-label="Weight in kg">'+[5,10,15,20,25].map(v=>'<button data-a="wt" data-v="'+v+'" data-i="'+ix+'" aria-pressed="'+(sel===v)+'">'+v+'</button>').join('')+'<button data-a="cust" data-i="'+ix+'" aria-label="Custom weight" aria-pressed="'+([5,10,15,20,25].indexOf(sel)<0)+'">…</button></div>'+((S.wo.cust[ix]||[5,10,15,20,25].indexOf(sel)<0)?'<div class="cust"><button data-a="cw" data-v="-0.5" data-i="'+ix+'" aria-label="Minus 0.5 kg">'+ic('i-minus',24)+'</button><span>'+fk(sel)+' kg</span><button data-a="cw" data-v="0.5" data-i="'+ix+'" aria-label="Plus 0.5 kg">'+ic('i-plus',24)+'</button></div>':'');
function vActive(){if(sideActive())return vSide();const{w,st,pe,ex}=cur(),c=CAT[ex],t=c[1],tg=target(pe,st.s),bp=bump(pe),wk=w.wt[st.e],pb=prevBestTxt(ex),sh=isSideHold(pe),sd=sh?sideCur(w):null,cue=pe.cue||EX_CUE[ex];
 let ss='';if(pe.ss){const o=w.exs.filter(e=>e.ss===pe.ss);ss='<div class="ss"><span class="pill" style="background:var(--glass2)">'+ic('i-bolt',14)+'Superset '+(pe.ex===o[0].ex?'A':'B')+' ⇄ '+(pe.ex===o[0].ex?'B':'A')+'</span></div>'}
 const big=t==='rw'?'<span>'+fk(wk)+'</span><small>kg</small><span style="font-size:36px;color:#5B675F">×</span><span>'+tg+'</span>':t==='hold'?'<span id="hold">'+(S.hold?mmss(Math.max(0,(S.hold-clk())/1000)):tg)+'</span><small>s</small>':'<span>'+tg+'</span><small>x</small>';
 const rg=pe.reps[0]===pe.reps[1]?pe.reps[0]:pe.reps[0]+'–'+pe.reps[1];
 const tb=sh?sideTop('Set '+(st.s+1)+' of '+pe.sets+' · '+SIDE_NAME[sd],dotsFor(sd,false),Math.round(w.si/w.steps.length*100)):topBar();
 const stg=sh?sideStage(c[4],sd):'<div class="stage">'+ss+'<svg class="ic" style="width:auto;height:min(30dvh,250px);aspect-ratio:1"><use href="#'+c[4]+'"/></svg></div>';
 return '<div class="full">'+tb+stg+
 '<div class="sheet"><div class="row"><h2 class="sp">'+exLabel(pe)+'</h2>'+(pe.per_side&&!sh?'<span class="badge">Each side</span>':'')+'</div>'+(sh?sideBanner(sd):'')+(cue?'<div class="cue">'+esc(cue)+'</div>':'')+(w.deload?'<div class="sm rir" style="margin-top:6px">RIR 2–3 · stay 2–3 reps from failure</div>':'')+(bp?'<div style="margin-top:6px"><span class="badge">'+ic('i-bolt',14)+bp+'</span></div>':'')+
 '<div class="tgt">'+big+'</div><div class="meta"><span>Range '+rg+(t==='hold'?' s':'')+'</span>'+(pb?'<span class="pb">'+ic('i-star',18)+' '+pb+'</span>':'')+'<span>'+ic('i-redo',16)+' '+lastTxt(ex)+'</span>'+(c[2]==='hand'?'<span>per hand</span>':'')+'</div>'+
 (t==='rw'?wpills(wk,st.e):'')+(t==='hold'?'<button class="btn sec2" style="background:var(--d2);margin-bottom:12px;height:48px" data-a="hold">'+(S.hold?'Stop timer':'▶ Start '+tg+' s timer')+'</button>':'')+
 '<button class="btn" data-a="done" aria-label="'+(sh?'Complete '+SIDE_NAME[sd].toLowerCase()+' side':'Complete set')+'">'+ic('i-check',34)+'</button></div></div>'}
// Rep choices (Cody, PR #18): 1..30 instead of target-3..target+3, so e.g. 5 reps can be logged on a set whose old range began at 7.
// If the old top (target max + 3) is above 30, the range extends to it so planned high-rep sets are not capped.
// A logged or chosen value outside the range (including 0) stays selectable. Hold pickers keep their seconds range.
const repVals=(lo,hi,v)=>{const vals=[];for(let x=1;x<=Math.max(30,hi+3);x++)vals.push(x);if(v!=null&&vals.indexOf(v)<0){vals.push(v);vals.sort((a,b)=>a-b)}return vals};
const picker=(i)=>{const w=S.wo,st=w.steps[i],pe=w.exs[st.e],t=CAT[pe.ex][1],r=w.log[st.e][st.s],v=t==='hold'?r.duration_sec:r.reps,[lo,hi]=pe.reps;let vals=[];
 if(t==='hold'){for(let x=Math.max(5,lo-20);x<=hi+20;x+=5)vals.push(x)}else vals=repVals(lo,hi,v);
 if(vals.indexOf(v)<0){vals.push(v);vals.sort((a,b)=>a-b)}
 return '<div class="pkwrap"><i class="pkmid" aria-hidden="true"></i><div class="picker" role="group" aria-label="'+(t==='hold'?'Seconds held':'Reps done')+'">'+vals.map(x=>'<button data-a="pick" data-v="'+x+'" data-i="'+i+'" aria-pressed="'+(x===v)+'">'+x+'</button>').join('')+'</div></div>'};
// Slice 5 L/R logging (Sage §B, Wren §2): Left/Right pickers, Right follows Left until touched.
const lrRows=i=>{const w=S.wo,st=w.steps[i],pe=w.exs[st.e],r=w.log[st.e][st.s],[lo,hi]=pe.reps,on=(w.lr||{})[pe.ex]!==false,fol=!(w.rt||{})[i];
 const chip='<div class="lrh"><button class="chip" data-a="lrtg" data-i="'+i+'" aria-pressed="'+on+'" aria-label="Log left and right separately, '+(on?'on':'off')+'">L/R</button></div>';
 if(!on)return chip+picker(i);
 const row=(sd,l,v)=>{const vals=repVals(lo,hi,v);if(vals.indexOf(v)<0){vals.push(v);vals.sort((a,b)=>a-b)}
  return '<div class="lrr"><span>'+l+'</span><div class="pkwrap"><i class="pkmid" aria-hidden="true"></i><div class="picker lp" role="group" aria-label="'+l+' reps'+(sd==='r'&&fol?', Right follows Left':'')+'">'+vals.map(x=>'<button data-a="pick" data-sd="'+sd+'" data-v="'+x+'" data-i="'+i+'" aria-pressed="'+(x===v)+'">'+x+'</button>').join('')+'</div></div></div>'};
 return chip+row('l','Left',r.reps_l)+row('r','Right',r.reps_r)};
const setTxt=(t,s)=>(t==='hold'?s.duration_sec+'s':lrTxt(s)||s.reps+'x')+(s.clean===false?' <i class="mut">form broke</i>':'');
function vRest(){const{w,st,pe}=cur(),fin=w.si>=w.steps.length-1,nx=w.steps[w.si+1],npe=nx&&w.exs[nx.e],nex=npe&&npe.ex,pend=w.pend;
 let nxt;if(!nx)nxt='<div class="cap">Next:</div><div class="row" style="gap:16px;margin-top:8px">'+tile('fx-hamstring',72)+'<div class="sp"><h1 style="margin:0">Cool-down</h1><div class="mut">'+blockItems(w,'cooldown').length+' stretches · '+fxMins(w.type,'cooldown')+' min</div></div></div>';
 else nxt='<div class="cap">Next:</div><div class="row" style="gap:16px;margin:8px 0 14px">'+tile(CAT[nex][4],72)+'<div class="sp"><h1 style="margin:0;font-size:26px">'+CAT[nex][0]+'</h1><div class="mut">'+(nx.e===st.e?'Set '+(nx.s+1)+' of '+npe.sets:'Set 1 of '+npe.sets)+' · '+(sideMode(w,npe)?'<b style="color:'+(SIDE_ORDER[0]==='R'?'#04392B':'#8A5A00')+'">'+SIDE_NAME[SIDE_ORDER[0]]+'</b> first · ':'')+(npe.reps[0]===npe.reps[1]?npe.reps[0]:npe.reps.join('–'))+(CAT[nex][1]==='hold'?' s':' reps')+'</div></div></div><div class="row" style="gap:20px;font-weight:700"><span>'+ic('i-star',20)+' '+pbTxt(nex)+'</span><span class="mut">'+ic('i-redo',18)+' '+lastTxt(nex)+'</span></div>';
 const prompt=pend.length&&pend.every(i=>sideMode(w,w.exs[w.steps[i].e]))&&!w.rEdit?'':pend.length>1?'How many did you do?':'How '+(CAT[pe.ex][1]==='hold'?'long did you hold the ':'many ')+CAT[pe.ex][0]+(CAT[pe.ex][1]==='hold'?'':' did you do')+'?';
 const sideRest=pend.some(i=>sideMode(w,w.exs[w.steps[i].e]));const rdots={R:'done',L:'done'};
 return '<div class="full">'+(sideRest?sideTop('Set '+(st.s+1)+' of '+pe.sets+' · Rest',rdots,Math.round((w.si+1)/w.steps.length*100)):topBar())+'<div class="nx">'+nxt+'</div><div class="sheet" style="padding-top:16px"><button class="xb mute" data-a="mute" aria-pressed="'+S.mute+'" aria-label="'+(S.mute?'Unmute alert sound':'Mute alert sound')+'">'+ic(S.mute?'i-bellx':'i-bell',24)+'</button>'+
 (()=>{const rTot=w.restTot||st.rest||90,rRem=Math.max(0,Math.ceil((w.restEnd-clk())/1000)),rPct=Math.max(0,Math.min(100,Math.round((1-(w.restEnd-clk())/(rTot*1000))*100)));return '<div class="cdn" id="rest" style="margin-top:0">'+rRem+'<small>SECONDS REST</small></div><div class="pbar2" role="progressbar" aria-valuenow="'+rPct+'"><i id="rbar" style="width:'+rPct+'%"></i></div>'})()+'<button class="skip'+(w.restEnd<=clk()?' go':'')+'" id="skip" data-a="next">'+(w.restEnd<=clk()?'NEXT SET':'SKIP REST')+'</button>'+
 (prompt?'<div class="pr">'+esc(prompt)+'</div>':'')+pend.map(i=>{const s2=w.steps[i],e2=w.exs[s2.e];return (pend.length>1?'<div class="lbl">'+CAT[e2.ex][0]+' · set '+(s2.s+1)+'</div>':'')+(sideMode(w,e2)&&!w.rEdit?sideSummary(i):isLR(e2.ex)&&CAT[e2.ex][1]!=='hold'?lrRows(i):picker(i))+(CAT[e2.ex][1]==='rw'&&!(sideMode(w,e2)&&!w.rEdit)?wpills(w.log[s2.e][s2.s].weight_kg,s2.e+'.'+s2.s):'')}).join('')+'</div></div>'}
// Final-set rep entry: the final set has no rest screen, so its reps are entered here (centre-locked pickers), then Cool-down / Result
function vFinal(){const{w,st,pe}=cur(),pend=w.pend,hasCd=gSteps(w,'cooldown').length>0;
 const prompt=pend.length>1?'How many did you do?':'How '+(CAT[pe.ex][1]==='hold'?'long did you hold the ':'many ')+CAT[pe.ex][0]+(CAT[pe.ex][1]==='hold'?'':' did you do')+'?';
 return '<div class="full" style="padding:0"><div class="top"><button class="xb" data-a="finalback" aria-label="Back to last set">'+ic('i-arrow',26).replace('<svg ','<svg style="transform:rotate(180deg)" ')+'</button><span class="setc" aria-label="Set">'+(st.s+1)+'/'+pe.sets+'</span><div class="pbar" role="progressbar" aria-valuenow="100" aria-valuemin="0" aria-valuemax="100"><i style="width:100%"></i><b>100%</b></div><span class="el" id="el">'+mmss(elapsed())+'</span><button class="xb" data-a="quit" aria-label="Close workout">'+ic('i-x',26)+'</button></div>'+
 '<div class="fhd"><div class="cap">Final set logged</div><h1>Log your <em>reps</em></h1></div>'+
 '<div class="rb fin"><div class="pr">'+esc(prompt)+'</div>'+pend.map(i=>{const s2=w.steps[i],e2=w.exs[s2.e];return (pend.length>1?'<div class="lbl">'+CAT[e2.ex][0]+' · set '+(s2.s+1)+'</div>':'')+(sideMode(w,e2)&&!w.rEdit?sideSummary(i):isLR(e2.ex)&&CAT[e2.ex][1]!=='hold'?lrRows(i):picker(i))+(CAT[e2.ex][1]==='rw'&&!(sideMode(w,e2)&&!w.rEdit)?wpills(w.log[s2.e][s2.s].weight_kg,s2.e+'.'+s2.s):'')}).join('')+'</div>'+
 '<div class="cta"><button class="btn" data-a="finalgo">'+(hasCd?'Start Cool-down':'Finish workout')+'</button></div></div>'}
// ---------- guided warm-up / cool-down (hardware item 3) ----------
// One ordered list of steps per block; a per-side timed item becomes one step per side, in SIDE_ORDER.
const SIDE_ORDER=['R','L'];   // the ONLY place the side order is defined (Right then Left)
const SIDE_NAME={L:'Left',R:'Right'};
// Steps: a per-side item is one step per side (SIDE_ORDER), a primer is one step per set. ty = timed | reps | rephold (GX in data.js).
function gSteps(w,b){const out=[];blockItems(w,b).forEach(id=>{const sp=gSpec(w,id),sides=sp.side?SIDE_ORDER:[null],n=sp.sets||1;
 for(let s=0;s<n;s++)sides.forEach(side=>out.push({id,side,set:s,sets:n,ty:sp.ty,timed:sp.ty==='timed'}))});return out}
const gAlt=(w,id)=>{const al=ALT[id];return al&&w.alt[id]};
const gSpec=(w,id)=>{const b=GX[id]||{ty:'reps',cue:''};return gAlt(w,id)?Object.assign({},b,ALTX[id]):b};
const gName=(w,st)=>{const f=FX[st.id];return (gAlt(w,st.id)?ALT[st.id][0]:f[0])+(st.side?' · '+SIDE_NAME[st.side]:'')};
const gSvg=(w,st)=>gAlt(w,st.id)?ALT[st.id][1]:FX[st.id][3];
const gSecs=(w,id)=>gSpec(w,id).s;
// dose text of the item as it is being done now ("40 s / side", "2 × 8", "5 / side")
const gDose=(w,id)=>{const sp=gSpec(w,id);return sp.ty==='timed'?sp.s+' s'+(sp.side?' each side':''):FX[id][1]};
// The on-screen cue (Finn's text). Arm circles' cue changes at 30 s: the active half is bold white, the other dimmed (data-ph = 0|1). el = seconds run so far, null = plain (Ready page)
function gCueHtml(w,id,el){const sp=gSpec(w,id);if(!sp.cue)return'';
 if(sp.half&&el!=null){const ph=el>=sp.half[0]?1:0,p=sp.half[1];return '<div class="cue half" id="gcue" data-ph="'+ph+'">'+(ph?esc(p[0]+p[1])+'<b>'+esc(p[2])+'</b>':'<b>'+esc(p[0])+'</b>'+esc(p[1]+p[2]))+'</div>'}
 return '<div class="cue" id="gcue">'+esc(sp.cue)+'</div>'}
const blkName=b=>b==='warmup'?'Warm-up':'Cool-down';
function gTop(w,b,k,n){const pct=Math.round(k/n*100),st=gSteps(w,b)[k],items=blockItems(w,b),ix=st?items.indexOf(st.id):k;
 return '<div class="top"><span class="setc" aria-label="Item">'+blkName(b)+' '+(ix+1)+' of '+items.length+'</span><div class="pbar" role="progressbar" aria-valuenow="'+pct+'" aria-valuemin="0" aria-valuemax="100"><i style="width:'+pct+'%"></i><b>'+pct+'%</b></div><span class="el" id="el">'+mmss(elapsed())+'</span><button class="xb" data-a="quit" aria-label="Close workout">'+ic('i-x',26)+'</button></div>'}
const stBadge=(b,st)=>'<span class="badge">'+blkName(b)+(st.sets>1?' · set '+(st.set+1)+' of '+st.sets:'')+'</span>';
// Running countdown: the stage keeps the current item's figure (like the per-side countdown); "Next: …" is the small hint line. No skip button
function vGuideRun(w,b,steps){if(steps[w.gi]&&steps[w.gi].side)return vGuideSideRun(w,b,steps);const st=steps[w.gi],nx=steps[w.gi+1],last=b==='warmup'?'First set':'Finish';
 const nm=nx?gName(w,nx):last,sec=gSecs(w,st.id),el=Math.max(0,sec-(w.gEnd-clk())/1000),pct=Math.max(0,Math.min(100,Math.round((1-(w.gEnd-clk())/(sec*1000))*100)));
 return '<div class="full">'+gTop(w,b,w.gi,steps.length)+'<div class="stage"><svg class="ic" style="width:auto;height:min(30dvh,230px);aspect-ratio:1"><use href="#'+gSvg(w,st)+'"/></svg></div>'+
 '<div class="sheet"><div class="row"><h2 class="sp">'+esc(gName(w,st))+'</h2>'+stBadge(b,st)+'</div>'+gCueHtml(w,st.id,el)+
 '<div class="cdn" id="grest">'+Math.max(0,Math.ceil((w.gEnd-clk())/1000))+'<small>SECONDS LEFT</small></div>'+
 '<div class="pbar2" role="progressbar" aria-valuenow="'+pct+'"><i id="gbar" style="width:'+pct+'%"></i></div>'+
 '<div class="hint">'+ic('i-redo',20)+' Next: '+esc(nm)+', automatically</div></div></div>'}
// "Dead hang | Lat / chest" chips (alt only: Finn's fixed numbers have no hold-length chip). Shown on the item's first page, whichever variant is chosen
const altChips=(w,st)=>ALT[st.id]&&(!st.side||st.side===SIDE_ORDER[0])?'<div style="margin-top:8px;display:flex;gap:6px"><button class="chip" data-a="alt" data-v="'+st.id+'" aria-pressed="'+!gAlt(w,st.id)+'">Dead hang</button><button class="chip" data-a="alt" data-v="'+st.id+'" aria-pressed="'+!!gAlt(w,st.id)+'">Lat / chest</button></div>':'';
// Ready (timed, per-rep hold) and rep items: the working-set layout (stage sprite + sheet), with Ready (timed / per-rep hold) or the ✓ button (reps)
function vFlex(){const w=S.wo,b=w.blk,steps=gSteps(w,b);
 if(!steps.length)return '<div class="full"></div>';
 if(w.gph==='rest')return vGuideRest(w,b,steps);
 if(w.gph==='run')return steps[w.gi].ty==='rephold'?vHoldRun(w,b,steps):vGuideRun(w,b,steps);
 const st=steps[w.gi]||steps[0];
 if(st.side)return vGuideSide(w,b,steps);
 const f=FX[st.id],k=w.gi+'',sp=gSpec(w,st.id);
 const big=st.timed?'<span>'+sp.s+'</span><small>s</small>':'<span style="font-size:40px">'+esc(f[1])+'</span>';
 return '<div class="full">'+gTop(w,b,w.gi,steps.length)+'<div class="stage"><svg class="ic" style="width:auto;height:min(30dvh,250px);aspect-ratio:1"><use href="#'+gSvg(w,st)+'"/></svg></div>'+
 '<div class="sheet"><div class="row"><h2 class="sp">'+esc(gName(w,st))+'</h2>'+stBadge(b,st)+'</div>'+gCueHtml(w,st.id,null)+altChips(w,st)+
 '<div class="tgt">'+big+'</div>'+
 (st.ty!=='reps'?'<button class="btn" data-a="gready" data-v="'+k+'" aria-label="Ready, start">Ready</button>':'<button class="btn" data-a="gdone" data-v="'+k+'" aria-label="Complete item">'+ic('i-check',34)+'</button>')+
 '</div></div>'}
// A primer's rest between sets: the normal rest screen's look (big seconds, next item), auto-advances to the next set's Ready page at 0
function vGuideRest(w,b,steps){const st=steps[w.gi],rem=Math.max(0,Math.ceil((w.gEnd-clk())/1000));
 return '<div class="full">'+gTop(w,b,w.gi,steps.length)+'<div class="nx"><div class="cap">Next:</div><div class="row" style="gap:16px;margin:8px 0 14px">'+tile(gSvg(w,st),72)+'<div class="sp"><h1 style="margin:0;font-size:26px">'+esc(gName(w,st))+'</h1><div class="mut">Set '+(st.set+1)+' of '+st.sets+' · '+esc(gSpec(w,st.id).cue)+'</div></div></div></div>'+
 '<div class="sheet" style="padding-top:16px"><button class="xb mute" data-a="mute" aria-pressed="'+S.mute+'" aria-label="'+(S.mute?'Unmute alert sound':'Mute alert sound')+'">'+ic(S.mute?'i-bellx':'i-bell',24)+'</button>'+
 (()=>{const gTot=w.gRT||20,gPct=Math.max(0,Math.min(100,Math.round((1-(w.gEnd-clk())/(gTot*1000))*100)));return '<div class="cdn" id="grs" style="margin-top:0">'+rem+'<small>SECONDS REST</small></div><div class="pbar2" role="progressbar" aria-valuenow="'+gPct+'"><i id="grbar" style="width:'+gPct+'%"></i></div>'})()+'<button class="skip'+(w.gEnd<=clk()?' go':'')+'" data-a="grskip">'+(w.gEnd<=clk()?'NEXT SET':'SKIP REST')+'</button></div></div>'}
// Guided per-rep hold run: ring for the current hold, position label, rep counter, ✓ always available (no skip)
const holdRing=(rem,tot,col)=>{const r=78,C=2*Math.PI*r,f=Math.max(0,Math.min(1,rem/tot));
 return '<div class="ring"><svg width="176" height="176" viewBox="0 0 176 176" aria-hidden="true"><circle cx="88" cy="88" r="'+r+'" fill="none" stroke="rgba(17,24,39,.12)" stroke-width="10"/><circle id="hringp" cx="88" cy="88" r="'+r+'" fill="none" stroke="'+(col||'#04392B')+'" stroke-width="10" stroke-linecap="round" stroke-dasharray="'+C.toFixed(1)+'" stroke-dashoffset="'+(C*(1-f)).toFixed(1)+'"/></svg><div><span id="hn">'+(rem>0?Math.max(1,Math.ceil(rem)):'✓')+'</span><small>'+(rem>0?'HOLD':'DONE')+'</small></div></div>'};
function vHoldRun(w,b,steps){const st=steps[w.gi],sd=st.side,sp=gSpec(w,st.id),hs=holdState(w,sp),nP=sp.hold.length,k=w.gi+'';
 const pos=hs.ph==='hold'?sp.hold[hs.cur.p]:null,rep=hs.ph==='done'?sp.reps:hs.cur.r+1;
 // Designer review: the position name is the big line; a small line under it says "Position 1 of 2 · 3 s" (single-position items: "Hold 1 s"). No cue footer here (the cue stays on the item page)
 const big=hs.ph==='done'?'All '+sp.reps+' reps done':hs.ph==='move'?'Move to the next position':sp.hold[hs.cur.p][0];
 const smallTxt=hs.ph!=='hold'?'':(nP>1?'Position '+(hs.cur.p+1)+' of '+nP+' \u00b7 ':'Hold ')+sp.hold[hs.cur.p][1]+' s';
 const top=sd?sideTop(gItemNo(w,b,st)+' · '+SIDE_NAME[sd],dotsFor(sd,false),Math.round(w.gi/steps.length*100)):gTop(w,b,w.gi,steps.length);
 const stage=sd?sideStage(gSvg(w,st),sd):'<div class="stage"><svg class="ic" style="width:auto;height:min(26dvh,210px);aspect-ratio:1"><use href="#'+gSvg(w,st)+'"/></svg></div>';
 return '<div class="full">'+top+stage+'<div class="sheet"><div class="row"><h2 class="sp">'+esc(FX[st.id][0])+'</h2>'+(sd?'':stBadge(b,st))+'</div>'+(sd?sideBanner(sd):'')+
 '<div class="hpos" id="hpos">'+esc(big)+'</div><div class="hsub" id="hsub">'+esc(smallTxt)+'</div>'+holdRing(hs.ph==='hold'?hs.rem:0,hs.ph==='hold'?sp.hold[hs.cur.p][1]:1,sd==='L'?'#8A5A00':'#04392B')+
 '<div class="hrep'+(sd==='L'?' l':'')+'" id="hrep">'+(hs.ph==='done'?'<b>'+sp.reps+'</b> of '+sp.reps+' reps':'Rep <b>'+rep+'</b> of '+sp.reps)+'</div>'+
 '<button class="btn'+(hs.ph==='done'?'':' muted')+'" data-a="gdone" data-v="'+k+'" aria-label="Done, next">'+ic('i-check',34)+'</button></div></div>'}
function resRows(){const w=S.wo;return w.exs.map((e,i)=>{const L=w.log[i].filter(Boolean);if(!L.length)return'';const c=CAT[e.ex],t=c[1],v=L.map(s=>setTxt(t,s)).join(L.some(lrTxt)?', ':' '),tot=L.reduce((a,s)=>a+(t==='hold'?s.duration_sec:setReps(e.ex,s)),0);  // per-side: both sides
 return '<div class="ex">'+tile(c[4])+'<div class="sp"><b>'+exLabel(e)+'</b><span class="sets">'+(t==='rw'&&L[0].weight_kg?fk(L[0].weight_kg)+' kg · ':'')+(isLR(e.ex)&&L.some(lrTxt)?'Per side · ':'')+v+(L.length<e.sets?' <i>('+L.length+' of '+e.sets+')</i>':'')+'</span></div><div class="tot">'+tot+(t==='hold'?'s':'x')+'</div></div>'}).join('')}
function vResult(){const w=S.wo,ln=sessionLine(),done=ln.ex.reduce((a,e)=>a+e.sets.length,0),plan=w.steps.length,pct=Math.round(done/plan*100),rt=(k,v)=>'<div class="rate" role="group" aria-label="'+k+'">'+[1,2,3,4,5].map(n=>'<button data-a="rate" data-k="'+k+'" data-v="'+n+'" aria-pressed="'+(v===n)+'">'+n+'</button>').join('')+'</div>';
 return '<div class="full" style="padding:0"><div class="rhd"><div class="row"><h1 class="sp">Workout Result</h1><button class="xb" data-a="quit" aria-label="Close" style="color:#14201A">'+ic('i-x',26)+'</button></div><div style="color:#34433B;margin-top:2px">'+esc(snm(w.session))+' · '+fd(iso(nowDate()))+'</div><div class="st"><div><b>'+nf(volume(ln))+'</b><span>kg volume</span></div><div><b>'+pct+'%</b><span>completed</span></div><div><b>'+mmss(elapsed())+'</b><span>duration</span></div></div></div>'+
 '<div class="rb">'+'<div class="g sec rsum">'+resRows()+'</div>'+
 '<h2 class="rnt">Workout notes</h2><textarea id="nt" data-i="notes" maxlength="500" placeholder="How did it feel?" aria-label="Workout notes">'+esc(w.notes||'')+'</textarea><div class="ct" id="ntc">'+(w.notes||'').length+'/500</div>'+
 '<div class="sec"><div class="cap" style="margin-bottom:8px">Effort (RPE 1–5)</div>'+rt('rpe',w.rpe)+'<div class="cap" style="margin:14px 0 8px">Energy (1–5)</div>'+rt('energy',w.energy)+'</div>'+
 '<div class="sec row" style="flex-wrap:wrap"><span class="pill">Warm-up: '+ln.warmup.status+'</span><span class="pill">Cool-down: '+ln.cooldown.status+'</span></div><details class="sec"><summary class="mut sm" style="min-height:44px;display:flex;align-items:center">Log line (JSON)</summary><pre>'+esc(JSON.stringify(ln))+'</pre></details></div>'+
 '<div class="cta"><button class="btn" data-a="finish">Save &amp; Close</button></div></div>'}

// ---------- per-side pages (side-pages/rationale.md) ----------
const sdL=sd=>sd.toLowerCase();
// Header "Set N of M · Right|Left|Switch|Rest" + R/L dots + slim progress bar
function sideTop(title,dots,pct){const ck=ic('i-check',16);
 const dot=(sd)=>'<span class="sd '+sdL(sd)+' '+dots[sd]+'">'+(dots[sd]==='done'?ck:sd)+'</span>';
 return '<div class="top top2 dim"><span class="hd1">'+title+'</span><span class="el" id="el">'+mmss(elapsed())+'</span><button class="xb" data-a="quit" aria-label="Close workout">'+ic('i-x',26)+'</button></div>'+
 '<div class="sub dim" aria-label="Side progress">'+dot('R')+dot('L')+'<div class="sbar" role="progressbar" aria-valuenow="'+pct+'" aria-valuemin="0" aria-valuemax="100"><i style="width:'+pct+'%"></i></div><span class="spc">'+pct+'%</span></div>'}
const sideBanner=sd=>sd==='R'?'<div class="sb r" role="status" aria-label="Right side"><span>RIGHT SIDE</span><i aria-hidden="true">R</i></div>':'<div class="sb l" role="status" aria-label="Left side"><i aria-hidden="true">L</i><span>LEFT SIDE</span></div>';
const sideStage=(svg,sd)=>'<div class="stage '+sdL(sd)+'"><svg class="ic'+(sd==='L'?' mir':'')+'" style="width:auto;height:min(30dvh,230px);aspect-ratio:1"><use href="#'+svg+'"/></svg></div>';
const dotsFor=(sd,sw)=>{const d={R:'todo',L:'todo'};if(sw){d[SIDE_ORDER[0]]='done';d[SIDE_ORDER[1]]='cur'}else{if(sd===SIDE_ORDER[1])d[SIDE_ORDER[0]]='done';d[sd]='cur'}return d};
function vSide(){const{w,st,pe,ex}=cur(),c=CAT[ex],sd=sideCur(w),first=sd===SIDE_ORDER[0],tg=target(pe,st.s),wk=w.wt[st.e],pb=prevBestTxt(ex);
 const n=w.steps.length,pct=Math.round(w.si/n*100),v=w.sv==null?tg:w.sv;
 const stepper='<div class="stp"><button class="pm" data-a="srep" data-v="-1" aria-label="Fewer reps">'+ic('i-minus',26)+'</button><div class="tgt"><span id="sv">'+v+'</span><small>x</small></div><button class="pm" data-a="srep" data-v="1" aria-label="More reps">'+ic('i-plus',26)+'</button></div>';
 const cap=first?'Target '+tg+' reps · this side only':'Matched to '+SIDE_NAME[SIDE_ORDER[0]].toLowerCase()+': '+w.s1;
 const wt=!first&&!w.swEdit?'<button class="wro" data-a="swedit" aria-label="Weight '+fk(wk)+' kilograms, same as '+SIDE_NAME[SIDE_ORDER[0]].toLowerCase()+'. Tap to edit"><span>'+fk(wk)+' kg · same as '+SIDE_NAME[SIDE_ORDER[0]].toLowerCase()+'</span><u>Edit</u></button>':(c[1]==='rw'?wpills(wk,st.e):'');
 return '<div class="full">'+sideTop('Set '+(st.s+1)+' of '+pe.sets+' · '+SIDE_NAME[sd],dotsFor(sd,false),pct)+sideStage(c[4],sd)+
 '<div class="sheet"><h2>'+exLabel(pe)+'</h2>'+sideBanner(sd)+stepper+'<div class="cap2">'+cap+'</div>'+
 '<div class="meta">'+(pb?'<span class="pb">'+ic('i-star',18)+' '+pb+'</span>':'')+'<span>'+ic('i-redo',16)+' '+lastTxt(ex)+'</span>'+(c[2]==='hand'?'<span>per hand</span>':'')+'</div>'+wt+
 '<button class="btn'+(sd==='L'?' l':'')+'" data-a="done" aria-label="Complete '+SIDE_NAME[sd].toLowerCase()+' side">'+ic('i-check',28)+'<span>Log '+SIDE_NAME[sd]+' side</span></button></div></div>'}
const ringSvg=(rem,tot)=>{const r=78,C=2*Math.PI*r,f=Math.max(0,Math.min(1,rem/tot));
 return '<div class="ring"><svg width="176" height="176" viewBox="0 0 176 176" aria-hidden="true"><circle cx="88" cy="88" r="'+r+'" fill="none" stroke="rgba(17,24,39,.12)" stroke-width="10"/><circle id="ringp" cx="88" cy="88" r="'+r+'" fill="none" stroke="#8A5A00" stroke-width="10" stroke-linecap="round" stroke-dasharray="'+C.toFixed(1)+'" stroke-dashoffset="'+(C*(1-f)).toFixed(1)+'"/></svg><div><span id="swn">'+Math.max(0,Math.ceil(rem))+'</span><small>SECONDS</small></div></div>'};
const swLive='<div class="sr" id="swlive" aria-live="polite"></div>';
// Switch step: working sets (between the sides) and guided per-side stretches (w.gsw)
function vSwitch(){const w=S.wo,rem=(w.swEnd-clk())/1000;
 if(w.ld)return vLead(w,rem);
 let title,tl,name,sub,pill,extra='',dots,pct;
 if(w.gsw){const steps=gSteps(w,w.blk),st=steps[w.gi],nx=steps[w.gi+1],b=w.blk,items=blockItems(w,b),k=items.indexOf(st.id);
  const ns=nx.side;title=(b==='warmup'?'Warm-up ':'Cool-down ')+(k+1)+' of '+items.length+' · Switch';
  tl=tile(gSvg(w,nx),72);name=esc(gAlt(w,st.id)?ALT[st.id][0]:FX[st.id][0]);sub=(b==='warmup'?'Warm-up ':'Cool-down ')+(k+1)+' of '+items.length+' · '+SIDE_NAME[ns]+' · '+gDose(w,st.id);
  pill=SIDE_NAME[st.side]+' done';extra='<div class="mut sm" style="margin-top:12px;font-weight:600">'+SIDE_NAME[ns]+(st.ty==='reps'?': do the same, then tap ✓':' starts by itself — no Ready tap')+'</div>';
  dots={R:'todo',L:'todo'};dots[st.side]='done';dots[ns]='cur';pct=Math.round(w.gi/steps.length*100);
  return '<div class="full">'+sideTop(title,dots,pct)+switchBody(swHead(ns),tl,name,sub,pill,extra,rem,w)+'</div>'}
 const{st,pe,ex}=cur(),ns=SIDE_ORDER[1],wk=w.wt[st.e],sh=isSideHold(pe);
 title='Set '+(st.s+1)+' of '+pe.sets+' · Switch';tl=tile(CAT[ex][4],72);name=exLabel(pe);
 sub='Set '+(st.s+1)+' of '+pe.sets+' · '+SIDE_NAME[ns]+' · '+(sh?'Hold '+target(pe,st.s)+' s':w.s1+' reps');
 pill=sh?SIDE_NAME[SIDE_ORDER[0]]+' done':SIDE_NAME[SIDE_ORDER[0]]+' logged · '+w.s1+(CAT[ex][1]==='rw'?' × '+fk(wk)+' kg':'');
 if(sh&&w.hAuto)extra='<div class="mut sm" style="margin-top:12px;font-weight:600">'+SIDE_NAME[ns]+' starts by itself — no extra tap</div>';
 dots=dotsFor(null,true);pct=Math.round(w.si/w.steps.length*100);
 return '<div class="full">'+sideTop(title,dots,pct)+switchBody(swHead(ns),'<span class="tile" style="--s:72px"><svg class="ic'+(ns==='L'?' mir':'')+'" width="49" height="49" aria-hidden="true"><use href="#'+CAT[ex][4]+'"/></svg></span>',name,sub,pill,extra,rem,w)+'</div>'}
const swHead=ns=>'<div class="cap">Switch sides</div><h1 style="margin:2px 0 16px;font-size:34px">Switch to <span class="sw2'+(ns==='R'?' r':'')+'">'+SIDE_NAME[ns].toUpperCase()+'</span></h1>';
// head = the heading block; pill = optional "done" pill (the lead-in has none)
// lead-in (w.ld): Go now only, no +5 s (delivery lead, 14 Dec 2026); the 10 s Switch keeps +5 s
function switchBody(head,tl,name,sub,pill,extra,rem,w){
 return '<div class="nx sw">'+head+'<div class="g nextcard">'+tl+'<div class="sp"><h2 style="font-size:20px;margin:0">'+name+'</h2><div class="sm mut" style="margin-top:2px">'+sub+'</div></div></div>'+(pill?'<div style="margin-top:12px"><span class="pill ok">'+ic('i-check',16)+pill+'</span></div>':'')+extra+'<div class="swring">'+ringSvg(rem,w.swTot||SWITCH_S_MAIN)+'<button class="xb mute2" data-a="mute" aria-pressed="'+S.mute+'" aria-label="'+(S.mute?'Unmute alert sound':'Mute alert sound')+'">'+ic(S.mute?'i-bellx':'i-bell',22)+'</button></div>'+swLive+'</div>'+
 '<div class="sheet xf" style="padding-top:14px;background:transparent;border-top:0;backdrop-filter:none;-webkit-backdrop-filter:none"><div class="row2"><button class="btn l" data-a="swgo">Go now '+ic('i-play',20)+'</button>'+(w.ld?'':'<button class="p5" data-a="sw5" aria-label="Add 5 seconds">+5 s</button>')+'</div></div>'}
const sideSummary=i=>{const w=S.wo,st=w.steps[i],r=w.log[st.e][st.s];return '<div class="pr">Set '+(st.s+1)+' logged'+(r.weight_kg?' · '+fk(r.weight_kg)+' kg':'')+'</div><div class="row" style="justify-content:center;gap:10px"><span class="chp" style="background:#04392B">R '+(r.reps_r!=null?r.reps_r:'–')+'</span><span class="chp" style="background:#8A5A00">L '+(r.reps_l!=null?r.reps_l:'–')+'</span><button class="chp" style="background:#2C2C2E;color:#fff" data-a="redit" aria-label="Edit logged reps">Edit</button></div>'};
// Guided per-side stretch: Right ready/countdown, switch, Left countdown (starts by itself)
const gItemNo=(w,b,st)=>{const items=blockItems(w,b);return (b==='warmup'?'Warm-up ':'Cool-down ')+(items.indexOf(st.id)+1)+' of '+items.length};
const sideBig=(sp)=>sp.ty==='timed'?'<span>'+sp.s+'</span><small>s each side</small>':sp.ty==='rephold'?'<span>'+sp.reps+'</span><small>reps each side</small>':'<span style="font-size:40px">'+esc(sp.big)+'</span><small>each side</small>';
function vGuideSide(w,b,steps){const st=steps[w.gi],sd=st.side,sp=gSpec(w,st.id),k=w.gi+'',reps=st.ty==='reps';
 return '<div class="full">'+sideTop(gItemNo(w,b,st)+' · '+SIDE_NAME[sd],dotsFor(sd,false),Math.round(w.gi/steps.length*100))+sideStage(gSvg(w,st),sd)+
 '<div class="sheet"><h2>'+esc(gAlt(w,st.id)?ALT[st.id][0]:FX[st.id][0])+'</h2>'+sideBanner(sd)+gCueHtml(w,st.id,null)+altChips(w,st)+
 '<div class="tgt" style="margin:10px 0 2px">'+sideBig(sp)+'</div><div class="cap2" style="margin-bottom:14px">'+(reps?'Do both moves, then tap ✓':'Get in position, then tap Ready')+'</div><div style="height:12px"></div>'+
 (reps?'<button class="btn" data-a="gdone" data-v="'+k+'" aria-label="Complete '+SIDE_NAME[sd].toLowerCase()+' side">'+ic('i-check',34)+'</button>':'<button class="btn" data-a="gready" data-v="'+k+'" aria-label="Ready, start '+SIDE_NAME[sd].toLowerCase()+' side'+(sp.ty==='timed'?', '+gSecs(w,st.id)+' second hold':'')+'">Ready</button>')+'</div></div>'}
function vGuideSideRun(w,b,steps){const st=steps[w.gi],sd=st.side,nx=steps[w.gi+1],sec=gSecs(w,st.id),left=Math.max(0,Math.ceil((w.gEnd-clk())/1000));
 const col=sd==='R'?'#04392B':'#8A5A00',pct=Math.max(0,Math.min(100,Math.round((1-(w.gEnd-clk())/(sec*1000))*100)));
 const nxt=nx&&nx.side&&nx.id===st.id?'Next: switch to '+SIDE_NAME[nx.side]+' automatically':'Next: '+(nx?(gAlt(w,nx.id)?ALT[nx.id][0]:FX[nx.id][0]):(b==='warmup'?'First set':'Finish'))+', automatically';
 return '<div class="full">'+sideTop(gItemNo(w,b,st)+' · '+SIDE_NAME[sd],dotsFor(sd,false),Math.round(w.gi/steps.length*100))+sideStage(gSvg(w,st),sd)+
 '<div class="sheet"><h2>'+esc(gAlt(w,st.id)?ALT[st.id][0]:FX[st.id][0])+'</h2>'+sideBanner(sd)+gCueHtml(w,st.id,sec-(w.gEnd-clk())/1000)+
 '<div class="cdn" id="grest">'+left+'<small>SECONDS LEFT</small></div><div class="pbar2" role="progressbar" aria-valuenow="'+pct+'"><i id="gbar" style="width:'+pct+'%;background:'+col+'"></i></div>'+
 '<div class="hint">'+ic('i-redo',20)+' '+esc(nxt)+'</div></div></div>'}
// "Get into position" lead-in: the Switch screen's body (ring, Go now only) under a "Get READY" heading, for a main-set hold or a guided stretch
function vLead(w,rem){const gs=w.ld==='g'?gSteps(w,w.blk)[w.gi]:null,sd=gs?gs.side:(w.ld==='hold'&&isSideHold(cur().pe)?sideCur(w):null);   // per-side lead-in: small side chip in the Switch screen's side style (Sky Blue for Right)
 const hd='<div class="cap">Get into position</div><h1 style="margin:2px 0 16px;font-size:34px">Get <span class="sw2">READY</span>'+(sd?' <span class="sw2'+(sd==='R'?' r':'')+'" style="font-size:15px;vertical-align:middle;padding:3px 8px" role="status" aria-label="'+SIDE_NAME[sd]+' side">'+SIDE_NAME[sd].toUpperCase()+' SIDE</span>':'')+'</h1>',
  extra='<div class="mut sm" style="margin-top:12px;font-weight:600">The '+(gs&&gs.ty==='rephold'?'holds start by themselves':'timer starts by itself')+' — no extra tap</div>';
 if(w.ld==='hold'){const{st,pe,ex}=cur();
  return '<div class="full">'+topBar()+switchBody(hd,tile(CAT[ex][4],72),exLabel(pe),'Hold '+target(pe,st.s)+' s · set '+(st.s+1)+' of '+pe.sets,'',extra,rem,w)+'</div>'}
 const b=w.blk,steps=gSteps(w,b),st=steps[w.gi],f=gAlt(w,st.id)?ALT[st.id][0]:FX[st.id][0],sub=gItemNo(w,b,st)+(st.side?' · '+SIDE_NAME[st.side]:'')+' · '+gDose(w,st.id),
  top=st.side?sideTop(gItemNo(w,b,st)+' · '+SIDE_NAME[st.side],dotsFor(st.side,false),Math.round(w.gi/steps.length*100)):gTop(w,b,w.gi,steps.length);
 return '<div class="full">'+top+switchBody(hd,tile(gSvg(w,st),72),esc(f),sub,'',extra,rem,w)+'</div>'}
