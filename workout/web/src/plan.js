
// ---------- Slice 5: plan v2 (Sage phase2/plan-v2.md §A–§C, Wren plan-v2-ui.md) ----------
// Pure helpers: the UI reads the plan only through planFor(date). The firmware stores plan.json opaquely.
const clone=o=>o==null?o:JSON.parse(JSON.stringify(o));
// Calendar dates as UTC day numbers (no DST / timezone dependence). Day 0 (1970-01-01) was a Thursday.
const dnum=s=>{const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(s||'');return m?Date.UTC(+m[1],m[2]-1,+m[3])/864e5:NaN};
const dstr=n=>new Date(n*864e5).toISOString().slice(0,10);
const monN=n=>n-((n+3)%7);
const isMon=s=>{const n=dnum(s);return Number.isFinite(n)&&monN(n)===n&&dstr(n)===s};
const isLR=ex=>!!(CAT[ex]&&CAT[ex][3]===1);
const exN=x=>CAT[x]?CAT[x][0]:String(x);
const rng=v=>v==null?'—':Array.isArray(v)?(v[0]===v[1]?''+v[0]:v.join('–')):''+v;
// Built-in cycle/milestones/blocks are filled in memory only (never auto-PUT), so old device plans keep working.
let _pr,_pn;
const PL=()=>{const p=DB.plan||{};if(p!==_pr){_pr=p;const n=Object.assign({},p);['cycle','milestones','blocks'].forEach(k=>{if(n[k]===undefined&&PLAN[k])n[k]=PLAN[k]});if(!n.days||typeof n.days!=='object'||!Object.keys(n.days).length)n.days=PLAN.days;_pn=n}return _pn};
// ---- ab roller ladder: definition in plan.milestones, progress = t:"milestone" log lines (§A1) ----
const abDef=()=>{const m=PL().milestones,a=m&&m.ab_roller;return a&&Array.isArray(a.levels)&&a.levels.length?a:null};
const abLines=()=>kind('milestone').filter(l=>l.ex==='ab_roller'&&Number.isInteger(l.level)).sort((a,b)=>a.date<b.date?-1:a.date>b.date?1:String(a.ts||'')<String(b.ts||'')?-1:String(a.ts||'')>String(b.ts||'')?1:0);   // N6: consistent (0) when both lack ts
const abCur=()=>abLines().pop()||null;
const dis=ex=>ex==='ab_roller'&&!abCur();   // replaces the hard-coded DISABLED (Sage M3)
const normItem=it=>{const n=Object.assign({},it);if(!Number.isInteger(n.sets))n.sets=3;if(!Array.isArray(n.reps))n.reps=Number.isFinite(n.reps)?[n.reps,n.reps]:[8,8];if(!Number.isFinite(n.rest_s))n.rest_s=60;return n};
function abInject(days){const D=abDef(),c=abCur();if(!D||!c)return;const L=D.levels.find(x=>x.n===c.level);if(!L)return;
 Object.keys(D.slots||{}).forEach(k=>{const d=days[k];if(!d||!Array.isArray(d.exercises))return;const i=d.exercises.findIndex(e=>e.ex===D.slots[k]);if(i>=0)d.exercises.splice(i,1);
  (L.items||[]).forEach(it=>{if(CAT[it.ex])d.exercises.push(Object.assign(normItem(clone(it)),{rest_s:D.rest_s||75,lad:1,level:L.n}))})})}
// Ladder pass rule (§A3): last pass.sessions ladder sessions at the level all pass; deload sessions ignored.
function abState(extra){const D=abDef();if(!D)return null;const c=abCur();if(!c)return{started:false,D};
 const L=D.levels.find(x=>x.n===c.level)||D.levels[0],need=(D.pass&&D.pass.sessions)||2,max=D.levels[D.levels.length-1].n,res=[];
 sess().concat(extra?[extra]:[]).filter(s=>s.date>=c.date&&!s.deload).forEach(s=>{let any=false,ok=true;
  (L.items||[]).forEach(it=>{const e=(s.ex||[]).find(x=>x.ex===it.ex),sets=e?(e.sets||[]).filter(x=>x&&x.level===L.n):[],hold=CAT[it.ex]&&CAT[it.ex][1]==='hold',lo=Array.isArray(it.reps)?it.reps[0]:it.reps;
   if(sets.length)any=true;if(sets.filter(x=>x.completed!==false&&x.clean!==false&&Number(hold?x.duration_sec:x.reps)>=lo).length<it.sets)ok=false});
  if(any)res.push(ok)});
 let k=0;for(let i=res.length-1;i>=0&&res[i]&&k<need;i--)k++;
 return{started:true,D,L,n:L.n,max,need,k,passed:k>=need,goal:k>=need&&L.n>=max,line:c}}
