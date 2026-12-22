
// ---------- helpers ----------
const $=s=>document.querySelector(s),esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const ic=(id,s=24,c='i')=>'<svg class="'+c+'" width="'+s+'" height="'+s+'" aria-hidden="true"><use href="#'+id+'"/></svg>';
const tile=(id,s=48)=>'<span class="tile" style="--s:'+s+'px">'+ic(id,Math.round(s*.68),'ic')+'</span>';
const mmss=s=>{s=Math.max(0,Math.round(s));return Math.floor(s/60)+':'+p2(s%60)};
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v)),num=v=>v==null||v===''?null:+v,fk=n=>String(+(+n).toFixed(1)),nf=n=>Math.round(n).toLocaleString('en-AU');
const lsGet=k=>{try{return localStorage.getItem(k)}catch(e){return null}};
const lsSet=(k,v)=>{try{if(v==null)localStorage.removeItem(k);else localStorage.setItem(k,v)}catch(e){}};
const pulseEl=(sel)=>{const e=$(sel);if(!e)return;e.classList.remove('pulse-go');void e.offsetWidth;e.classList.add('pulse-go')};
const rbEl=(sel)=>{const e=$(sel);if(!e)return;e.classList.remove('rb');void e.offsetWidth;e.classList.add('rb')};
const S={screen:'today',phOpen:{wu:false,cd:false},day:DOW[nowDate().getDay()],wo:null,modal:null,toast:null,pg:{ex:'pullup',m:'top',b:'wt'},setv:'profile',rp:{v:'charts',r:'12w',tr:'vol',ex:null,exm:{},cm:'min',bm:'weight_kg',sel:{},prAll:false,fl:{t:'all',ex:''},n:20,open:{}},cd:null,imp:null,ft:null,coll:false,q:0,body:null,lastBackup:lsGet('bd_last_backup'),paired:!!lsGet('bd_key'),pair:{pin:'',err:'',tries:5,lock:0},pf:{list:[],cur:null,rem:lsGet('bd_remember')!=='0',gone:null,f:null,sw:null,back:null,max:8},mute:lsGet('bd_mute')==='1',status:null,online:true,bd:null,abOpen:false};
const DB={plan:PLAN,meta:{schema_version:1,units:'kg',device_name:'Desktop Buddy'},logs:[],etags:{},months:new Map(),logsLoaded:false};
// ---------- ESP32 device API: single-flight queue + X-Buddy-Key + 503 Retry-After (architecture §11-12) ----------
function saveQ(){lsSet('bd_q',api.q.length?JSON.stringify(api.q.map(x=>({m:x.m,u:x.u,b:x.b,h:x.h,p:x.p}))):null)}
// untagged queue items were queued before profiles: they belong to p1 (Cody)
function loadQ(){try{const raw=JSON.parse(lsGet('bd_q')||'[]');if(Array.isArray(raw))raw.forEach(x=>api.q.push({m:x.m,u:x.u,b:x.b,h:x.h||{},p:x.p||'p1',res:()=>{},rej:()=>{}}))}catch(e){}S.q=api.q.length}
const api={
  q:[],busy:false,retryTimer:null,
  key(){return lsGet('bd_key')||''},
  setKey(k){lsSet('bd_key',k);S.paired=!!k},
  // Profiles: every data request names its profile (X-Buddy-Profile).
  prof:null,
  async raw(method,url,body,extraHeaders){
    const headers=Object.assign({},extraHeaders||{});
    const k=api.key();
    if(k&&url!=='/api/pair'&&url!=='/api/ping'&&url!=='/api/health')headers['X-Buddy-Key']=k;
    const pp=extraHeaders&&extraHeaders['X-Buddy-Profile']||api.prof;
    if(pp&&!headers['X-Buddy-Profile'])headers['X-Buddy-Profile']=pp;
    const opts={method,headers,cache:'no-store'};
    if(body!=null)opts.body=body;
    const r=await fetch(url,opts);
    if(r.status===401&&url!=='/api/pair'){api.setKey(null);S.modal=null;S.screen='pair';S.pair.err='This device is no longer trusted — please enter the PIN again';render();pairPinShow()}
    return r;
  },
  enqueue(method,url,body,headers){
    return new Promise((res,rej)=>{api.q.push({m:method,u:url,b:body,h:headers||{},p:api.prof||'p1',res,rej});S.q=api.q.length;saveQ();pump()});
  },
  rebuildLogs(){
    const merged=new Map();
    [...DB.months.keys()].sort().forEach(m=>{
      (DB.months.get(m).lines||[]).forEach(l=>{if(!isSeed(l))merged.set(l.t+':'+l.id,l)});   // old seed: never part of the history
    });
    DB.logs=[...merged.values()];
  },
  invalidateMonth(m){if(m)DB.months.delete(m)},
  post(line){
    DB.logs.push(line);
    const month=(line.date||iso(nowDate())).slice(0,7);
    const c=DB.months.get(month);
    if(c){c.lines.push(line);c.bytes=-1}
    const body=JSON.stringify(line).replace(/[\r\n]+/g,' ');
    return api.enqueue('POST','/api/log/'+month,body,{'Content-Type':'application/json'});
  },
  putPlan(plan){
    DB.plan=plan;
    const h={'Content-Type':'application/json'};
    if(DB.etags.plan)h['If-Match']=DB.etags.plan;
    return api.enqueue('PUT','/api/plan',JSON.stringify(plan),h);
  },
  putMeta(meta){
    DB.meta=meta;
    const h={'Content-Type':'application/json'};
    if(DB.etags.meta)h['If-Match']=DB.etags.meta;
    return api.enqueue('PUT','/api/meta',JSON.stringify(meta),h);
  },
  // History delete: drop the record from every cached month now (charts, PRs, targets and the baseline
  // are all derived from DB.logs, so they recompute on the next render), then queue the device delete
  // behind any pending writes (FIFO), so a queued POST of the same record can never land after it.
  del(t,id){
    const k=t+':'+id,gone=l=>l&&(l.t+':'+l.id===k||(t==='session'&&l.t==='cardio'&&l.id===id));   // a workout takes its attached cardio (same id) with it
    DB.months.forEach(c=>{if(c.lines.some(gone)){c.lines=c.lines.filter(l=>!gone(l));c.bytes=-1}});
    DB.logs=DB.logs.filter(l=>!gone(l));
    return api.enqueue('DELETE','/api/log?t='+encodeURIComponent(t)+'&id='+encodeURIComponent(id),null,{});
  },
  putMonth(month,ndjson){
    api.invalidateMonth(month);
    return api.enqueue('PUT','/api/log/'+month,ndjson,{'Content-Type':'application/x-ndjson'});
  },
  // Eyes-only LCD (PR #15): Buddy sits in another room, so the SPA sends no workout HUD, rest/hold, cheer, nudge or react calls.
  react(){return Promise.resolve()},
  buddy(){},
  hpump(){},
  async loadBuddy(){S.bd=null},
  async putBuddy(){return null},
  async pair(pin){
    const r=await api.raw('POST','/api/pair',JSON.stringify({pin}),{'Content-Type':'application/json'});
    if(r.ok){const j=await r.json();api.setKey(j.key);return{ok:true}}
    if(r.status===429){const ra=parseInt(r.headers.get('Retry-After')||'60',10)||60;return{ok:false,locked:ra}}
    return{ok:false,status:r.status};
  },
  async loadAll(force){
    if(!api.prof||!api.key())return;
    const gen=api.prof;   // a switch while loading: drop the stale result
    try{
      const stR=await api.raw('GET','/api/status');
      if(stR.ok){S.status=await stR.json();S.online=true;if(!S.status.time_ok){api.raw('POST','/api/time',JSON.stringify({epoch_ms:clk()}),{'Content-Type':'application/json'}).catch(()=>{})}}
      DB.planLoaded=false;   // N-R3: a stale plan must never be synced while a reload runs or after it fails
      const pR=await api.raw('GET','/api/plan');
      if(gen!==api.prof)return;   // switched profile meanwhile
      if(pR.status===404){const j=await pR.clone().json().catch(()=>({}));if(j&&j.err==='profile_not_found'){pfGone(gen);return}}
      if(pR.ok){DB.planLoaded=true;const et=pR.headers.get('ETag');if(et)DB.etags.plan=et;const p=await pR.json();DB.plan=migratePlan(p)}
      const mR=await api.raw('GET','/api/meta');
      if(mR.ok){const et=mR.headers.get('ETag');if(et)DB.etags.meta=et;DB.meta=await mR.json()}
      const lR=await api.raw('GET','/api/log');
      if(lR.ok){
        const months=(await lR.json()).filter(x=>x&&/^\d{4}-(0[1-9]|1[0-2])$/.test(x.m)).sort((a,b)=>a.m<b.m?-1:a.m>b.m?1:0);
        const keep=new Set(months.map(x=>x.m));
        for(const k of [...DB.months.keys()])if(!keep.has(k))DB.months.delete(k);
        for(const item of months){
          const cached=DB.months.get(item.m);
          if(!force&&cached&&cached.bytes===item.bytes)continue;
          const mr=await api.raw('GET','/api/log/'+item.m);
          if(!mr.ok)continue;
          const txt=await mr.text(),lines=[];
          if(!txt&&item.bytes>0)continue;   // Slice 6: never cache an empty read of a non-empty month (refetch next load)
          txt.split('\n').forEach(line=>{const t=line.trim();if(!t)return;try{lines.push(JSON.parse(t))}catch(e){}});
          DB.months.set(item.m,{bytes:item.bytes,lines});
        }
        DB.logsLoaded=true;
        api.rebuildLogs();
      }
      api.loadBuddy();
      render();
    }catch(e){DB.planLoaded=false;S.online=false;render()}
  }
};
// Nudge session names for the Buddy LCD, Mon..Sun, <=16 chars each (Wren decision 1)
const dayNames=()=>[1,2,3,4,5,6,0].map(i=>{const d=(DB.plan.days||{})[DOW[i]];return hudCut(hudAscii(String(d&&d.session?snm(d.session):'')),16)});
const trainMask=()=>DOW.reduce((m,k,i)=>{const d=(DB.plan.days||{})[k];return d&&d.session&&d.session!=='rest'&&d.type!=='rest'?m|1<<i:m},0);
function pump(){
  if(api.busy||!api.q.length||!api.key())return;
  api.busy=true;
  const it=api.q[0];
  api.raw(it.m,it.u,it.b,Object.assign({},it.h,{'X-Buddy-Profile':it.p||'p1'})).then(r=>{
    if(r.status===503){
      const sec=parseInt(r.headers.get('Retry-After')||'6',10)||6;
      toast('Buddy is busy – saving again in '+sec+' s…','t503',sec*1000);
      api.busy=false;
      clearTimeout(api.retryTimer);
      api.retryTimer=setTimeout(pump,sec*1000);
      return;
    }
    if(r.status===401){api.busy=false;return}
    if(r.status===404&&it.m!=='DELETE'){   // its profile was deleted: the write has nowhere to go, never another profile
      return r.clone().json().catch(()=>({})).then(j=>{if(j&&j.err==='profile_not_found'){api.q.shift();S.q=api.q.length;saveQ();api.busy=false;pump()}
        else{api.q.shift();S.q=api.q.length;saveQ();api.busy=false;toast('Save failed (HTTP 404) — not saved to Buddy','t503',5000);it.rej(new Error('HTTP 404'));pump()}})}
    const et=r.headers.get('ETag');
    if(et&&it.u==='/api/plan')DB.etags.plan=et;
    if(et&&it.u==='/api/meta')DB.etags.meta=et;
    api.q.shift();S.q=api.q.length;saveQ();api.busy=false;S.online=true;
    if(!r.ok&&!(r.status===404&&it.m==='DELETE')){toast('Save failed (HTTP '+r.status+') — not saved to Buddy','t503',5000);it.rej(new Error('HTTP '+r.status))}
    else{it.res(true)}
    pump();
    if(S.screen==='today'||S.screen==='settings'||S.screen==='progress')render();
  }).catch(()=>{
    S.online=false;api.busy=false;
    toast('Offline – queued ('+api.q.length+')','t503',4000);
    clearTimeout(api.retryTimer);
    api.retryTimer=setTimeout(pump,6000);
  });
}
// ---------- history helpers ----------
// The old 13 Dec seed (removed): ignored by its explicit markers only, never by date. Current firmware
// lines never carry "src" and session ids are YYYYMMDD-<plan session>, so a real workout cannot match.
const isSeed=l=>!!l&&(l.src==='baseline'||(l.t==='session'&&l.id==='20261213-baseline'));
const sess=()=>{const m=new Map();DB.logs.forEach(l=>{if(l.t==='session')m.set(l.id,l)});return[...m.values()].filter(s=>!s.deleted&&s.date&&s.ex).sort((a,b)=>a.date<b.date?-1:a.date>b.date?1:a.id<b.id?-1:1)};
const kind=t=>{const m=new Map();DB.logs.forEach(l=>{if(l.t===t)m.set(l.id,l)});return[...m.values()].filter(x=>!x.deleted&&x.date).sort((a,b)=>a.date<b.date?-1:1)};
// Baseline per exercise = its earliest real logged session (sess() is date-sorted); moves on when that one is deleted
// N3: only sets that were completed and logged something (reps, hold seconds, per-side reps or weight > 0)
const baseLogged=e=>(e.sets||[]).some(x=>x&&x.completed!==false&&[x.reps,x.duration_sec,x.reps_l,x.reps_r,x.weight_kg].some(v=>Number(v)>0));
const baseEntry=(s,ex)=>(s.ex||[]).find(e=>e&&e.ex===ex&&baseLogged(e));
// Baseline per exercise = its earliest real logged session with actual logged values. The chart line,
// Benchmarks and the History badge all use this, so they agree.
const baseFor=ex=>{const a=sess().find(s=>baseEntry(s,ex));return a&&{id:a.id,date:a.date,sets:baseEntry(a,ex).sets}};
// History badge: a strength session that is the baseline of at least one of its exercises
const isBaseSess=s=>s.t==='session'&&(s.ex||[]).some(e=>e&&e.ex&&(baseFor(e.ex)||{}).id===s.id);
const lastFor=ex=>{const a=sess().filter(s=>!s.deload&&s.date<=iso(nowDate())&&s.ex.some(e=>e.ex===ex)).pop();return a&&{date:a.date,sets:a.ex.find(e=>e.ex===ex).sets}};
// ab roller bests key on (level, reps) (Sage §A3): the level plays the role of the weight
const wOf=(ex,x)=>ex==='ab_roller'?Number(x.level)||0:Number(x.weight_kg)||0;
const best=ex=>{let b=null;sess().forEach(s=>s.ex.filter(e=>e.ex===ex).forEach(e=>e.sets.forEach(x=>{const raw=x.duration_sec!=null?x.duration_sec:x.reps,v=Number(raw),w=wOf(ex,x);if(!Number.isFinite(v))return;if(!b||w>b.w||(w===b.w&&v>b.v))b={w,v}})));return b};
const pbTxt=ex=>{if(!CAT[ex])return'—';const b=best(ex),t=CAT[ex][1];return!b?'—':esc(t==='hold'?b.v+' s':t==='rw'?fk(b.w)+' kg × '+b.v:ex==='ab_roller'?'L'+b.w+' · '+b.v+'x':b.v+'x')};
// Previous best (Cody, 21 Dec 2026): the most reps (holds: seconds) logged for an exercise in earlier
// saved sessions of the current profile. The session being logged now (same id) never counts, so a
// re-log or edit of today's session is not its own best; drafts are not in DB.logs. Per-side sets use
// reps_l / reps_r, or the legacy single reps for both sides.
const prevBest=ex=>{const t=CAT[ex]&&CAT[ex][1],cur=S.wo&&S.wo.id,b={v:0,l:0,r:0};
 sess().forEach(s=>{if(s.id===cur)return;(s.ex||[]).forEach(e=>{if(!e||e.ex!==ex)return;(e.sets||[]).forEach(x=>{if(!x||x.completed===false)return;
  if(t==='hold'){const d=Number(x.duration_sec);if(d>b.v)b.v=d;return}
  const n=Number(x.reps)||0;if(n>b.v)b.v=n;
  if(isLR(ex)){const l=x.reps_l!=null?Number(x.reps_l):n,r=x.reps_r!=null?Number(x.reps_r):n;if(l>b.l)b.l=l;if(r>b.r)b.r=r}})})});
 return b};
