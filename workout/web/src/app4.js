
// ---------- render ----------
const APP=$('#app');let lastKey='';
function render(){const sc=APP.querySelector('.scr,.rb'),st=sc&&sc.scrollTop,pk=[...APP.querySelectorAll('.picker')].map(p=>p.scrollLeft),key=S.screen+(S.wo?S.wo.si:'');
 const m={pair:vPair,profiles:vProfiles,today:vToday,cardio:vCardio,progress:vProgress,settings:vSettings,workouts:vWorkouts,wedit:vWEdit,flex:vFlex,active:vActive,rest:vRest,switch:vSwitch,final:vFinal,result:vResult}[S.screen];
 if((S.modal==='hmenu'||S.modal==='hdel')&&!histItem(S.hk)){S.modal=null;S.hk=null}   // N4: target row gone -> close the menu/dialog
 const mdH=mwModal();
 const fEl=document.activeElement,fA=fEl&&fEl!==document.body&&APP.contains(fEl)?fEl.dataset.a:null,fK=fA?fEl.dataset.k:null;   // N4: keep focus across re-renders
 APP.innerHTML=m()+(mdH!=null?mdH:(pfModal()||modal()))+(S.toast?'<div class="toast '+S.toast.c+(S.screen==='workouts'&&!S.modal?' mwb':'')+'" role="status">'+esc(S.toast.m)+'</div>':'');
 const af=APP.querySelector('[data-af]');if(af&&S.afFor!==S.modal)af.focus({preventScroll:true});S.afFor=af?S.modal:null;   // default focus (Cancel) only when the dialog opens
 if(fA&&document.activeElement===document.body){const f2=[...APP.querySelectorAll('[data-a]')].find(e=>e.dataset.a===fA&&e.dataset.k===fK);if(f2)f2.focus({preventScroll:true})}   // re-render replaced it: put focus back
 const sc2=APP.querySelector('.scr,.rb');if(sc2&&st&&key===lastKey)sc2.scrollTop=st;
 APP.querySelectorAll('.picker').forEach((p)=>{const b=p.querySelector('[aria-pressed=true]');p._sy=1;if(b)p.scrollLeft=b.offsetLeft-p.clientWidth/2+b.offsetWidth/2;setTimeout(()=>{p._sy=0},120);let st2;p.addEventListener('scroll',()=>{if(p._sy)return;clearTimeout(st2);st2=setTimeout(()=>{const mid=p.scrollLeft+p.clientWidth/2;let bestB=null,bestD=1e9;p.querySelectorAll('button[data-a=pick]').forEach(btn=>{const d=Math.abs(btn.offsetLeft+btn.offsetWidth/2-mid);if(d<bestD){bestD=d;bestB=btn}});if(bestB&&bestB.getAttribute('aria-pressed')!=='true')act.pick(bestB.dataset.v,bestB)},90)},{passive:true})});lastKey=key}
// ---------- actions ----------
// Unique cardio ids (Hale PR #17 N3): the first cardio entry carrying a base id keeps it (YYYYMMDD-<session>, so a cardio
// logged on a strength day stays linked to that workout for delete). A later save that would reuse a base id gets
// base + '-c' + n (n = 2, 3, ...), the lowest free one. Records are matched by exact id everywhere (client, compaction,
// history delete), so older ids, including the old '...x' browsed-day ids, keep working unchanged.
function cardioId(base){const used=new Set(DB.logs.filter(l=>l&&l.t==='cardio').map(l=>l.id));
 if(!used.has(base))return base;let n=2;while(used.has(base+'-c'+n))n++;return base+'-c'+n}