const abPass=st=>{st=st===undefined?abState():st;return st&&st.passed?(st.goal?'Goal reached':'Level passed · move up to L'+(st.n+1)):''};
// ---- per-side volume (§B): (reps_l+reps_r) × kg × mul; legacy per-side = 2 × reps; holds/BW add 0 ----
const setVol=(ex,s)=>{const c=CAT[ex],mul=c&&c[2]==='hand'?2:1,w=Number(s&&s.weight_kg),r=Number(s&&s.reps);if(!s||!(Number.isFinite(w)&&w>0))return 0;
 if(isLR(ex)){const l=s.reps_l!=null?Number(s.reps_l):NaN,rr=s.reps_r!=null?Number(s.reps_r):NaN,n=Number.isFinite(l)&&Number.isFinite(rr)?l+rr:(Number.isFinite(r)&&r>0?2*r:0);return n>0?n*w*mul:0}
 return Number.isFinite(r)&&r>0?r*w*mul:0};
const lrTxt=s=>s&&s.reps_l!=null&&s.reps_r!=null?'L '+s.reps_l+' · R '+s.reps_r:'';
// ---- multi-week: weeks[] patches + repeating cycle (§C) ----
const OPS={set:1,replace:1,add:1,remove:1,cardio:1};
const okIt=it=>it&&typeof it==='object'&&CAT[it.ex]&&!dis(it.ex)&&CAT[it.ex][1]!=='cardio';
function applyOp(days,o){const d=o&&days[o.day];if(!d||typeof d!=='object')return false;const xs=Array.isArray(d.exercises)?d.exercises:null,ix=xs?xs.findIndex(e=>e&&e.ex===o.ex):-1;
 if(o.op==='set'){if(ix<0)return false;['sets','reps','weight_kg','rest_s','per_side','load'].forEach(k=>{if(o[k]!==undefined)xs[ix][k]=o[k]});return true}
 if(o.op==='replace'){if(ix<0||!okIt(o.with))return false;const n=normItem(o.with);if(xs[ix].ss&&n.ss===undefined)n.ss=xs[ix].ss;xs[ix]=n;return true}
 if(o.op==='add'){if(!xs||!okIt(o.item))return false;let at=xs.length;if(Number.isInteger(o.at))at=clamp(o.at,0,xs.length);else if(typeof o.at==='string'&&o.at.indexOf('after:')===0){const j=xs.findIndex(e=>e&&e.ex===o.at.slice(6));if(j<0)return false;at=j+1}xs.splice(at,0,normItem(o.item));return true}
 if(o.op==='remove'){if(ix<0)return false;xs.splice(ix,1);return true}
 if(o.op==='cardio'){if(!d.cardio)return false;const f=o.cardio&&typeof o.cardio==='object'?o.cardio:o;d.cardio=Object.assign({},d.cardio);['mode','duration_min','speed_kmh','incline_pct'].forEach(k=>{if(f[k]!==undefined)d.cardio[k]=f[k]});return true}
 return false}
// Defensive plan shape (Hale PR #5 M1): a hand- or Finn-authored plan can pass the hard checks and still
// hold values the renderer can't use. planFor() cleans every day it returns, so the UI never sees them.
const isObj=x=>!!x&&typeof x==='object'&&!Array.isArray(x);
const isNum=x=>typeof x==='number'&&Number.isFinite(x);
// number -> [n,n]; [n] -> [n,n]; [lo,hi] kept (sorted); anything else (null, string, []) -> fallback
const rngOf=(v,fb)=>{if(isNum(v))return[v,v];if(Array.isArray(v)&&v.length&&v.length<=2&&v.every(isNum))return v.length===1?[v[0],v[0]]:[Math.min(v[0],v[1]),Math.max(v[0],v[1])];return fb.slice()};
// cardio: speed_kmh/incline_pct always [lo,hi]; missing/invalid values fall back to the base day's cardio, then defaults
function normCardio(c,fb){const o=isObj(c)?Object.assign({},c):{},b=isObj(fb)?fb:{};
 if(typeof o.mode!=='string')o.mode=typeof b.mode==='string'?b.mode:'zone2_walk';
 if(!(isNum(o.duration_min)&&o.duration_min>0))o.duration_min=isNum(b.duration_min)&&b.duration_min>0?b.duration_min:30;
 o.speed_kmh=rngOf(o.speed_kmh,rngOf(b.speed_kmh,[5,6]));o.incline_pct=rngOf(o.incline_pct,rngOf(b.incline_pct,[6,10]));return o}