// "Best 8x", "Best L10 · R9", "Best 45 s"; '' when the exercise has no earlier logged set (nothing shown)
const prevBestTxt=ex=>{if(!CAT[ex])return'';const b=prevBest(ex),t=CAT[ex][1];
 if(t==='hold')return b.v?'Best '+b.v+' s':'';
 if(isLR(ex))return b.l||b.r?'Best L'+b.l+' · R'+b.r:'';
 return b.v?'Best '+b.v+'x':''};
const lastTxt=ex=>{if(!CAT[ex])return'—';const l=lastFor(ex);if(!l)return'—';const t=CAT[ex][1],v=l.sets.map(s=>esc(t==='hold'?s.duration_sec:s.reps)).join('·'),w=Number(l.sets[0].weight_kg);return(t==='rw'&&Number.isFinite(w)&&w?esc(fk(w))+' kg · ':'')+v};
const bump=pe=>{if(!CAT[pe.ex]||planFor(iso(nowDate())).deload)return'';const l=lastFor(pe.ex);if(!l)return'';const hi=pe.reps[1],t=CAT[pe.ex][1];if(!l.sets.every(s=>(t==='hold'?s.duration_sec:s.reps)>=hi&&s.completed!==false))return'';
 if(t==='rw'){const w=l.sets[0].weight_kg||0;return w+5<=25?'Ready to bump +5 kg':'Ready: +1–2 reps'}return t==='hold'?'Ready: +5–10 s':'Ready: +1–2 reps'};