const act={noop(){},
tab(v){if(S.screen==='wedit'&&v!=='wedit'){S.modal=null;weLeave(()=>{S.screen=v;S.modal=null;render()});return}   // PR #19: leaving the workout editor with unsaved changes asks first
 if(v==='today'&&S.screen!=='today'){S.day=DOW[nowDate().getDay()];S.phOpen={wu:false,main:true,cd:false}}S.screen=v;S.modal=null;render()},
 selday(v){if(S.day===v)return;S.day=v;S.phOpen={wu:false,main:true,cd:false};S._daySwap=1;render()},
 startcardio(){const c=((planFor(iso(nowDate())).days[S.day]||{}).cardio);if(c)S.cd={mode:CM[c.mode]?c.mode:'zone2_walk',duration_min:c.duration_min,speed_kmh:mid(c.speed_kmh),incline_pct:mid(c.incline_pct),distance_km:''};S.screen='cardio';S.modal=null;render()},
 phtg(v){S.phOpen=S.phOpen||{wu:false,main:true,cd:false};S.phOpen[v]=!S.phOpen[v];render()},
start(){startWorkout();render()},
// Slider gate (Cody, PR #18): swiping / activating the Home slider on a browsed day asks first; today's own day starts straight away.
// act.start / act.startcardio stay the direct "do it" actions (confirm button, tests).
sliderGo(a){if((a==='start'||a==='startcardio')&&S.screen==='today'&&S.day!==DOW[nowDate().getDay()]){S.ask=a;S.modal='askday';render();return}
 const f=act[a];if(f)f()},
askgo(){const a=S.ask;S.modal=null;S.ask=null;const f=act[a];if(f)f();else render()},
finalback(){finalBack()},
resume(){S.wo=S.draft.wo;S.screen=S.draft.screen;S.draft=null;if(S.screen==='flex'&&S.wo.gi==null){S.wo.gi=0;S.wo.gph='ready'}   // draft from the old checklist
 if(S.screen==='rest'&&S.wo.si>=S.wo.steps.length-1)afterFinalSet();   // draft left on the old final-set rest screen
 const l=Math.ceil((S.wo.restEnd-clk())/1000);if(S.screen==='rest'&&l>0&&S.wo.si<S.wo.steps.length-1)api.buddy({event:'rest_start',s:Math.min(900,l),next:restNext()});if(gLcdBusy()){const g=Math.ceil((S.wo.gEnd-clk())/1000);if(g>0)api.buddy({event:'rest_start',s:Math.min(900,g),next:gResting()?lcdStep(S.wo,gStep()):gRunNext()})}
 if(S.screen==='switch'){const q=Math.ceil((S.wo.swEnd-clk())/1000);if(q>0)api.buddy({event:'rest_start',s:Math.min(900,q),next:switchNext()})}   // N1: draft resumed on the Switch screen: show the switch countdown on the LCD again (queued)
 render()},
// Test seam only (no button calls it): jump past the guided warm-up / cool-down, as the old checklist Start did
fnext(){leaveBlock();save();render()},
discard(){S.draft=null;try{localStorage.removeItem(dkey())}catch(e){}render()},
alt(v){S.wo.alt[v]=!S.wo.alt[v];render()},
// Ready / check carry the step index they were rendered for; a repeat or stale tap is ignored
// A timed item gets the 5 s lead-in first. (A per-side item's second side never comes through Ready: advanceSwitch starts it, so it has no lead-in.)
// Timed and per-rep hold items: Ready starts the transition countdown (5 s warm-up / 8 s cool-down, Go now only), then the run. A primer's second set has no countdown: its 20 s rest was it.
gready(v){const w=S.wo;if(!w||S.screen!=='flex'||w.gph!=='ready'||+v!==w.gi)return;const st=gSteps(w,w.blk)[w.gi];if(!st||st.ty==='reps')return;
 if(st.set>0){gBegin(w);save();render();return}
 leadStart('g')},
// The check: a rep item's finish, and a per-rep hold run's finish (always there, early or late). No skip anywhere.
gdone(v){const w=S.wo;if(!w||S.screen!=='flex'||+v!==w.gi)return;const st=gSteps(w,w.blk)[w.gi];if(!st)return;
 if(st.ty==='reps'&&w.gph==='ready'){gAdvance(w.gi,false);return}
 if(st.ty==='rephold'&&w.gph==='run'){api.buddy({event:'rest_end'});gAdvance(w.gi,false)}},   // always clear the LCD's HOLD screen first, also after a late check (the firmware never clears HOLD itself and ignores rest_end when no rest is active); a switch / rest queues its own countdown after
grskip(){gRestEnd(false)},
done:doneStep,
// per-side pages
srep(v){const w=S.wo;if(!sideActive()||w.sph==='sw')return;const c=w.sv==null?0:w.sv,nv=clamp(c+ +v,0,99);if(nv===c){rbEl('.stp');return}w.sv=nv;save();render()},
swedit(){const w=S.wo;if(!sideActive())return;w.swEdit=1;render()},
swgo(){advanceSwitch(false)},
sw5(){const w=S.wo;if(!w||S.screen!=='switch'||w.ld)return;   // no +5 s on the lead-in
 w.swEnd+=5000;w.swTot=(w.swTot||SWITCH_S_MAIN)+5;const l=Math.ceil((w.swEnd-clk())/1000);if(l>0)api.buddy({event:'rest_start',s:Math.min(900,l),next:switchNext()});save();render();pulseEl('[data-a="sw5"]')},
redit(){const w=S.wo;if(!w||(S.screen!=='rest'&&S.screen!=='final'))return;w.rEdit=1;render()},
pick(v,el){const w=S.wo,i=+el.dataset.i,st=w.steps[i],r=w.log[st.e][st.s],sd=el.dataset.sd;if(r.duration_sec!=null)r.duration_sec=+v;
 else if(sd){w.rt=w.rt||{};if(sd==='l'){r.reps_l=+v;if(!w.rt[i])r.reps_r=+v}else{w.rt[i]=1;r.reps_r=+v}r.reps=Math.min(r.reps_l,r.reps_r)}   // reps = min(L,R) (Sage §B)
 else r.reps=+v;save();render()},
lrtg(v,el){const w=S.wo,ex=w.exs[w.steps[+el.dataset.i].e].ex;w.lr=w.lr||{};const on=w.lr[ex]!==false;w.lr[ex]=!on;
 w.pend.forEach(j=>{const s=w.steps[j];if(w.exs[s.e].ex!==ex)return;const r=w.log[s.e][s.s];if(on){delete r.reps_l;delete r.reps_r}else{r.reps_l=r.reps;r.reps_r=r.reps;if(w.rt)delete w.rt[j]}});save();render()},

wt(v,el){const w=S.wo,ix=String(el.dataset.i).split('.'),e=ix[0];w.wt[e]=+v;if(ix[1]!=null)w.log[e][ix[1]].weight_kg=+v;save();render()},
cust(v,el){const k=el.dataset.i,w=S.wo;w.cust[k]=!w.cust[k];render()},
cw(v,el){const w=S.wo,e=String(el.dataset.i).split('.')[0],curW=w.wt[e],n=clamp(+(curW+ +v).toFixed(1),0,100);if(n===curW){rbEl('.cust');return}w.wt[e]=n;w.pend.forEach(i=>{const s=w.steps[i];if(String(s.e)===e)w.log[s.e][s.s].weight_kg=n});save();render()},
next:nextStep,
// Start tap on a main-set hold: 5 s lead-in first, then the real timer (leadEnd). Stop timer still stops it at once.
hold(){if(S.screen!=='active')return;if(S.hold){S.hold=null;render()}else leadStart('hold')},
quit(){S.modal='quit';S.qPause=clk();render()},
// Keep going: the time spent in the quit dialog is given back to every running countdown, so nothing expires behind the dialog
mkeep(){S.modal=null;const w=S.wo;if(w&&S.qPause!=null){const d=clk()-S.qPause;['restEnd','swEnd','gEnd','hT0'].forEach(k=>{if(w[k]!=null)w[k]+=d});if(S.hold)S.hold+=d;hudResync()}S.qPause=null;save();render()},

mend(){sidePartial();hudRestEnd();if(gLcdBusy()||S.screen==='switch')api.buddy({event:'rest_end'});S.modal=null;S.wo.end=clk();S.screen='result';save();render()},
mdiscard(){hudRestEnd();if(gLcdBusy()||S.screen==='switch')api.buddy({event:'rest_end'});S.modal=null;S.wo=null;S.screen='today';save();render()},
rate(v,el){const w=S.wo,k=el.dataset.k;w[k]=w[k]===+v?null:+v;render()},
finalgo(){finalGo()},
finish(){const ln=sessionLine();S.wo=null;S.screen='today';save();api.post(ln).then(()=>{toast(('Saved to Buddy · '+snm(ln.session)).replace(/ /g,'\u00a0'));api.react({event:'workout_done',session:ln.session})}).catch(err=>{DB.logs=DB.logs.filter(x=>x!==ln);toast('Save failed ('+err.message+') — not saved to Buddy','t503',5000);render()});toast('Saving…');render()},
cmode(v){S.cd.mode=v;render()},
cstep(v,el){const f=el.dataset.f,x=+S.cd[f]||0,nx=+Math.max(0,x+ +v).toFixed(1);if(nx===x){rbEl('#cf-'+f);return}S.cd[f]=nx;render()},
csave(){pulseEl('[data-a="csave"]');const c=S.cd,nd=nowDate(),dk=DOW[nd.getDay()],day=planFor(iso(nd)).days[dk]||PLAN.days[dk],ln={t:'cardio',id:cardioId(iso(nd).replace(/-/g,'')+'-'+day.session),date:iso(nd),session:day.session,mode:c.mode,duration_min:+c.duration_min,speed_kmh:+c.speed_kmh,incline_pct:+c.incline_pct};if(c.distance_km!=='')ln.distance_km=+c.distance_km;api.post(ln).then(()=>{toast('Cardio saved');api.react({event:'workout_done',session:ln.session})}).catch(err=>{DB.logs=DB.logs.filter(x=>x!==ln);toast('Cardio save failed ('+err.message+')','t503',5000);render()});toast('Saving…')},
pgm(v){S.pg.m=v;render()},pgb(v){S.pg.b=v;render()},
rpv(v){S.rp.v=v;render()},
setv(v){S.setv=v==='backup'?'backup':'profile';render()},
rpr(v){S.rp.r=v;S.rp.sel={};render()},
rptr(v){S.rp.tr=v;delete S.rp.sel.tr;render()},
rpexm(v,el){const ex=(el&&el.dataset.ex)||S.rp.ex||'pullup';S.rp.ex=ex;S.rp.exm[ex]=v;delete S.rp.sel.ex;render()},
rpcm(v){S.rp.cm=v;delete S.rp.sel.cd;render()},
rpbm(v){S.rp.bm=v;delete S.rp.sel.bd;render()},
chpick(v,el){S.rp.sel[el.dataset.c]=+v;render()},
rppr(){S.rp.prAll=!S.rp.prAll;render()},
rpft(v){S.rp.fl.t=v;if(v==='cardio'||v==='body')S.rp.fl.ex='';S.rp.n=20;render()},
rpclear(){S.rp.fl={t:'all',ex:''};S.rp.n=20;render()},
rphopen(v){S.rp.open[v]=!S.rp.open[v];render()},
hdelask(){S.modal='hdel';render()},
hdelgo(){const k=S.hk,it=histItem(k);S.modal=null;S.hk=null;if(!it)return render();delete S.rp.open[k];
 api.del(it.t,it.id).then(()=>toast('Workout deleted')).catch(err=>{toast('Delete failed ('+err.message+') — reloading from Buddy','t503',5000);api.loadAll(true)});toast('Deleting…');render()},
rpmore(){S.rp.n+=20;render()},
bodyopen(){S.modal='body';render()},
bsave(){const g=k=>+$('#b-'+k).value,nd=nowDate(),ln={t:'body',id:iso(nd).replace(/-/g,'')+'-body',date:iso(nd)};['weight_kg','body_fat_pct','subcutaneous_fat_kg','lean_mass_kg','visceral_fat'].forEach(k=>ln[k]=g(k));S.modal=null;api.post(ln).then(()=>toast('Body stats saved')).catch(err=>{DB.logs=DB.logs.filter(x=>x!==ln);toast('Body stats save failed ('+err.message+')','t503',5000);render()});render()},
xfull(){const d=iso(nowDate()).replace(/-/g,'');dl('buddy-backup-'+d+'.json',backup(false));S.lastBackup=iso(nowDate());lsSet('bd_last_backup',S.lastBackup);toast('Backup downloaded')},
xplan(){const d=iso(nowDate()).replace(/-/g,'');dl('buddy-plan-'+d+'.json',backup(true));toast('Plan downloaded')},
xcsv(){const r=[['date','session','exercise','set','reps','weight_kg','duration_sec','completed','rpe','reps_l','reps_r','level','clean']];sess().forEach(s=>s.ex.forEach(e=>e.sets.forEach((x,i)=>r.push([s.date,s.session,e.ex,i+1,x.reps??'',x.weight_kg??'',x.duration_sec??'',x.completed!==false,s.effort_rpe??'',x.reps_l??'',x.reps_r??'',x.level??'',x.clean??'']))));dl('buddy-sessions.csv',csv(r),'text/csv');toast('CSV downloaded')},
xbody(){const r=[['date','weight_kg','body_fat_pct','subcutaneous_fat_kg','lean_mass_kg','visceral_fat']];kind('body').forEach(b=>r.push([b.date,b.weight_kg,b.body_fat_pct,b.subcutaneous_fat_kg,b.lean_mass_kg,b.visceral_fat]));dl('buddy-body.csv',csv(r),'text/csv');toast('CSV downloaded')},
impmode(v){S.imp.mode=v;render()},
impgo(){if(S.imp.mode==='replace'){S.modal='replace';render()}else applyImp()},
impreplace(){dl('buddy-backup-before-replace-'+iso(nowDate()).replace(/-/g,'')+'.json',backup(false));S.modal=null;applyImp()},
mute(){S.mute=!S.mute;lsSet('bd_mute',S.mute?'1':'0');if(!S.mute)beep();render()},
async pairgo(){
  const P=S.pair;if(P.pin.length<6||P.lock>clk())return;
  try{
    const r=await api.pair(P.pin);
    if(r.ok){lsSet('bd_profiles_seen','1');P.err='';toast('PIN accepted · this device is remembered');await pfBoot();return}
    P.pin='';
    if(r.locked){P.lock=clk()+r.locked*1000;P.err='';setTimeout(render,r.locked*1000)}
    else{P.tries=Math.max(1,P.tries-1);P.err='Wrong PIN · '+P.tries+' tries left'}
  }catch(e){P.err='Cannot reach Buddy — check Wi-Fi'}
  render();
},
};
function parseImp(txt,name){let j;try{j=JSON.parse(txt)}catch(e){return toast('Not a valid backup file')}
 if(!j||typeof j!=='object'||j.schema!==1||!j.plan||typeof j.plan!=='object'||!j.plan.days||typeof j.plan.days!=='object')return toast('Backup schema not recognised');
 if(JSON.stringify(j.plan).length>65536)return toast('Plan exceeds 64 KB device limit');
 const pv=validatePlan(j.plan);if(pv.err)return toast(pv.err,'t503',5000);   // Slice 5 hard errors (Sage §C4)
 if(j.meta&&JSON.stringify(j.meta).length>8192)return toast('Meta exceeds 8 KB device limit');
 const lines=[];const logsObj=j.logs||{};if(typeof logsObj!=='object'||Array.isArray(logsObj))return toast('Invalid logs object');
 for(const[mk,t]of Object.entries(logsObj)){
  if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(mk)||typeof t!=='string'||t.length>262144)return toast('Invalid log month: '+mk);
  for(const raw of t.split('\n')){
   const s=raw.trim();if(!s)continue;
   if(s.length>8192)return toast('Log line exceeds 8 KB limit');
   let o;try{o=JSON.parse(s)}catch(e){return toast('Malformed JSON line in '+mk)}
   if(!o||typeof o!=='object'||!['session','cardio','body','milestone'].includes(o.t)||typeof o.id!=='string'||typeof o.date!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(o.date))return toast('Invalid log record in '+mk);
   const badNum=v=>v!=null&&(typeof v!=='number'||!Number.isFinite(v));
   if(o.t==='session'){
    if(badNum(o.duration_min)||badNum(o.effort_rpe)||(o.ex!=null&&!Array.isArray(o.ex)))return toast('Invalid session fields in '+mk);
    if(o.ex)for(const e of o.ex){if(!e||typeof e!=='object'||!Array.isArray(e.sets))return toast('Invalid exercise in '+mk);for(const st of e.sets){if(!st||typeof st!=='object'||badNum(st.reps)||badNum(st.duration_sec)||badNum(st.weight_kg)||badNum(st.reps_l)||badNum(st.reps_r)||badNum(st.level))return toast('Invalid set numbers in '+mk)}}
   }else if(o.t==='cardio'){
    if(badNum(o.duration_min)||badNum(o.speed_kmh)||badNum(o.incline_pct)||badNum(o.distance_km))return toast('Invalid cardio numbers in '+mk);
   }else if(o.t==='milestone'){
    if(badNum(o.level)||badNum(o.from))return toast('Invalid milestone in '+mk);
   }else if(o.t==='body'){
    if(badNum(o.weight_kg)||badNum(o.body_fat_pct)||badNum(o.lean_mass_kg)||badNum(o.subcutaneous_fat_kg)||badNum(o.visceral_fat))return toast('Invalid body numbers in '+mk);
   }
   lines.push(o);
  }
 }
 const ss=lines.filter(l=>l.t==='session'&&!l.deleted).map(l=>l.date).sort();
 S.imp={name,plan:j.plan,meta:j.meta,lines,n:ss.length,from:ss[0],to:ss[ss.length-1],pv:j.plan.version||'',mode:'merge',warn:pv.warn,nov:pv.n,cyc:pv.cyc};render()}