// exercise item: sets/reps/rest_s always usable by planStr/startWorkout (reps as [lo,hi])
function fixItem(it){const n=normItem(it);if(!(n.sets>=1))n.sets=1;if(n.sets>10)n.sets=10;   // R-N1: clamp to the import range 1..10
 if(n.reps.length!==2||!n.reps.every(x=>isNum(x)&&x>=0)){const r=n.reps.find(isNum);n.reps=r!=null&&r>=0?[r,r]:[8,8]}return n}
// drop items with an unknown exercise id (soft error, counted once per day by planFor)
function cleanDay(d,k){if(!isObj(d))return 0;const known=PLAN.days[k]||{};let bad=0;
 if(d.cardio!==undefined)d.cardio=normCardio(d.cardio,known.cardio);
 if(d.exercises!==undefined){if(!Array.isArray(d.exercises)){d.exercises=[];bad++}
  else{const keep=[];d.exercises.forEach(it=>{if(isObj(it)&&CAT[it.ex])keep.push(fixItem(it));else bad++});d.exercises=keep}}
 return bad?1:0}
const patOk=p=>Array.isArray(p)&&p.length>=2&&p.length<=8&&p.every(x=>x==='prog'||x==='build'||x==='deload')&&p.some(x=>x!=='deload');
// Duplicate start: last wins (soft). span clamped 1..12.
const wkEntries=P=>{const W=Array.isArray(P.weeks)?P.weeks:[],last={};W.forEach((w,i)=>{if(w&&isMon(w.start))last[w.start]=i});return W.map((w,i)=>w&&last[w.start]===i?Object.assign({},w,{span:clamp(parseInt(w.span,10)||1,1,12)}):null).filter(Boolean)};
function deloadDays(days,C){const dl=(C&&C.deload)||{},f=Number(dl.set_factor)||.5,mn=Number(dl.min_sets)||1,ce=dl.cardio_easy||{};
 Object.keys(days).forEach(k=>{const d=days[k];if(!d||typeof d!=='object')return;
  if(Array.isArray(d.exercises))d.exercises.forEach(e=>{e.sets=Math.max(mn,Math.ceil(e.sets*f));e.rir=dl.rir||'2-3'});
  if(d.cardio)d.cardio=Object.assign({},d.cardio,{mode:ce.mode||'easy_walk',speed_kmh:ce.speed_kmh||[5,6],incline_pct:ce.incline_pct||[6,10]})})}
function dayDiff(b,r){const o=[];if(!b&&!r)return o;if(!b||!r)return[{ex:'',t:'Day changed'}];
 if(b.session!==r.session)o.push({ex:'',t:(SN[b.session]||b.session||'Rest')+' → '+(SN[r.session]||r.session||'Rest')});
 if(b.cardio||r.cardio){const x=b.cardio||{},y=r.cardio||{};if(x.mode!==y.mode)o.push({ex:'',t:(CM[x.mode]||x.mode||'—')+' → '+(CM[y.mode]||y.mode||'—')});
  [['duration_min',' min'],['speed_kmh',' km/h'],['incline_pct',' %']].forEach(([k,u])=>{if(JSON.stringify(x[k])!==JSON.stringify(y[k]))o.push({ex:'',t:rng(x[k])+' → '+rng(y[k])+u})})}
 const A=(b.exercises||[]).filter(e=>!e.lad),B=(r.exercises||[]).filter(e=>!e.lad),used={},extra=[];
 B.forEach(e=>{const j=A.findIndex((a,jj)=>!used[jj]&&a.ex===e.ex);if(j<0){extra.push(e);return}used[j]=1;const a=A[j],f=[];
  if(a.sets!==e.sets)f.push(a.sets+' → '+e.sets+' sets');if(JSON.stringify(a.reps)!==JSON.stringify(e.reps))f.push(rng(a.reps)+' → '+rng(e.reps));
  if(JSON.stringify(a.weight_kg)!==JSON.stringify(e.weight_kg))f.push(rng(a.weight_kg)+' → '+rng(e.weight_kg)+' kg');if(a.rest_s!==e.rest_s)f.push('rest '+a.rest_s+' → '+e.rest_s+' s');
  if(f.length)o.push({ex:e.ex,t:exN(e.ex)+' '+f.join(', ')})});
 const gone=A.filter((a,j)=>!used[j]);
 extra.forEach(e=>{const a=gone.shift();o.push({ex:e.ex,t:a?exN(a.ex)+' → '+exN(e.ex):'+ '+exN(e.ex)})});
 gone.forEach(a=>o.push({ex:a.ex,t:exN(a.ex)+' removed'}));
 return o}