const planW=pe=>{const l=lastFor(pe.ex);return l&&l.sets[0].weight_kg!=null?l.sets[0].weight_kg:wlo(pe.weight_kg)};
const target=(pe,s)=>{const t=CAT[pe.ex][1],l=lastFor(pe.ex),[lo,hi]=pe.reps;if(!l)return t==='hold'?hi:lo;const x=l.sets[Math.min(s,l.sets.length-1)],v=t==='hold'?x.duration_sec:x.reps;return t==='bw'&&v>=hi?v+1:Math.min(hi,Math.max(lo,v+1))};
// ---------- UI primitives ----------
let tt;function toast(m,c,ms){S.toast={m,c:c||''};clearTimeout(tt);tt=setTimeout(()=>{S.toast=null;render()},ms||3200);render()}
const sheet=h=>'<div class="ov" data-a="noop"><div class="md xf" role="dialog" aria-modal="true">'+h+'</div></div>';
const tabs=()=>'<nav class="tabs" aria-label="Main">'+[['today','Home','i-home'],['workouts','Workouts','i-dumbbell'],['cardio','Cardio','i-cardio'],['progress','Reports','i-chart'],['settings','Settings','i-gear']].map(([k,l,i])=>'<button data-a="tab" data-v="'+k+'"'+(S.screen===k?' aria-current="page"':'')+'><span class="nc">'+ic(i,22)+'</span><span class="lb">'+l+'</span></button>').join('')+'</nav>';
// Shared top header for the 5 main tabs (Cardio style): today's date tightly above the bold title on the left,
// the profile chip (plus + New on Workouts) on the right, bottom-aligned with the title.
const hdr=(t,r)=>'<div class="hd th"><div class="hl"><div class="cap">'+fd(iso(nowDate()))+'</div><h1>'+t+'</h1></div>'+(r||'')+'</div>';
// ---------- workout engine ----------
function startWorkout(){const wk=planFor(iso(nowDate())),day=wk.days[S.day]||PLAN.days[S.day],exs=clone(day.exercises),steps=[];
 for(let i=0;i<exs.length;i++){const e=exs[i];if(e.ss&&exs[i+1]&&exs[i+1].ss===e.ss){const n=Math.max(e.sets,exs[i+1].sets);for(let s=0;s<n;s++){steps.push({e:i,s,rest:0});steps.push({e:i+1,s,rest:exs[i+1].rest_s})}i++}else for(let s=0;s<e.sets;s++)steps.push({e:i,s,rest:e.rest_s})}
 const nd=nowDate();
 S.wo={id:iso(nd).replace(/-/g,'')+'-'+day.session,day:S.day,session:day.session,type:day.type,exs,steps,si:0,log:{},pend:[],wt:{},cust:{},warmup:{},cooldown:{},fsecs:{},alt:{},lr:{},rt:{},deload:wk.deload,ws:wk.weekStart,blk:'warmup',t0:clk(),started:iso(nd)+'T'+p2(nd.getHours())+':'+p2(nd.getMinutes())+':'+p2(nd.getSeconds())+'+10:00'};
 exs.forEach((e,i)=>{S.wo.wt[i]=planW(e);S.wo.log[i]=[]});sideReset(S.wo);enterBlock('warmup');save();api.buddy({event:'workout_start'})}