function applyImp(){const im=S.imp,prevLogs=DB.logs.slice(),prevPlan=DB.plan,prevMeta=DB.meta;
 const lines=im.lines.filter(l=>!isSeed(l));   // an old backup's seed records are never written back
 if(im.mode==='replace'){DB.logs=lines.slice()}else{const m=new Map(DB.logs.map(l=>[l.t+':'+l.id,l]));lines.forEach(l=>m.set(l.t+':'+l.id,l));DB.logs=[...m.values()]}
 const ps=[api.putPlan(migratePlan(im.plan))];if(im.meta)ps.push(api.putMeta(im.meta));
 const byM=monthLogs();Object.entries(byM).forEach(([m,ndjson])=>ps.push(api.putMonth(m,ndjson)));
 const n=im.lines.length,mode=im.mode,warn=im.warn||0;S.imp=null;toast('Importing…');render();
 Promise.all(ps).then(()=>{toast(warn?'Imported · '+warn+' override'+(warn>1?'s':'')+' ignored':'Imported '+n+' log lines ('+mode+')');render()}).catch(err=>{DB.logs=prevLogs;DB.plan=prevPlan;DB.meta=prevMeta;toast('Import failed ('+err.message+') — Buddy kept previous data','t503',5000);api.loadAll();render()})}