// planFor(date) → {weekStart, weekNo, of, phase, label, deload, days, diff, warn}. Memoised per plan + logs.
let _pf={};
function planFor(ds){const P=PL();if(_pf.p!==P||_pf.l!==DB.logs||_pf.n!==DB.logs.length)_pf={p:P,l:DB.logs,n:DB.logs.length,m:{}};if(_pf.m[ds])return _pf.m[ds];
 const ws=monN(dnum(ds)),W=wkEntries(P),cov=W.filter(w=>{const s=dnum(w.start);return s<=ws&&ws<s+w.span*7}),ref=clone(P.days),days=clone(P.days);let warn=0;
 DOW.forEach(k=>{if(!isObj(ref[k]))ref[k]=clone(PLAN.days[k]);cleanDay(ref[k],k)});
 abInject(ref);
 DOW.forEach(k=>{if(!isObj(days[k]))days[k]=clone(PLAN.days[k]);cleanDay(days[k],k)});   // a base day already on the device may be malformed too
 cov.forEach(w=>{if(isObj(w.days))Object.keys(w.days).forEach(k=>{if(DOW.indexOf(k)>=0&&isObj(w.days[k])){days[k]=clone(w.days[k]);warn+=cleanDay(days[k],k)}});
  (Array.isArray(w.ops)?w.ops:[]).forEach(o=>{if(!applyOp(days,o))warn++});
  DOW.forEach(k=>{const d=days[k];if(isObj(d)&&d.cardio!==undefined)d.cardio=normCardio(d.cardio,(PLAN.days[k]||{}).cardio);   // cardio ops copy fields unchecked
   if(isObj(d)&&Array.isArray(d.exercises))d.exercises=d.exercises.filter(isObj).map(fixItem)})});
 abInject(days);
 const C=P.cycle;let wk=0,of=0,phase='',deload=false,label='';
 if(C&&isMon(C.start)&&ws>=dnum(C.start)){let an=dnum(C.start);W.forEach(w=>{const s=dnum(w.start);if(w.new_block&&s<=ws&&s>an)an=s});
  const pat=patOk(C.pattern)?C.pattern:['prog','prog','prog','deload'],n=Math.round((ws-an)/7)%pat.length;wk=n+1;of=pat.length;deload=pat[n]==='deload';phase='build'}
 cov.forEach(w=>{if(typeof w.deload==='boolean')deload=w.deload;if(w.label)label=String(w.label).slice(0,14)});
 if(deload){deloadDays(days,C);phase='deload'}
 const r={weekStart:dstr(ws),weekNo:wk,of,phase,label,deload,days,warn,diff:{}};
 DOW.forEach(k=>r.diff[k]=dayDiff(ref[k],days[k]));
 return _pf.m[ds]=r}
const wkTxt=wk=>wk.weekNo?'Week '+wk.weekNo+' of '+wk.of+' · '+(wk.label||(wk.deload?'Deload':'Build')):(wk.label||(wk.deload?'Deload':'Base plan'));
// ---- plan validation before import / PUT (§C4). Hard errors reject; soft ones are counted. ----
const badItem=it=>{const I=Number.isInteger,rg=(v,a,b)=>typeof v==='number'&&v>=a&&v<=b;
 if(it.sets!==undefined&&!(I(it.sets)&&it.sets>=1&&it.sets<=10))return'sets';
 if(it.reps!==undefined){const r=Array.isArray(it.reps)?it.reps:[it.reps,it.reps];if(r.length!==2||!r.every(x=>I(x)&&x>=1&&x<=200)||r[0]>r[1])return'reps'}
 if(it.weight_kg!==undefined){const w=Array.isArray(it.weight_kg)?it.weight_kg:[it.weight_kg];if(!w.length||w.length>2||!w.every(x=>rg(x,0,100))||(w.length===2&&w[0]>w[1]))return'weight'}
 if(it.rest_s!==undefined&&!rg(it.rest_s,0,600))return'rest';return''};