const cur=()=>{const w=S.wo,st=w.steps[w.si];return{w,st,pe:w.exs[st.e],ex:w.exs[st.e].ex}};
// New best vs logged history (first PR per exercise per workout only; no PR without history)
function isPR(ex,r){const w=S.wo,b=best(ex);w.prd=w.prd||{};if(!b||w.prd[ex])return false;const v=Number(r.duration_sec!=null?r.duration_sec:r.reps),kg=wOf(ex,r);if(kg>b.w||(kg===b.w&&v>b.v)){w.prd[ex]=1;return true}return false}
// rest_end only when the LCD can be showing a countdown (never after the final set, Hale S2)
// The Buddy LCD font is ASCII-only: map typographic characters to ASCII, anything else to '?'. Used for every HUD event payload.
// N9: cut an ASCII LCD label to n chars without leaving a partial mapped expansion at the end.
// If the cut falls inside ' - ', ' deg' or '...', drop the whole expansion; then trim trailing spaces and '-'/'...' leftovers.
const hudCut=(s,n)=>{if(s.length<=n)return s;let c=s.slice(0,n);
 for(const x of [' - ',' deg','...'])for(let k=1;k<x.length;k++)if(s[n-k+x.length-1]!==undefined&&c.endsWith(x.slice(0,k))&&s.startsWith(x,n-k)){c=c.slice(0,n-k);break}
 return c.replace(/[\s.-]+$/,'')};
const hudAscii=t=>String(t).replace(/\s*[\u00B7\u2022]\s*/g,' - ').replace(/[\u2013\u2014\u2012\u2015]/g,'-').replace(/\u00D7/g,'x').replace(/\u00B0/g,' deg').replace(/[\u2018\u2019\u201A\u2032]/g,"'").replace(/[\u201C\u201D\u201E\u2033]/g,'"').replace(/\u2026/g,'...').replace(/[^\x20-\x7E]/g,'?');
// LCD label of an exercise / flexibility item: its short lcd_name (data.js LCDN), else the full name cut at a word boundary (never a trailing "." or other punctuation)
const lcdWordCut=(s,n)=>{if(s.length<=n)return s;let c=s.slice(0,n);const sp=c.lastIndexOf(' ');if(sp>0&&s[n]!==' ')c=c.slice(0,sp);return c.replace(/[\s.,;:!?\/-]+$/,'')};
const lcdName=(id,alt)=>hudAscii(alt&&LCDN_ALT[id]?LCDN_ALT[id]:LCDN[id]||lcdWordCut(hudAscii((CAT[id]||FX[id]||[id])[0]),20));
const lcdStep=(w,st)=>lcdName(st.id,gAlt(w,st.id))+(st.side?' - '+st.side:'');   // guided step: side letter always shown
const lcdEx=ex=>lcdName(ex,false);
// N5: the LCD keeps counting while the quit dialog pauses the phone's timers. On Keep going, re-send the active countdown
// with the seconds left (queued rest_start, same payload as the countdown itself), so the LCD matches the phone again.
function hudResync(){const w=S.wo;if(!w)return;let l,next;
 if(S.screen==='rest'&&w.si<w.steps.length-1){l=Math.ceil((w.restEnd-clk())/1000);next=restNext()}
 else if(S.screen==='switch'){l=Math.ceil((w.swEnd-clk())/1000);next=switchNext()}
 else if(gRunning()){l=Math.ceil((w.gEnd-clk())/1000);next=gRunNext()}
 else if(gResting()){l=Math.ceil((w.gEnd-clk())/1000);next=lcdStep(w,gStep())}
 else return;
 if(l>0)api.buddy({event:'rest_start',s:Math.min(900,l),next})}