Object.assign(act,OTA_ACT);   // Slice 7
// ---------- events ----------
APP.addEventListener('click',unlockAudio,{once:true});
// History long-press (550 ms, finger still) opens the delete menu; contextmenu (right-click, Android
// long-press, Shift+F10) does too. The click that ends a long-press is swallowed so the row doesn't toggle.
let lpT=null,lpXY=null,lpFired=false;
const lpOpen=(k,press)=>{lpFired=!!press;S.hk=k;S.modal='hmenu';render()};   // press: a finger is still down, its click follows
APP.addEventListener('pointerdown',e=>{lpFired=false;clearTimeout(lpT);lpT=null;const el=e.target.closest('[data-lp]');if(!el||S.modal)return;lpXY=[e.clientX,e.clientY];lpT=setTimeout(()=>{lpT=null;lpOpen(el.dataset.lp,1)},550)});
['pointerup','pointercancel'].forEach(t=>APP.addEventListener(t,()=>{clearTimeout(lpT);lpT=null}));
APP.addEventListener('pointermove',e=>{if(lpT&&Math.hypot(e.clientX-lpXY[0],e.clientY-lpXY[1])>10){clearTimeout(lpT);lpT=null}});
APP.addEventListener('contextmenu',e=>{const el=e.target.closest('[data-lp]');if(!el)return;e.preventDefault();clearTimeout(lpT);lpT=null;if(S.modal!=='hmenu')lpOpen(el.dataset.lp)});
let swD=null,swSwallow=false;
APP.addEventListener('pointerdown',e=>{const tr=e.target.closest('[data-swipe]');if(!tr)return;const th=tr.querySelector('.swthumb'),fl=tr.querySelector('.swfill'),lb=tr.querySelector('.swlbl'),mx=Math.max(1,tr.clientWidth-54);swD={tr,th,fl,lb,x0:e.clientX,mx,dx:0,drag:false,id:e.pointerId};th.style.transition=fl.style.transition='none';try{tr.setPointerCapture(e.pointerId)}catch(err){}});
APP.addEventListener('pointermove',e=>{if(!swD||e.pointerId!==swD.id)return;const dx=clamp(e.clientX-swD.x0,0,swD.mx);if(dx>6)swD.drag=true;if(!swD.drag)return;swD.dx=dx;swD.th.style.transform='translateX('+dx+'px)';swD.fl.style.width=(dx+50)+'px';if(swD.lb)swD.lb.style.opacity=String(Math.max(0.25,1-dx/swD.mx))});
const swEnd=e=>{if(!swD||e.pointerId!==swD.id)return;const d=swD;swD=null;try{d.tr.releasePointerCapture(e.pointerId)}catch(err){}
 if(!d.drag)return;swSwallow=true;setTimeout(()=>{swSwallow=false},60);
 if(d.dx>=d.mx*0.75){d.th.style.transition='transform .12s ease-out';d.th.style.transform='translateX('+d.mx+'px)';d.fl.style.width='100%';d.tr.classList.add('pulse-go');setTimeout(()=>act.sliderGo(d.tr.dataset.a),140)}
 else{d.th.style.transition='transform .22s ease-out';d.fl.style.transition='width .22s ease-out';d.th.style.transform='translateX(0)';d.fl.style.width='54px';if(d.lb)d.lb.style.opacity='1'}};