// soft check: a cardio field that is present but not a number or [lo,hi] (speed/incline) or a positive number (duration)
const badCardio=(c,patch)=>{if(c===undefined)return 0;if(!isObj(c))return 1;let n=0;
 ['speed_kmh','incline_pct'].forEach(k=>{const v=c[k];if(v!==undefined&&!(isNum(v)||(Array.isArray(v)&&v.length>=1&&v.length<=2&&v.every(isNum))))n++});
 const d=c.duration_min;if(d!==undefined&&!(isNum(d)&&d>0))n++;
 if(!patch&&c.speed_kmh===undefined&&c.incline_pct===undefined)n++;   // whole-day cardio with neither: defaults are used
 return n};
function validatePlan(p){
 if(p.schema!=null&&p.schema!==1&&p.schema!==2)return{err:'Plan version not supported.'};
 const C=p.cycle;if(C!=null){if(typeof C!=='object'||!isMon(C.start))return{err:'Cycle start must be a Monday date.'};if(!patOk(C.pattern))return{err:"Cycle pattern isn't valid."}}
 const W=p.weeks;if(W==null)return{warn:0,n:0,cyc:C?(C.pattern||[]).length:0};
 if(!Array.isArray(W))return{err:'Weeks must be a list.'};if(W.length>26)return{err:'Too many week overrides (max 26).'};
 const seen={};let warn=0;
 for(let i=0;i<W.length;i++){const w=W[i];if(!w||typeof w!=='object'||!isMon(w.start))return{err:'Override '+(i+1)+': start must be a Monday date.'};
  const D='Override '+w.start;
  if(w.span!=null&&!(Number.isInteger(w.span)&&w.span>=1&&w.span<=12))return{err:D+": span can't be more than 12 weeks."};
  if(seen[w.start])warn++;seen[w.start]=1;
  const ops=w.ops==null?[]:w.ops;if(!Array.isArray(ops))return{err:D+": unknown change 'ops'."};if(ops.length>40)return{err:D+': too many changes (max 40).'};
  if(w.days!=null){if(typeof w.days!=='object'||Array.isArray(w.days))return{err:D+": unknown day 'days'."};
   for(const k of Object.keys(w.days)){if(DOW.indexOf(k)<0)return{err:D+": unknown day '"+k+"'."};const d=w.days[k];
    for(const it of (isObj(d)&&Array.isArray(d.exercises)?d.exercises:[])){const f=isObj(it)?badItem(it):'item';if(f)return{err:D+', '+DN[DOW.indexOf(k)]+': '+exN(it&&it.ex)+' has an invalid '+f+'.'}}}}
  for(const o of ops){if(!o||typeof o!=='object'||!OPS[o.op])return{err:D+": unknown change '"+(o&&o.op)+"'."};if(DOW.indexOf(o.day)<0)return{err:D+": unknown day '"+o.day+"'."};
   const it=o.op==='replace'?o.with:o.op==='add'?o.item:o.op==='set'?o:null;
   if((o.op==='replace'||o.op==='add')&&(!it||typeof it!=='object'))return{err:D+', '+DN[DOW.indexOf(o.day)]+": change '"+o.op+"' has no exercise."};
   const f=it?badItem(it):'';if(f)return{err:D+', '+DN[DOW.indexOf(o.day)]+': '+exN(it.ex||o.ex)+' has an invalid '+f+'.'}}}
 // soft errors: dry-run each surviving entry against the base days
 const base=p.days&&Object.keys(p.days).length?p.days:PLAN.days;
 wkEntries(p).forEach(w=>{const days=clone(base);DOW.forEach(k=>cleanDay(days[k],k));
  if(isObj(w.days))Object.keys(w.days).forEach(k=>{if(DOW.indexOf(k)<0)return;days[k]=clone(w.days[k]);
   if(!isObj(days[k])){warn++;days[k]=clone(base[k]);return}
   // unknown exercise ids in a whole-day override are soft (skipped + counted), like unknown ids in ops (§C4)
   const xs=days[k].exercises;if(Array.isArray(xs))warn+=xs.filter(it=>!(isObj(it)&&CAT[it.ex])).length;else if(xs!==undefined)warn++;
   warn+=badCardio(days[k].cardio)});
  (w.ops||[]).forEach(o=>{if(o.op==='cardio')warn+=badCardio(o.cardio&&typeof o.cardio==='object'?o.cardio:o,true);if(!applyOp(days,o))warn++})});
 return{warn,n:W.length,cyc:C?C.pattern.length:0}}