const hudRestEnd=()=>{const w=S.wo;if(S.screen==='rest'&&w&&w.si<w.steps.length-1)api.buddy({event:'rest_end'})};
const restNext=()=>{const w=S.wo,nx=w.steps[w.si+1];if(!nx)return 'Cool-down';const nm=lcdEx(w.exs[nx.e].ex);
 // after a per-side set the next set opens on the first side of SIDE_ORDER, so the LCD footer names it: "One-arm DB row · R"
 return sideMode(w,w.exs[w.steps[w.si].e])&&sideMode(w,w.exs[nx.e])?nm+' - '+SIDE_ORDER[0]:nm};
function doneStep(){pulseEl('[data-a="done"]');const{w,st,pe}=cur();if(sideMode(w,pe))return sideDone();
 if(isSideHold(pe)&&sideCur(w)===SIDE_ORDER[0]){w.hAuto=!!S.hold;S.hold=null;w.sph='sw';w.swEnd=clk()+SWITCH_S_STRETCH*1000;w.swTot=SWITCH_S_STRETCH;w.swBeeped=0;S.screen='switch';api.buddy({event:'rest_start',s:SWITCH_S_STRETCH,next:switchNext()});save();render();return}
 w.hAuto=0;const t=CAT[pe.ex][1],r={completed:true};
 if(t==='hold')r.duration_sec=target(pe,st.s);else r.reps=target(pe,st.s);if(t==='rw')r.weight_kg=w.wt[st.e];
 if(isLR(pe.ex)&&r.reps!=null&&(w.lr||{})[pe.ex]!==false){r.reps_l=r.reps;r.reps_r=r.reps}   // L/R mode default (§B)
 finishSet(r)}
// Single guarded advance out of the rest screen, shared by the NEXT SET / SKIP REST tap and the 0 s auto-advance
// (reps are written to w.log by the picker on change, so both paths save them identically). The screen guard makes it
// one-shot per rest period: whichever of tap/countdown comes second finds S.screen !== 'rest' and does nothing.
// auto=true sends no rest_end: the firmware shows GO! itself at 0 and a rest_end would be a stray extra event.
function advanceRest(auto){const w=S.wo;if(!w||S.screen!=='rest')return;if(!auto)hudRestEnd();beepOff();w.pend=[];w.beeped=0;if(w.si>=w.steps.length-1)afterFinalSet();else{w.si++;sideReset(w);S.screen='active'}save();render()}
const nextStep=()=>advanceRest(false);
const stat=(items,list)=>{const n=list.filter(i=>items[i]).length;return n===0?'skipped':n===list.length?'done':'partial'};
// Guided warm-up / cool-down engine. w.gi = current step, w.gph = 'ready' | 'run'. Every move is keyed by the
// step index it starts from, so a stale tap or a second trigger for the same step does nothing.
function enterBlock(b){const w=S.wo;w.blk=b;w.gi=0;w.gph='ready';S.screen='flex';if(!gSteps(w,b).length)leaveBlock()}
function leaveBlock(){const w=S.wo;if(w.blk==='warmup')S.screen='active';else{w.end=clk();S.screen='result'}}
// Option (b): the final set of the final exercise has no rest; its check goes straight to cool-down step 1
// (or to the finish when the cool-down is empty). Isolated so the transition is easy to change.
function afterFinalSet(){enterBlock('cooldown')}
// Pending sets whose reps were not entered on the active screen (everything except per-side sets)
const needsFinalEntry=w=>w.pend.some(i=>!sideMode(w,w.exs[w.steps[i].e]));
// Confirm on the final-set rep-entry screen: reps are already written to w.log by the picker, same as leaving the rest screen
// Back on the final-set rep-entry screen: return to the last set (the active screen) without the X / "Leave workout?" dialog.
// w.pend and the logged reps stay as they are, so completing the set again reopens the rep screen with those reps still editable.
function finalBack(){const w=S.wo;if(!w||S.screen!=='final')return;w.finBack=1;w.rEdit=0;S.screen='active';save();render()}
function finalGo(){const w=S.wo;if(!w||S.screen!=='final')return;w.pend=[];w.rEdit=0;afterFinalSet();save();render()}
const gRunNext=()=>{const w=S.wo,st=gStep(),sp=st&&gSpec(w,st.id);return sp&&sp.ty==='rephold'?holdLcd(w,st,sp):gNextName()};
const gNextName=()=>{const w=S.wo,nx=gSteps(w,w.blk)[w.gi+1];return nx?lcdStep(w,nx):w.blk==='warmup'?'First set':'Finish'};
// Start the item's real run: a timed countdown, or the guided per-rep holds (rephold)
function gBegin(w){const st=gSteps(w,w.blk)[w.gi];if(st.ty==='rephold')holdStart(w);else gStart(w)}
function gStart(w){const st=gSteps(w,w.blk)[w.gi],sec=gSecs(w,st.id);w.gph='run';w.gEnd=clk()+sec*1000;api.buddy({event:'rest_start',s:Math.min(900,sec),next:gNextName()})}
// Guided per-rep holds. The holds run back to back on a schedule from w.hT0 (holdPlan: one entry per hold, rep-major, HOLD_GAP_S between holds);
// each hold ends with a soft beep (not the big alert) and the phone shows its ring, the rep counter and the position. Nothing auto-finishes the item:
// the check is always there (early or late). LCD: ONE queued rest_start with the whole run's length and "<item> xN - R" (no per-hold LCD traffic:
// the HUD queue holds 4 and a 1 s hold would flood it).
function holdPlan(sp){const out=[];let t=0;for(let r=0;r<sp.reps;r++)sp.hold.forEach((h,p)=>{if(out.length)t+=HOLD_GAP_S;out.push({r,p,t0:t,t1:t+h[1]});t+=h[1]});return out}
function holdState(w,sp){const pl=holdPlan(sp),e=(clk()-w.hT0)/1000,ended=pl.filter(x=>x.t1<=e).length;
 if(ended>=pl.length)return{ph:'done',ended,tot:pl.length,e};
 const cur=pl[ended];return e<cur.t0?{ph:'move',cur,ended,tot:pl.length,e,rem:0}:{ph:'hold',cur,ended,tot:pl.length,e,rem:cur.t1-e}}