APP.addEventListener('pointerup',swEnd);APP.addEventListener('pointercancel',swEnd);
APP.addEventListener('keydown',e=>{const tr=e.target.closest('[data-swipe]');if(!tr||(e.key!=='Enter'&&e.key!==' '))return;e.preventDefault();tr.classList.add('pulse-go');act.sliderGo(tr.dataset.a)});
APP.addEventListener('click',e=>{if(lpFired||swSwallow){lpFired=false;swSwallow=false;e.stopImmediatePropagation();return}},true);
APP.addEventListener('click',e=>{const el=e.target.closest('[data-a]');if(!el)return;if(el.dataset.swipe)return act.sliderGo(el.dataset.a);   // a tap on the slider counts as activating it
 const f=act[el.dataset.a];if(f)f(el.dataset.v,el)});
APP.addEventListener('change',e=>{const el=e.target,c=el.dataset.c;if(c==='pgex'){S.pg.ex=el.value;render()}else if(c==='rpex'){S.rp.ex=el.value;delete S.rp.sel.ex;render()}else if(c==='rpfex'){S.rp.fl.ex=el.value;S.rp.n=20;render()}else if(c==='impfile'&&el.files[0]){const f=el.files[0];f.text().then(t=>parseImp(t,f.name))}else if(c==='otafile'&&el.files[0])otaPick(el.files[0]);else if(c==='mwcopy'){S.mwn.copy=el.value;render()}});
APP.addEventListener('input',e=>{const el=e.target;if(el.dataset.i==='pfname'){PF.f.name=[...el.value].slice(0,16).join('');el.value=PF.f.name;const pv=document.querySelector('.pfprev .pfav');if(pv)pv.textContent=pfInit(PF.f.name.trim()||'?');const b=$('#pfgo');if(b)b.disabled=!PF.f.name.trim();const c=$('#pfnc');if(c)c.textContent=[...PF.f.name].length+'/16';const nm=PF.f.name.trim().toLowerCase(),d=$('#pfdup');if(d)d.textContent=nm&&PF.list.some(p=>p.name.toLowerCase()===nm&&p.id!==PF.f.id)?'Another profile already has this name':''}else if(el.dataset.i==='mwname'){S.mwn.name=el.value;const n=wclean(el.value),ok=!!n;const b=$('#mwngo');if(b)b.disabled=!ok;const c=$('#mwnc');if(c)c.textContent=el.value.length+'/24';const d=$('#mwdup');if(d)d.textContent=ok&&nameTaken(n,S.mwn.skip)?'You already have a workout called this':''}
 else if(el.dataset.i==='mwq'){S.mwp.q=el.value;const p=$('#mwpl');if(p)p.innerHTML=pickRows()}
 else if(el.dataset.i==='notes'){S.wo.notes=el.value;const c=$('#ntc');if(c)c.textContent=el.value.length+'/500';save()}else if(el.dataset.i==='pin'){S.pair.pin=el.value.replace(/\D/g,'').slice(0,6);el.value=S.pair.pin;const b=$('#pairgo');if(b)b.disabled=S.pair.pin.length<6}else if(el.dataset.i==='cd'){S.cd[el.dataset.f]=el.value;if(el.dataset.f==='distance_km')el.classList.toggle('est',!el.value)}});
// ---------- deterministic timer tick (Hale seam: window.__BUDDY_TEST__.tick()) ----------
function tick(){if(S.modal==='quit'&&S.wo)return;   // quit dialog open: countdowns are paused (see mkeep)
 const w=S.wo,n=clk();const el=$('#el');if(el&&w)el.textContent=mmss(elapsed());
 if(S.screen==='rest'&&w&&w.si<w.steps.length-1){const l=Math.ceil((w.restEnd-n)/1000),r=$('#rest');if(r)r.firstChild.nodeValue=Math.max(0,l);const rb=$('#rbar'),rt=w.restTot||(w.steps[w.si]&&w.steps[w.si].rest)||90;if(rb)rb.style.width=Math.max(0,Math.min(100,(1-(w.restEnd-n)/(rt*1000))*100))+'%';if(l<=0&&!w.beeped){w.beeped=1;beep();advanceRest(true)}else if(l>0)w.beeped=0}   // 0 s: alert, then move on by itself
 if(S.hold&&S.screen==='active'){const l=(S.hold-n)/1000,h=$('#hold');if(h)h.textContent=mmss(Math.max(0,l));if(l<=0){beep();doneStep()}}
 if(S.screen==='switch'&&w){const ms=w.swEnd-n,l=Math.ceil(ms/1000),e=$('#swn');if(e)e.firstChild.nodeValue=Math.max(0,l);
  const rp=$('#ringp');if(rp){const C=2*Math.PI*78;rp.setAttribute('stroke-dashoffset',(C*(1-Math.max(0,Math.min(1,ms/((w.swTot||SWITCH_S_MAIN)*1000))))).toFixed(1))}
  const lv=$('#swlive');if(lv&&(l===10||l===5||l===0)&&w.swAnn!==l){w.swAnn=l;lv.textContent=l===0?'Go':l+' seconds'}
  if(l<=0){if(!w.ld)beep();advanceSwitch(true)}}   // the alert marks a real timer's 0 s; the lead-in ends silently
 if(gResting()){const l=Math.ceil((w.gEnd-n)/1000),r=$('#grs');if(r)r.firstChild.nodeValue=Math.max(0,l);const grb=$('#grbar'),gt=w.gRT||20;if(grb)grb.style.width=Math.max(0,Math.min(100,(1-(w.gEnd-n)/(gt*1000))*100))+'%';if(l<=0){beep();gRestEnd(true)}}   // primer rest: the normal rest at 0 (alert, then the next set's Ready page by itself)
 if(gRunning()){const gs=gStep();
  if(gs&&gs.ty==='rephold')holdTick(w);                       // per-rep holds: soft beep per hold, never auto-finishes (the check does)
  else{const l=Math.ceil((w.gEnd-n)/1000),g=$('#grest');if(g)g.firstChild.nodeValue=Math.max(0,l);const gb=$('#gbar');if(gb&&gs)gb.style.width=Math.max(0,Math.min(100,(1-(w.gEnd-n)/(gSecs(w,gs.id)*1000)))*100)+'%';
   const hc=$('#gcue');if(hc&&hc.dataset.ph!==undefined&&gs&&String(gSecs(w,gs.id)*1000-(w.gEnd-n)>=gSpec(w,gs.id).half[0]*1000?1:0)!==hc.dataset.ph){softBeep();render()}   // arm circles: the cue changes at 30 s (circles -> pass-throughs), marked by ONE soft beep (delivery lead Q6, same beep as the per-hold beeps)
   if(l<=0){beep();gAdvance(w.gi,true)}}}   // 0 s: alert, then next step by itself
 if(S.ft){const l=(S.ft.end-n)/1000,b=$('#ft-'+S.ft.key.replace(/\|/g,'\\|'));if(b)b.textContent=mmss(Math.max(0,l));if(l<=0){const f=S.ft,w2=S.wo;beep();w2.ftd=w2.ftd||{};w2.ftd[f.key]=1;const f0=FX[f.id];if(!f0[4]||(w2.ftd[f.id+'|L']&&w2.ftd[f.id+'|R']))w2[f.b][f.id]=true;S.ft=null;save();render()}}}
setInterval(tick,250);
// ---------- init ----------
window.__BUDDY_TEST__=Object.assign(window.__BUDDY_TEST__||{},{tick,render,S,DB,api,act,csv,planFor,validatePlan,migratePlan,isOldDefaultPlan,setVol,volume,PLAN,snm,sha256,otaCheck,gSteps,SIDE_ORDER,sessionLine,hudAscii,best,baseFor,lastFor,target,planW,isSeed,histItem,kind,GX,gSpec,holdPlan,holdState,primer,isSideHold,fxItems,fxMins});
//@TEST@