const holdKey=hs=>hs.ph+':'+(hs.cur?hs.cur.r+'.'+hs.cur.p:'');
// Per-rep hold run: ONE queued rest_start, "HOLD R|L - <item> xN - R|L" (no side letter for a two-handed item: "HOLD - Scap pull-ups x8").
// The firmware reads the "HOLD" prefix (sw 4 = Right / no side, Sky Blue; sw 5 = Left, amber) and shows a static HOLD screen.
const holdLcd=(w,st,sp)=>'HOLD'+(st.side?' '+st.side:'')+' - '+(LCDN[st.id]||sp.lcd)+' x'+sp.reps+(st.side?' - '+st.side:'');
function holdStart(w){const st=gSteps(w,w.blk)[w.gi],sp=gSpec(w,st.id),pl=holdPlan(sp),tot=Math.ceil(pl[pl.length-1].t1);
 w.gph='run';w.hT0=clk();w.hb=0;w.gEnd=w.hT0+tot*1000;w.hk=holdKey(holdState(w,sp));api.buddy({event:'rest_start',s:Math.min(900,tot),next:holdLcd(w,st,sp)})}
function holdTick(w){const st=gSteps(w,w.blk)[w.gi];if(!st)return;const sp=gSpec(w,st.id),hs=holdState(w,sp);
 if(hs.ended>(w.hb||0)){w.hb=hs.ended;softBeep();pulseEl('.ring')}   // one soft beep per tick even if a backgrounded tab skipped several holds
 const k=holdKey(hs);if(k!==w.hk){w.hk=k;save();render();return}   // hold / rep / position changed: redraw (at most once per hold)
 if(hs.ph==='hold'){const h=$('#hn');if(h)h.textContent=Math.max(1,Math.ceil(hs.rem));const rp=$('#hringp'),tot=sp.hold[hs.cur.p][1];if(rp)rp.setAttribute('stroke-dashoffset',(2*Math.PI*78*(1-Math.max(0,Math.min(1,hs.rem/tot)))).toFixed(1))}}
// A primer's rest between its sets: the normal rest screen look, auto-advances to the next set's Ready page at 0
function gRestStart(w,rs){w.gph='rest';w.gEnd=clk()+rs*1000;w.gRT=rs;w.gRB=0;api.buddy({event:'rest_start',s:rs,next:lcdStep(w,gSteps(w,w.blk)[w.gi])});save();render()}
function gRestEnd(auto){const w=S.wo;if(!w||S.screen!=='flex'||w.gph!=='rest')return;if(!auto)api.buddy({event:'rest_end'});w.gph='ready';save();render()}
// Finish step k of the current block and move on. A per-side item goes through the 5 s stretch switch to the other side; a primer's first set goes through its rest.
function gAdvance(k,cont){const w=S.wo;if(!w||S.screen!=='flex'||w.gi!==k)return;const steps=gSteps(w,w.blk),st=steps[k];if(!st)return;
 const nx=steps[k+1];if(!nx||nx.id!==st.id)w[w.blk][st.id]=true;          // item done once its last side / set is done
 if(!nx){leaveBlock();save();render();return}
 w.gi=k+1;w.gph='ready';
 if(st.side&&nx.side&&nx.id===st.id){w.gi=k;w.gsw=1;w.gph='switch';w.swEnd=clk()+SWITCH_S_STRETCH*1000;w.swTot=SWITCH_S_STRETCH;w.swAnn=null;S.screen='switch';   // per-side: switch step, then the other side
  api.buddy({event:'rest_start',s:SWITCH_S_STRETCH,next:switchNext()});save();render();return}
 if(nx.id===st.id&&nx.set>st.set){gRestStart(w,gSpec(w,st.id).rest||20);return}
 save();render()}
const gRunning=()=>S.screen==='flex'&&S.wo&&S.wo.gph==='run';
const gResting=()=>S.screen==='flex'&&S.wo&&S.wo.gph==='rest';
const gLcdBusy=()=>gRunning()||gResting();
const gStep=()=>gSteps(S.wo,S.wo.blk)[S.wo.gi];
const fxItems=(type,b)=>{const bl=PL().blocks||{};if(type==='core')return b==='warmup'?(bl.core_warmup!==undefined?bl.core_warmup:PLAN.blocks.core_warmup):(bl.core_cooldown!==undefined?bl.core_cooldown:PLAN.blocks.core_cooldown);return b==='warmup'?(bl.warmup&&bl.warmup.length?bl.warmup.concat(primer(type)):[]):bl.cooldown||[]};
const fxMins=()=>10;
const blockItems=(w,b)=>fxItems(w.type,b);
function sessionLine(){const w=S.wo,ex=w.exs.map((e,i)=>({ex:e.ex,sets:w.log[i].filter(Boolean)})).filter(e=>e.sets.length);
 const wl=blockItems(w,'warmup'),cl=blockItems(w,'cooldown');
 return{t:'session',id:w.id,date:iso(nowDate()),day:w.day,session:w.session,started_at:w.started,duration_min:Math.max(1,Math.round(elapsed()/60)),duration_sec:Math.max(1,Math.round(elapsed())),effort_rpe:w.rpe||null,energy:w.energy||null,notes:w.notes||'',
 warmup:{status:stat(w.warmup,wl),items:wl.filter(i=>w.warmup[i])},cooldown:{status:stat(w.cooldown,cl),items:cl.filter(i=>w.cooldown[i])},ex,...(w.ws?{week_start:w.ws}:{}),...(w.deload?{deload:true}:{})}}
const elapsed=()=>S.wo?(clk()-S.wo.t0)/1000:0;
const volume=l=>Array.isArray(l&&l.ex)?l.ex.reduce((a,e)=>a+(e&&Array.isArray(e.sets)?e.sets.reduce((b,s)=>b+setVol(e.ex,s),0):0),0):0;
// draft in localStorage on every state change (architecture §11)
function dkey(p){p=p||api.prof||'p1';return p==='p1'?'bd_draft':'bd_draft_'+p}   // drafts are per profile; p1 keeps the old key
function save(){try{if(S.wo)localStorage.setItem(dkey(),JSON.stringify({wo:S.wo,screen:S.screen,at:clk(),p:api.prof||'p1'}));else localStorage.removeItem(dkey())}catch(e){}}
let audio;function unlockAudio(){try{const AC=window.AudioContext||window.webkitAudioContext;if(!AC)return;audio=audio||new AC();if(audio.state==='suspended')audio.resume()}catch(e){}}
function beep(){try{navigator.vibrate&&navigator.vibrate([200,80,200]);if(S.mute)return;unlockAudio();if(!audio)return;const o=audio.createOscillator(),g=audio.createGain();o.frequency.value=880;g.gain.value=.15;o.connect(g);g.connect(audio.destination);o.start();o.stop(audio.currentTime+.25)}catch(e){}}
// Soft per-hold beep: shorter, quieter and lower than the big completion alert; vibrates with a single number (the big alert uses a pattern array)
function softBeep(){try{navigator.vibrate&&navigator.vibrate(40);if(S.mute)return;unlockAudio();if(!audio)return;const o=audio.createOscillator(),g=audio.createGain();o.frequency.value=660;g.gain.value=.06;o.connect(g);g.connect(audio.destination);o.start();o.stop(audio.currentTime+.08)}catch(e){}}
const beepOff=()=>{};

// ---------- per-side pages (approved side-pages design, Cody 14 Dec 2026) ----------
// Switch / transition lengths (Finn's stretch-timings spec). Main working sets keep the 10 s side switch and the 5 s hold lead-in.
const SWITCH_S_MAIN=10,SWITCH_S_STRETCH=5,TRANSITION_S_WARMUP=5,TRANSITION_S_COOLDOWN=8,LEAD_S_MAIN=5;
// Gap between one guided hold's beep and the next hold starting (WGS positions, scap pull-up / hip hinge reps). Finn gives none: 0 = back to back.
const HOLD_GAP_S=0;
const sideKey=sd=>sd==='L'?'reps_l':'reps_r';
const otherSide=sd=>SIDE_ORDER[SIDE_ORDER[0]===sd?1:0];
// Side pages only for per-side rep exercises with L/R logging on; otherwise the single-page flow as before
const sideMode=(w,pe)=>isLR(pe.ex)&&CAT[pe.ex][1]!=='hold'&&(w.lr||{})[pe.ex]!==false;
const isSideHold=pe=>isLR(pe.ex)&&CAT[pe.ex][1]==='hold';
const sideCur=w=>w.sph==null?SIDE_ORDER[0]:w.sph;          // SIDE_ORDER[0] | 'sw' | SIDE_ORDER[1]
const sideRec=(w,st)=>w.log[st.e][st.s];
// Start of a set: first side, stepper at the target
function sideReset(w){const{st,pe}=cur();w.sph=SIDE_ORDER[0];w.sv=target(pe,st.s);w.s1=null;w.swEdit=0;w.rEdit=0}
const sideActive=()=>{const w=S.wo;if(!w||S.screen!=='active')return false;const{pe}=cur();return sideMode(w,pe)};
// The set stepper/record is written only when the second side is confirmed (Right data is held in the draft)
function sideDone(){const{w,st,pe}=cur();if(!sideActive()||w.sph==='sw')return;
 const sd=sideCur(w),first=sd===SIDE_ORDER[0];
 if(first){w.s1=w.sv;w.sph='sw';w.swEnd=clk()+SWITCH_S_MAIN*1000;w.swTot=SWITCH_S_MAIN;w.swBeeped=0;S.screen='switch';
  api.buddy({event:'rest_start',s:SWITCH_S_MAIN,next:switchNext()});save();render();return}
 const r={completed:true};r[sideKey(sd)]=w.sv;r[sideKey(otherSide(sd))]=w.s1;r.reps=Math.min(r.reps_l,r.reps_r);
 if(CAT[pe.ex][1]==='rw')r.weight_kg=w.wt[st.e];
 finishSet(r)}
// Common tail of a completed set (single-page or second side): record it, then rest / next step / cool-down
function finishSet(r){const{w,st,pe}=cur();
 if(w.finBack){w.finBack=0;
  // keep the reps already chosen, but take the weight as it is now: it may have been changed on the last-set screen (B1).
  // Only this step's exercise, so a superset partner keeps its own weight; bodyweight sets carry no weight_kg.
  const lg=w.log[st.e][st.s];if(lg&&r.weight_kg!=null)lg.weight_kg=w.wt[st.e];
  S.screen='final';save();render();return}
 w.log[st.e][st.s]=r;w.pend.push(w.si);S.hold=null;const pr=isPR(pe.ex,r);
 if(w.si>=w.steps.length-1){api.buddy({event:pr?'pr':'set_done'});
  // Final set: no rest countdown, but reps are only entered on the rest screen's picker, so show the final-set rep-entry screen first when a pending set still needs rep entry (per-side sets already logged their reps on the active screen)
  if(needsFinalEntry(w))S.screen='final';else afterFinalSet()}   // option (b): no rest after the final set
 else if(st.rest===0){w.si++;sideReset(w);api.buddy({event:pr?'pr':'set_done'})}else{w.restEnd=clk()+st.rest*1000;w.restTot=st.rest;S.screen='rest';if(st.rest>0&&w.si<w.steps.length-1){if(pr)api.buddy({event:'pr'});api.buddy({event:'rest_start',s:Math.min(900,st.rest),next:restNext()})}else api.buddy({event:pr?'pr':'set_done'})}save();render()}
// Single guarded advance out of the switch countdown (auto at 0, or Go now): second side follows
function advanceSwitch(auto){const w=S.wo;if(!w||S.screen!=='switch')return;
 if(w.ld)return leadEnd(auto);   // lead-in (not a side switch): hand over to the real timer
 if(S.wo.gsw){S.screen='flex';w.gsw=0;w.gi++;const nx=gStep();if(nx.ty==='reps'){w.gph='ready';if(!auto)api.buddy({event:'rest_end'})}else gBegin(w);save();render();return}   // stretch: Left starts by itself (timed / per-rep holds) or waits for its check (reps), no lead-in (the 5 s switch was its get-into-position time)
 if(!auto)api.buddy({event:'rest_end'});
 w.sph=SIDE_ORDER[1];w.sv=w.s1;S.screen='active';{const{st,pe}=cur();if(isSideHold(pe)&&w.hAuto)S.hold=clk()+target(pe,st.s)*1000}save();render()}
// LCD switch payload "next": "Switch to L|R · <exercise>". The firmware reads the side for the "SWITCH TO LEFT" header and shows
// "Next: <exercise> · L" while counting and "<exercise> · LEFT" on the GO! frame. Kept within the 24-char LCD name limit.
const switchNext=()=>{const w=S.wo;let sd,nm;
 if(w.ld){   // lead-in: firmware sw=3 (GET READY header, amber), same queued rest_start as the switch
  // per-side lead-in: the footer ends in the side (" - R"), and the name is shortened first so the suffix survives the firmware's 24-char cut
  if(w.ld==='g'){const st=gSteps(w,w.blk)[w.gi];if(st.side){const suf=' - '+st.side;   // per-side lead-in: the footer ends in the side (" - R"); lcd_name keeps it within 24 chars
   return 'GET READY - '+lcdWordCut(hudAscii(leadName(w)),24-suf.length)+suf}}
  return 'GET READY - '+leadName(w)}
 if(w.gsw){const steps=gSteps(w,w.blk),st=steps[w.gi];sd=steps[w.gi+1].side;nm=lcdName(st.id,gAlt(w,st.id))}
 else{const st=w.steps[w.si];sd=SIDE_ORDER[1];nm=lcdEx(w.exs[st.e].ex)}
 return 'Switch to '+sd+' - '+nm};
// Quitting at the switch step keeps the first side as a partial set (completed:false), no schema change
function sidePartial(){const w=S.wo;if(!w||w.s1==null)return;
 const onSwitch=S.screen==='switch'&&!w.gsw&&!w.ld,onLeft=S.screen==='active'&&sideActive()&&w.sph===SIDE_ORDER[1];   // Switch step or the second-side page
 if(!onSwitch&&!onLeft)return;const st=w.steps[w.si],r={completed:false};
 // the second side was not confirmed, so it counts 0 (an unconfirmed set is never logged); the missing side is written as 0 so volume counts one side, not 2 x reps
 r[sideKey(SIDE_ORDER[0])]=w.s1;r[sideKey(SIDE_ORDER[1])]=0;r.reps=0;if(CAT[w.exs[st.e].ex][1]==='rw')r.weight_kg=w.wt[st.e];w.log[st.e][st.s]=r}
// ---------- "Get into position" lead-in (Cody, 14 Dec 2026) ----------
// A 5 s countdown before every timed item's real timer: main-set holds (w.ld='hold') and guided stretches (w.ld='g').
// It reuses the 10 s Switch screen end to end (S.screen==='switch', swEnd/swTot, ring, Go now, +5 s, quit pause, Keep-going
// resync, queued rest_start) and is told apart only by w.ld. w.ld is also the single-start guard: leadEnd clears it and
// leaves the screen first, so Go now + the 0 s auto-end (or two taps) can start the real timer only once.
// Nothing is logged for the item until its real timer completes, so quitting during the lead-in writes nothing.
// The countdown before a guided item is the transition: 5 s before warm-up items and primers, 8 s before cool-down stretches (time to get down to the
// floor), 5 s before a main-set hold. It IS the lead-in (never a second countdown on top), has Go now and no +5 s. A primer's second set follows the 20 s rest instead.
const leadSecs=(w,kind)=>kind==='hold'?LEAD_S_MAIN:w.blk==='cooldown'?TRANSITION_S_COOLDOWN:TRANSITION_S_WARMUP;
function leadName(w){if(w.ld==='hold'){return lcdEx(cur().ex)}
 const st=gSteps(w,w.blk)[w.gi];return lcdName(st.id,gAlt(w,st.id))}
function leadStart(kind){const w=S.wo;if(!w||w.ld)return;const n=leadSecs(w,kind);w.ld=kind;w.swEnd=clk()+n*1000;w.swTot=n;w.swAnn=null;S.screen='switch';
 api.buddy({event:'rest_start',s:n,next:switchNext()});save();render()}
function leadEnd(auto){const w=S.wo,kind=w.ld;w.ld=null;
 if(kind==='hold'){if(!auto)api.buddy({event:'rest_end'});S.screen='active';const{st,pe}=cur();S.hold=clk()+target(pe,st.s)*1000}   // Go now clears the LCD; at 0 the firmware shows GO! itself
 else{S.screen='flex';gBegin(w)}   // gBegin queues the real countdown's rest_start, which replaces the lead-in on the LCD
 save();render()}
