// ---------- PR #19: "My workouts" tab (spec my-workouts/my-workouts.md) ----------
// Storage (section 9): plan.days stays the source of truth for what each day runs, so Home, the week sheet, the
// LCD day names and old readers are unchanged. Two optional fields carry the named workouts:
//   plan.workouts = [{id, name, type?, exercises}]  every strength workout, assigned or not (id = the session id
//                                                  written to days[k].session and stored in logged sessions)
//   plan.labels   = {id: name}                     every name ever given, kept after a delete so History still
//                                                  shows the name instead of a raw id
// A plan without these fields (an old device plan or an imported file) is read as one workout per strength day,
// named by its session label and assigned to that day. Nothing is written until the user saves a change here.
const WDAYS=['mon','tue','wed','thu','fri','sat','sun'];
const baseDays=()=>{const d=(DB.plan||{}).days;return isObj(d)&&Object.keys(d).length?d:PLAN.days};
const isStrDay=d=>isObj(d)&&!d.cardio&&Array.isArray(d.exercises)&&d.exercises.length>0&&d.session!=='rest'&&d.type!=='rest';
const dLbl=k=>DN[DOW.indexOf(k)];
// label of a session id: a name given in My workouts wins, then the built-in SN label, then the raw id
const wlab=s=>{const L=(DB.plan||{}).labels;return isObj(L)&&typeof L[s]==='string'&&L[s]?L[s]:snm(s)};
const isCardDay=k=>!!(baseDays()[k]&&baseDays()[k].cardio);
function wlist(){const P=DB.plan||{},days=baseDays(),out=[],seen={};
 if(Array.isArray(P.workouts))P.workouts.forEach(w=>{if(isObj(w)&&typeof w.id==='string'&&w.id&&!seen[w.id]&&Array.isArray(w.exercises)){seen[w.id]=1;
   out.push({id:w.id,name:typeof w.name==='string'&&w.name?w.name:wlab(w.id),type:w.type,exercises:clone(w.exercises)})}});
 // strength days whose session is not a known workout (old plans, imports, days changed by hand) become workouts
 WDAYS.forEach(k=>{const d=days[k];if(!isStrDay(d))return;const s=typeof d.session==='string'&&d.session?d.session:'day_'+k;
  const w=out.find(x=>x.id===s);
  if(w){if(!w.seen){w.exercises=clone(d.exercises);w.tywe=w.type||d.type;w.seen=1}return}   // an assigned day's content wins
  let id=s;if(seen[id])id=s+'_'+k;seen[id]=1;
  out.push({id,name:wlab(s),type:d.type,exercises:clone(d.exercises),seen:1,day:id===s?null:k})});
 out.forEach(w=>delete w.seen);return out}
// days (base plan) that run workout id
const wdays=(id,w)=>WDAYS.filter(k=>{const d=baseDays()[k];return isStrDay(d)&&(w&&w.day?w.day===k:d.session===id)});
const wfind=id=>wlist().find(w=>w.id===id);
const setsOf=xs=>xs.reduce((a,e)=>a+(+e.sets||0),0);
const exCount=xs=>xs.length+' exercise'+(xs.length===1?'':'s')+' · '+setsOf(xs)+' sets';
const dname=k=>DNF[DOW.indexOf(k)];
// "Fri", "Mon and Thu", "Mon, Thu and Sat"
const joinDays=ks=>{const a=ks.map(dLbl);return a.length<2?a.join(''):a.slice(0,-1).join(', ')+' and '+a[a.length-1]};
// short strip label: the built-in "Upper Push" / "Upper Pull" show as Push / Pull, as in the mockup
const shortN=n=>n==='Upper Push'?'Push':n==='Upper Pull'?'Pull':n;
// Write the workout list back: plan.workouts, labels, and days[] for the assignments in asg {id:[days]}.
// Strength days no longer assigned become rest days; cardio days are never touched.
function wcommit(list,asg){const P=clone(DB.plan||PLAN);if(!isObj(P.days)||!Object.keys(P.days).length)P.days=clone(PLAN.days);
 const labels=isObj(P.labels)?P.labels:{};list.forEach(w=>labels[w.id]=w.name);
 const owner={};Object.keys(asg).forEach(id=>asg[id].forEach(k=>{if(!isCardDay(k))owner[k]=id}));
 WDAYS.forEach(k=>{if(isCardDay(k))return;const w=list.find(x=>x.id===owner[k]);
  if(w)P.days[k]={session:w.id,type:w.type||'upper',exercises:clone(w.exercises)};
  else if(isStrDay(P.days[k])||!isObj(P.days[k]))P.days[k]={session:'rest',type:'rest'}});
 P.workouts=list.map(w=>({id:w.id,name:w.name,type:w.type||'upper',exercises:clone(w.exercises)}));P.labels=labels;
 DB.plan=P;_pf={};
 return api.putPlan(P).then(()=>api.buddy&&0).catch(()=>toast('Saved on this phone · Buddy not reached','t503'))}
// current assignment map from the base days
function wasg(list){const a={};list.forEach(w=>a[w.id]=wdays(w.id,w));return a}
function wnewId(list){const L=(DB.plan||{}).labels||{};let n=1;const used=id=>list.some(w=>w.id===id)||Object.prototype.hasOwnProperty.call(L,id)||Object.prototype.hasOwnProperty.call(SN,id)||WDAYS.some(k=>(baseDays()[k]||{}).session===id);
 while(used('w'+n))n++;return 'w'+n}
const wclean=s=>String(s||'').trim().replace(/\s+/g,' ').slice(0,40);
const nameTaken=(n,skip)=>wlist().some(w=>w.id!==skip&&w.name.toLowerCase()===n.toLowerCase());

// ---------- list ----------
function vWorkouts(){const list=wlist(),days=baseDays(),now=nowDate();
 let h='<div class="scr mw"><div class="hd"><div><div class="cap">'+fd(iso(now))+'</div><h1>My <em>workouts</em></h1></div><button class="newb" data-a="mwnew">'+ic('i-plus',20)+'New</button></div>';
 h+='<div class="g wk2"><div class="twh"><h2>Week <em>plan</em></h2><span class="cnt">Base plan · every week</span></div><div class="wstrip">'+WDAYS.map(k=>{const d=days[k]||{};
  if(d.cardio)return '<div class="wdc car"><b>'+dLbl(k)+'</b><small>Cardio</small></div>';
  if(!isStrDay(d))return '<div class="wdc rest"><b>'+dLbl(k)+'</b><small>Rest</small></div>';
  const t=shortN(wlab(d.session));return '<div class="wdc"><b>'+dLbl(k)+'</b><small'+(t.length>7?' class="lng"':'')+'>'+esc(shortN(wlab(d.session)))+'</small></div>'}).join('')+'</div></div>';
 h+='<div class="lsth"><h2>Strength <em>workouts</em></h2><span class="cnt">'+list.length+' workout'+(list.length===1?'':'s')+'</span></div><div class="g wlist">';
 h+=list.length?list.map(w=>{const ds=wdays(w.id,w),ex=w.exercises[0];
  return '<div class="wr" data-a="mwopen" data-v="'+esc(w.id)+'" role="button" tabindex="0"><span class="tile" style="--s:36px">'+ic(ex&&CAT[ex.ex]?CAT[ex.ex][4]:'ex-dumbbell',24,'ic')+'</span><div><b class="nm">'+esc(w.name)+'</b><small>'+(w.exercises.length?exCount(w.exercises):'No exercises')+(ds.length?'':' · not assigned')+'</small></div>'+
   (ds.length?'<span class="dp">'+ds.map(dLbl).join(' · ')+'</span>':'<span></span>')+'<button class="more" data-a="mwmenu" data-v="'+esc(w.id)+'" aria-label="More for '+esc(w.name)+'">'+ic('i-more',20)+'</button></div>'}).join('')
  :'<p class="lnote">No strength workouts yet. Tap + New to create one.</p>';
 h+='</div><div class="lsth sec2"><h2>Cardio <em>days</em></h2><span class="cnt">Read-only</span></div><div class="g wlist">';
 h+=WDAYS.filter(isCardDay).map(k=>{const d=days[k],c=d.cardio||{};
  return '<div class="wr ro"><span class="tile" style="--s:36px">'+ic(c.mode==='intervals'?'ex-treadmill-run':'ex-treadmill',24,'ic')+'</span><div><b class="nm">'+esc(snm(d.session))+'</b><small>'+esc(c.mode==='intervals'?'Intervals':c.mode==='easy_walk'?'Easy walk':'Zone 2 walk')+' · '+(+c.duration_min||30)+' min</small></div>'+
   '<span class="dp car">'+ic('i-lock',12)+dLbl(k)+'</span><span class="more" aria-label="'+esc(snm(d.session))+' is read-only">'+ic('i-lock',20)+'</span></div>'}).join('');
 return h+'</div></div>'+tabs()}

// ---------- workout editor ----------
const we=()=>S.we;
const weSnap=e=>JSON.stringify([e.name,e.exs,e.days.slice().sort()]);
const weDirty=()=>{const e=S.we;return !!e&&(e.isNew||weSnap(e)!==e.orig)};
function weOpen(id,isNew,w){const x=w||wfind(id);if(!x)return;S.we={id:x.id,isNew:!!isNew,name:x.name,type:x.type,exs:clone(x.exercises),days:isNew?[]:wdays(x.id,x),focus:null};
 S.we.orig=weSnap(S.we);S.screen='wedit';S.modal=null;render()}
// the saved workout that runs on day k (base plan), or null
function dayOwner(k){const d=baseDays()[k];if(!isStrDay(d))return null;return wlist().find(w=>wdays(w.id,w).includes(k))||null}
const chipShort=n=>{n=shortN(n);return n.length>7?n.slice(0,6)+'…':n};
// superset pairs: two neighbours with the same ss. Returns the letter per index.
function ssLetters(xs){const L={};let n=0;for(let i=0;i<xs.length-1;i++)if(xs[i].ss&&xs[i].ss===xs[i+1].ss&&!(xs[i-1]&&xs[i-1].ss===xs[i].ss)){L[i]=String.fromCharCode(65+n++);}return L}
// drop ss from items that are not in a valid neighbouring pair
function ssClean(xs){const before=xs.filter(x=>x.ss).length;for(let i=0;i<xs.length;i++){const s=xs[i].ss;if(!s)continue;
  const ok=(xs[i-1]&&xs[i-1].ss===s&&!(xs[i-2]&&xs[i-2].ss===s))||(xs[i+1]&&xs[i+1].ss===s&&!(xs[i+2]&&xs[i+2].ss===s));if(!ok)delete xs[i].ss}
 return before&&!xs.filter(x=>x.ss).length||xs.filter(x=>x.ss).length<before}
const xdesc=pe=>esc(planStr(pe))+' · <span class="nw">rest '+(+pe.rest_s||0)+' s</span>';
function xrow(e,i){return '<div class="xr" data-i="'+i+'"><button class="grip" data-g="'+i+'" data-a="noop" aria-label="Reorder '+esc(exN(e.ex))+'. Drag, or use the arrow keys">'+ic('i-grip',20)+'</button>'+
 '<span class="tile" style="--s:38px">'+ic(CAT[e.ex]?CAT[e.ex][4]:'ex-dumbbell',26,'ic')+'</span><button class="xb2" data-a="mwex" data-v="'+i+'"><b class="nm">'+esc(exN(e.ex))+'</b><small>'+xdesc(e)+'</small></button><span class="ch">'+ic('i-chev',18)+'</span></div>'}
function vWEdit(){const e=S.we;if(!e)return vWorkouts();const dirty=weDirty(),L=ssLetters(e.exs),parts=e.name.trim().split(' ');
 const last=parts.length>1?parts.pop():'',first=parts.join(' ');
 let h='<div class="scr we mw"><div class="weh"><button class="bk" data-a="mwback" aria-label="Back to My workouts">'+ic('i-back',22)+'</button><div class="sp"><div class="cap">'+(e.isNew?'New workout':'Edit workout')+'</div><h1>'+(last?esc(first)+' <em>'+esc(last)+'</em>':'<em>'+esc(first)+'</em>')+'</h1></div>'+
  '<div class="rt">'+(dirty?'<span class="unsaved"><i></i>Unsaved</span>':'')+(e.isNew&&!wfind(e.id)?'':'<button class="ib2" data-a="mwmenu" data-v="'+esc(e.id)+'" aria-label="More">'+ic('i-more',20)+'</button>')+'</div></div>';
 h+='<div class="g nmrow"><div class="fl"><label>Workout name</label><span class="nv">'+esc(e.name)+'</span></div><button class="pen" data-a="mwren" data-v="edit" aria-label="Rename workout">'+ic('i-pencil',20)+'</button></div>';
 // assigned days
 const swaps=[];
 h+='<div class="g asg"><div class="ah"><b>Assigned <em>days</em></b><small>Tap a day to turn it on or off</small></div><div class="astrip">'+WDAYS.map(k=>{
  if(isCardDay(k))return '<button class="ad car" disabled aria-label="'+dname(k)+', cardio day"><span>'+dLbl(k)+'</span><small>Cardio</small></button>';
  const on=e.days.includes(k),o=dayOwner(k),mine=o&&o.id===e.id&&!e.isNew;let lab;
  if(on){lab='This one';if(o&&!mine)swaps.push([k,o])}
  else if(o&&!(mine&&!on))lab=chipShort(o.name);else lab=mine?'Rest':(isStrDay(baseDays()[k])?chipShort(wlab(baseDays()[k].session)):'Rest');
  return '<button class="ad'+(on?' on':'')+'" data-a="mwday" data-v="'+k+'" aria-pressed="'+on+'" aria-label="'+dname(k)+', '+(on?'this workout':esc(lab))+'"><span>'+dLbl(k)+'</span><small'+(String(lab).length>7?' class="lng"':'')+'>'+esc(lab)+'</small></button>'}).join('')+'</div>';
 swaps.forEach(([k,o])=>{const left=wdays(o.id,o).filter(x=>x!==k&&!(x===k));
  h+='<div class="swap" role="status">'+ic('i-alert',16)+'<span><b>'+dLbl(k)+'</b> has <b>'+esc(o.name)+'</b>. Saving swaps them: '+dLbl(k)+' uses '+esc(e.name)+', and '+esc(o.name)+' stays in My workouts'+(left.length?', on '+joinDays(left):', not assigned')+'.</span></div>'});
 h+=(swaps.length?'':'<p class="an">'+(e.days.length?'Wed and Sun are cardio days and stay as they are.':'Not assigned yet. It stays in My workouts until you pick a day.')+'</p>')+'</div>';
 // exercises
 h+='<div class="dsum"><h2>Exercises</h2><span class="cnt">'+(e.exs.length?exCount(e.exs):'None yet')+'</span></div><div class="g xlist">';
 if(!e.exs.length)h+='<p class="lnote">No exercises yet. Add at least one to save this workout.</p>';
 for(let i=0;i<e.exs.length;i++){if(L[i]){h+='<div class="ssg"><div class="ssl">'+ic('i-bolt',12)+'Superset '+L[i]+'</div>'+xrow(e.exs[i],i)+xrow(e.exs[i+1],i+1)+'</div>';i++}else h+=xrow(e.exs[i],i)}
 h+='</div><button class="addx" data-a="mwadd">'+ic('i-plus',20)+'Add exercise</button></div>';
 const canSave=dirty&&e.exs.length>0;
 return h+'<div class="abar"><button class="dsc" data-a="mwdiscard">Discard</button><button class="sv'+(canSave?'':' off')+'" data-a="mwsave"'+(canSave?'':' disabled')+'>'+ic('i-check',20)+'Save workout</button></div>'}

// ---------- sheets and dialogs ----------
const bsheet=(h,cls,st)=>'<div class="ov mwov" data-a="mwclose"><div class="bsheet '+(cls||'')+'" data-a="noop"'+(st?' style="'+st+'"':'')+'><div class="grab"></div>'+h+'</div></div>';
const dlg=h=>'<div class="ov mwov ctr" data-a="noop"><div class="dlg" role="dialog" aria-modal="true" data-a="noop">'+h+'</div></div>';
const xbtn='<button class="xb" data-a="mwclose" aria-label="Close">'+ic('i-x',22)+'</button>';
function nameSheet(){const n=S.mwn,isNew=n.mode==='new',len=n.name.length,ok=!!wclean(n.name),dup=ok&&nameTaken(wclean(n.name),n.skip);
 let h='<div class="shh"><div class="sp"><h2>'+(isNew?'New <em>workout</em>':'Rename <em>workout</em>')+'</h2><div class="sub">'+(isNew?'Give it a name, then add exercises':'Shown on Home, in My workouts and in the Week plan')+'</div></div>'+xbtn+'</div>';
 h+='<label class="nin"><input id="mwnm" data-i="mwname" maxlength="24" autocomplete="off" placeholder="Workout name" aria-label="Workout name" value="'+esc(n.name)+'"></label><div class="cnt2"><span id="mwdup">'+(dup?'You already have a workout called this':'')+'</span><span id="mwnc">'+len+'/24</span></div>';
 if(isNew){h+='<div class="lbl3">Start from</div><button class="opt'+(n.from==='blank'?' on':'')+'" data-a="mwfrom" data-v="blank" role="radio" aria-checked="'+(n.from==='blank')+'"><span class="rb"></span><div><b>Blank workout</b><small>Add exercises one by one</small></div></button>'+
  '<button class="opt'+(n.from==='copy'?' on':'')+'" data-a="mwfrom" data-v="copy" role="radio" aria-checked="'+(n.from==='copy')+'"><span class="rb"></span><div><b>Copy an existing workout</b><small>Start from its exercises, then change them</small></div></button>';
  if(n.from==='copy')h+='<label class="ssel"><select id="mwcp" data-c="mwcopy" aria-label="Workout to copy">'+wlist().map(w=>'<option value="'+esc(w.id)+'"'+(w.id===n.copy?' selected':'')+'>'+esc(w.name)+'</option>').join('')+'</select><span class="ch">'+ic('i-chev',20)+'</span></label>'}
 return bsheet(h+'<button class="cta2" id="mwngo" data-a="mwngo"'+(ok?'':' disabled')+'>'+(isNew?'Create workout':'Save name')+'</button>')}
function menuSheet(){const w=wfind(S.mwid);if(!w)return'';const ds=wdays(w.id,w);
 const row=(a,i,t,s,red)=>'<button class="mrow" data-a="'+a+'"><span class="mi'+(red?' red':'')+'">'+ic(i,20)+'</span><div><b'+(red?' class="red"':'')+'>'+t+'</b><small>'+s+'</small></div></button>';
 return bsheet('<div class="shh"><span class="tile" style="--s:42px">'+ic(w.exercises[0]&&CAT[w.exercises[0].ex]?CAT[w.exercises[0].ex][4]:'ex-dumbbell',28,'ic')+'</span><div class="sp"><h2>'+esc(w.name)+'</h2><div class="sub">'+(w.exercises.length?w.exercises.length+' exercises':'No exercises')+' · '+(ds.length?'assigned to '+joinDays(ds):'not assigned')+'</div></div>'+xbtn+'</div>'+
  '<div class="mlist" style="margin-top:8px">'+row('mwren','i-pencil','Rename','Change the name shown on Home and here')+row('mwmopen','i-swap','Edit exercises','Sets, reps, weight, rest, supersets')+
  row('mwmopen','i-cal','Assign days','Choose which days use this workout')+row('mwdup','i-copy','Duplicate','Makes “'+esc(w.name)+' (copy)”, not assigned')+row('mwdelask','i-trash','Delete workout','Asks you to confirm first',1)+'</div>')}
function delDlg(){const w=wfind(S.mwid);if(!w)return'';const ds=wdays(w.id,w);
 return dlg('<h2>Delete <em>'+esc(w.name)+'</em>?</h2><p>'+(ds.length?'It’s assigned to <b style="color:#fff">'+joinDays(ds)+'</b>. After deleting, '+joinDays(ds)+(ds.length>1?' become rest days':' becomes a rest day')+' until you assign another workout. ':'')+'Workouts you already logged stay in History.</p>'+
  '<button class="b3" style="margin-top:0" data-a="mwdelgo">Delete workout</button><button class="b2" data-a="mwclose" data-af="1">Cancel</button>')}
const leaveDlg=()=>dlg('<h2>Save <em>changes</em>?</h2><p>You changed '+esc(S.we?S.we.name:'this workout')+'. If you leave without saving, those changes are lost.</p>'+
 '<button class="b1" data-a="mwleavesave"'+(S.we&&S.we.exs.length?'':' disabled')+'>Save workout</button><button class="b3" data-a="mwleavedisc">Discard changes</button><button class="b2" data-a="mwclose" data-af="1">Keep editing</button>');
// exercise sheet (plan-editor design)
const isBW=ex=>!CAT[ex]||CAT[ex][1]!=='rw';
const wUnit=ex=>CAT[ex]&&CAT[ex][2]==='hand'?'per hand':CAT[ex]&&CAT[ex][2]==='total'?'total':'';
const stp=(f,lab,sub,val,unit,dis)=>'<div class="frow"><label>'+lab+(sub?'<small>'+sub+'</small>':'')+'</label>'+(dis?'<span></span><span class="val">'+val+'</span><span></span>':'<button class="pmb" data-a="mwst" data-v="'+f+',-1" aria-label="Decrease '+lab+'">'+ic('i-minus',20)+'</button><span class="val">'+val+'</span><button class="pmb" data-a="mwst" data-v="'+f+',1" aria-label="Increase '+lab+'">'+ic('i-plus',20)+'</button>')+'<span class="unit">'+unit+'</span></div>';
function exSheet(){const e=S.we,x=S.mwx;if(!e||!x)return'';const it=x.it,xs=e.exs,i=x.i,hold=CAT[it.ex]&&CAT[it.ex][1]==='hold',bw=isBW(it.ex),L=ssLetters(xs);
 let letter='';for(const k in L)if(+k===i||+k+1===i)letter=L[k];
 const prevOk=i>0,nextOk=i<xs.length-1,prev=xs[i-1]&&xs[i-1].ss&&xs[i-1].ss===it.ss,next=xs[i+1]&&xs[i+1].ss&&xs[i+1].ss===it.ss&&it.ss;
 const cur=it.ss&&(prev||next)?(prev?'prev':'next'):'none';
 let h='<div class="shh"><span class="tile" style="--s:42px">'+ic(CAT[it.ex]?CAT[it.ex][4]:'ex-dumbbell',28,'ic')+'</span><div class="sp"><h2>'+esc(exN(it.ex))+'</h2><div class="sub">'+esc(e.name)+(letter?' · Superset '+letter:'')+'</div></div>'+xbtn+'</div><div class="fcard">';
 h+=stp('sets','Sets','1–10',it.sets,'');
 h+=stp('rmin',hold?'Min hold':'Min reps','',it.reps[0],hold?'s':'reps')+stp('rmax',hold?'Max hold':'Max reps','',it.reps[1],hold?'s':'reps');
 const wv=it.weight_kg,rng=Array.isArray(wv);
 if(bw)h+=stp('w','Weight','bodyweight','BW','',1);
 else if(rng)h+=stp('wlo','Min weight',wUnit(it.ex),fk(wv[0]),'kg')+stp('whi','Max weight',wUnit(it.ex),fk(wv[1]),'kg');
 else h+=stp('w','Weight',wUnit(it.ex),wv!=null?fk(wv):'—','kg');
 const second=cur==='prev';
 h+=stp('rest','Rest',second?'after the pair':'',+it.rest_s||0,'s')+'</div>';
 if(!bw)h+='<div class="lbl2"><b>Weight range</b><button class="rngtog" data-a="mwrng" role="switch" aria-checked="'+rng+'">'+(rng?'On':'Off')+' <span class="mwtog'+(rng?'':' off')+'"></span></button></div>';
 h+='<div class="lbl2" style="margin-top:2px"><b>Superset</b><small>Back-to-back, rest after the pair</small></div><div class="sseg" role="group" aria-label="Superset">'+
  [['none','None',1],['prev','With previous',prevOk],['next','With next',nextOk]].map(([v,t,ok])=>'<button data-a="mwss" data-v="'+v+'" aria-pressed="'+(cur===v)+'"'+(ok?'':' disabled')+'>'+t+'</button>').join('')+'</div>';
 if(cur!=='none')h+='<p class="hint">Paired with <b style="color:#E6ECFA">'+esc(exN(xs[cur==='prev'?i-1:i+1].ex))+'</b>. A superset is two exercises in a row.</p>';
 return bsheet(h+'<div class="sacts"><button class="rm" data-a="mwxrm" aria-label="Remove exercise">'+ic('i-trash',20)+'</button><button class="sw2b" data-a="mwswap">'+ic('i-swap',20)+'Swap</button><button class="done" data-a="mwxdone">'+ic('i-check',20)+'Done</button></div>','exs')}
// add / swap picker
const PGRP=[['bw','Bodyweight'],['rw','Dumbbell'],['hold','Holds']];
function pickRows(){const e=S.we,p=S.mwp,q=(p.q||'').trim().toLowerCase(),ids=Object.keys(CAT).filter(id=>['bw','rw','hold'].includes(CAT[id][1]));
 let h='';PGRP.forEach(([t,g])=>{if(p.f!=='all'&&p.f!==t)return;const xs=ids.filter(id=>CAT[id][1]===t&&(!q||CAT[id][0].toLowerCase().includes(q)));if(!xs.length)return;
  h+='<div class="pgrp">'+g+'</div>'+xs.map(id=>{const c=CAT[id],inw=e.exs.some(x=>x.ex===id),sub=t==='hold'?'Timed hold · seconds':t==='bw'?'Bodyweight':c[2]==='hand'?'Per hand':'Total weight'+(c[3]?' · each side':'');
   return '<button class="prow'+(inw?' in':'')+'" data-a="mwpick" data-v="'+id+'"><span class="tile" style="--s:38px">'+ic(c[4],26,'ic')+'</span><div><b>'+esc(c[0])+'</b><small>'+sub+(inw?' · in this workout':'')+'</small></div><span class="add">'+ic(inw?'i-check':'i-plus',20)+'</span></button>'}).join('')});
 return h||'<p class="lnote">No exercises match.</p>'}
function pickSheet(){const e=S.we,p=S.mwp;if(!e||!p)return'';
 return bsheet('<div class="shh"><div class="sp"><h2>'+(p.swap!=null?'Swap <em>exercise</em>':'Add <em>exercise</em>')+'</h2><div class="sub">'+esc(e.name)+(p.swap!=null?' · replaces '+esc(exN(e.exs[p.swap].ex)):' · added at the end')+'</div></div>'+xbtn+'</div>'+
  '<label class="search">'+ic('i-search',20)+'<input id="mwq" data-i="mwq" placeholder="Search exercises" aria-label="Search exercises" value="'+esc(p.q||'')+'"></label>'+
  '<div class="fchips">'+[['all','All']].concat(PGRP).map(([v,t])=>'<button class="'+(p.f===v?'on':'')+'" data-a="mwfilt" data-v="'+v+'">'+t+'</button>').join('')+'</div><div class="plist" id="mwpl">'+pickRows()+'</div>','pick','top:56px')}
function mwModal(){const m=S.modal;
 if(m==='mwname')return nameSheet();if(m==='mwmenu')return menuSheet();if(m==='mwdel')return delDlg();if(m==='mwleave')return leaveDlg();
 if(m==='mwex')return exSheet();if(m==='mwpick')return pickSheet();
 if(m==='mwrm'){const x=S.mwx;return x?dlg('<h2>Remove <em>'+esc(exN(x.it.ex))+'</em>?</h2><p>It is removed from this workout when you save.</p><button class="b3" style="margin-top:0" data-a="mwxrmgo">Remove exercise</button><button class="b2" data-a="mwexback" data-af="1">Cancel</button>'):''}
 return null}

// ---------- actions ----------
// leave the editor (to screen s); ask first when there are unsaved changes
function weLeave(go){if(weDirty()){S.mwgo=go;S.modal='mwleave';render()}else{S.we=null;go()}}
function weSave(){const e=S.we;if(!e||!e.exs.length)return false;const list=wlist(),asg=wasg(list);let w=list.find(x=>x.id===e.id);
 if(!w){w={id:e.id};list.push(w)}
 Object.assign(w,{name:e.name,type:e.type||w.type||'upper',exercises:clone(e.exs)});delete w.day;
 // days turned off become Rest unless another workout took them; chosen days move to this workout
 Object.keys(asg).forEach(id=>{if(id!==e.id)asg[id]=asg[id].filter(k=>!e.days.includes(k))});
 asg[e.id]=e.days.slice();
 wcommit(list,asg);return true}
const goList=()=>{S.screen='workouts';S.modal=null;render()};
Object.assign(act,{
 mwnew(){const l=wlist();S.mwn={mode:'new',name:'',from:'copy',copy:(l.find(w=>w.id==='upper_pull')||l[0]||{}).id||null};if(!l.length)S.mwn.from='blank';S.modal='mwname';render();const i=$('#mwnm');if(i)i.focus()},
 mwfrom(v){S.mwn.from=v;render();const i=$('#mwnm');if(i){i.focus();i.setSelectionRange(i.value.length,i.value.length)}},
 mwngo(){const n=S.mwn,name=wclean(n.name);if(!name){toast('Enter a workout name');return}
  if(n.mode==='rename'){S.modal=null;
   if(n.skip==='edit'&&S.we){S.we.name=name;render();return}
   const list=wlist(),w=list.find(x=>x.id===n.skip);if(!w)return render();w.name=name;delete w.day;wcommit(list,wasg(list)).then(()=>{});toast('Renamed to '+name);render();return}
  const list=wlist(),src=n.from==='copy'?list.find(x=>x.id===n.copy):null;
  S.modal=null;weOpen(null,true,{id:wnewId(list),name,type:src?src.type:'upper',exercises:src?clone(src.exercises):[]})},
 mwopen(v){weOpen(v,false)},
 mwmenu(v){S.mwid=v;S.modal='mwmenu';render()},
 mwmopen(){const id=S.mwid;S.modal=null;if(S.screen==='wedit'&&S.we&&S.we.id===id)return render();
  if(S.screen==='wedit')return weLeave(()=>weOpen(id,false));weOpen(id,false)},
 mwren(v){const edit=v==='edit'&&S.we;const w=edit?null:wfind(S.mwid);if(!edit&&!w)return;
  S.mwn={mode:'rename',name:edit?S.we.name:w.name,skip:edit?'edit':w.id};S.modal='mwname';render();const i=$('#mwnm');if(i){i.focus();i.select()}},
 mwdup(){const list=wlist(),w=list.find(x=>x.id===S.mwid);S.modal=null;if(!w)return render();const asg=wasg(list);
  const c={id:wnewId(list),name:w.name+' (copy)',type:w.type,exercises:clone(w.exercises)};list.splice(list.indexOf(w)+1,0,c);asg[c.id]=[];
  wcommit(list,asg);toast(c.name+' added · not assigned');render()},
 mwdelask(){S.modal='mwdel';render()},
 mwdelgo(){const list=wlist(),i=list.findIndex(x=>x.id===S.mwid);S.modal=null;if(i<0)return render();const w=list[i],ds=wdays(w.id,w),asg=wasg(list);
  list.splice(i,1);delete asg[w.id];   // labels keep the name, so logged sessions keep their History label
  const inEd=S.screen==='wedit';if(inEd)S.we=null;
  wcommit(list,asg);if(inEd)S.screen='workouts';toast(w.name+' deleted'+(ds.length?' · '+joinDays(ds)+(ds.length>1?' are':' is')+' now '+(ds.length>1?'rest days':'a rest day'):''));render()},
 mwclose(){const m=S.modal;if(m==='mwex'||m==='mwpick'||m==='mwrm'){S.modal=null;if(m==='mwpick'&&S.mwp&&S.mwp.swap!=null)S.modal='mwex';S.mwp=null;render();return}
  if(m==='mwname'&&S.mwn&&S.mwn.mode==='rename'&&S.mwn.skip!=='edit'&&S.screen!=='wedit'){}
  S.modal=null;render()},
 mwexback(){S.modal='mwex';render()},
 mwback(){weLeave(goList)},
 mwdiscard(){weLeave(goList)},
 mwsave(){if(!weSave())return;S.we=null;goList();toast('Workout saved · base plan, every week')},
 mwleavesave(){const go=S.mwgo;S.mwgo=null;if(!weSave())return;S.we=null;S.modal=null;(go||goList)();toast('Workout saved · base plan, every week')},
 mwleavedisc(){const go=S.mwgo;S.mwgo=null;S.we=null;S.modal=null;(go||goList)()},
 mwday(k){const e=S.we;if(!e||isCardDay(k))return;const i=e.days.indexOf(k);if(i<0)e.days.push(k);else e.days.splice(i,1);render()},
 mwadd(){S.mwp={q:'',f:'all',swap:null};S.modal='mwpick';render()},
 mwswap(){S.mwp={q:'',f:'all',swap:S.mwx.i};S.modal='mwpick';render()},
 mwfilt(v){S.mwp.f=v;render()},
 mwpick(id){const e=S.we,p=S.mwp;if(!e||!CAT[id])return;S.modal=null;
  if(p.swap!=null){const it=e.exs[p.swap];it.ex=id;if(isBW(id)){delete it.weight_kg;if(CAT[id][1]==='bw')it.load='bw';else delete it.load}else{delete it.load;if(it.weight_kg==null)it.weight_kg=10}
   if(CAT[id][3])it.per_side=true;else delete it.per_side;S.mwx={i:p.swap,it:clone(it)};S.mwp=null;S.modal='mwex';render();return}
  const it={ex:id,sets:3,reps:[8,10],rest_s:60};if(CAT[id][1]==='bw')it.load='bw';else if(CAT[id][1]==='rw')it.weight_kg=10;if(CAT[id][3])it.per_side=true;
  e.exs.push(it);S.mwp=null;render()},
 mwex(v){const e=S.we,i=+v;if(!e||!e.exs[i])return;const it=clone(e.exs[i]);it.reps=Array.isArray(it.reps)?it.reps.slice():[it.reps,it.reps];S.mwx={i,it};S.modal='mwex';render()},
 mwst(v){const[f,d]=v.split(','),n=+d,it=S.mwx.it,c=(x,a,b)=>Math.max(a,Math.min(b,x));
  if(f==='sets')it.sets=c(it.sets+n,1,10);
  if(f==='rmin'){it.reps[0]=c(it.reps[0]+n,1,200);if(it.reps[0]>it.reps[1])it.reps[1]=it.reps[0]}
  if(f==='rmax'){it.reps[1]=c(it.reps[1]+n,1,200);if(it.reps[1]<it.reps[0])it.reps[0]=it.reps[1]}
  const r1=x=>Math.round(x*2)/2,wv=it.weight_kg;
  if(f==='w')it.weight_kg=c(r1((wv!=null?+wv:0)+n*.5),0,100);
  if(f==='wlo'||f==='whi'){const a=Array.isArray(wv)?wv.slice():[wv||0,wv||0];if(f==='wlo'){a[0]=c(r1(a[0]+n*.5),0,100);if(a[0]>a[1])a[1]=a[0]}else{a[1]=c(r1(a[1]+n*.5),0,100);if(a[1]<a[0])a[0]=a[1]}it.weight_kg=a}
  if(f==='rest')it.rest_s=c((+it.rest_s||0)+n*15,0,600);
  render()},
 mwrng(){const it=S.mwx.it;it.weight_kg=Array.isArray(it.weight_kg)?it.weight_kg[0]:[it.weight_kg!=null?it.weight_kg:10,it.weight_kg!=null?it.weight_kg:10];render()},
 mwss(v){const e=S.we,x=S.mwx,xs=e.exs,i=x.i,it=x.it,cur=it.ss;
  // unlink the current pair first
  const unpair=j=>{const s=xs[j]&&xs[j].ss;if(s){xs.forEach(y=>{if(y.ss===s)delete y.ss});if(it.ss===s)delete it.ss}};
  unpair(i);xs[i]=clone(it);
  if(v!=='none'){const j=v==='prev'?i-1:i+1;if(xs[j]){unpair(j);const id='s'+(Date.now()%1e6);it.ss=id;xs[j].ss=id;xs[i]=clone(it)}}
  render()},
 mwxdone(){const e=S.we,x=S.mwx;if(e&&x){e.exs[x.i]=clone(x.it);if(ssClean(e.exs))toast('Superset unlinked')}S.modal=null;S.mwx=null;render()},
 mwxrm(){S.modal='mwrm';render()},
 mwxrmgo(){const e=S.we,x=S.mwx;if(e&&x){e.exs.splice(x.i,1);if(ssClean(e.exs))toast('Superset unlinked')}S.modal=null;S.mwx=null;render()}
});
// move exercise block i (a superset pair moves together) so it starts at index j
function xmove(from,to){const xs=S.we.exs,L=ssLetters(xs);let s=from,n=1;if(L[from])n=2;else if(from>0&&L[from-1]){s=from-1;n=2}
 const blk=xs.splice(s,n);let t=to;if(t>s)t-=n;t=Math.max(0,Math.min(xs.length,t));
 // never drop inside another pair
 const L2=ssLetters(xs);if(t>0&&L2[t-1])t++;
 xs.splice(t,0,...blk);if(ssClean(xs))toast('Superset unlinked')}
// boot (moved from app4 so the My workouts screens and actions above exist first)
(function init(){
 loadQ();
 try{const d=JSON.parse(localStorage.getItem('bd_draft')||'null');if(d&&d.wo)S.draft=d}catch(e){}
 if(!S.paired){S.screen='pair';render();return}
 render();api.loadAll();pump();
})();
// PR #19: drag an exercise by its grip to reorder (pointer events; arrow keys move it too). A superset pair moves together.
let dg=null;
APP.addEventListener('pointerdown',e=>{const g=e.target.closest('.grip');if(!g||S.screen!=='wedit'||S.modal)return;dg={i:+g.dataset.g,y0:e.clientY,row:g.closest('.xr'),moved:false,id:e.pointerId};try{g.setPointerCapture(e.pointerId)}catch(err){}});
APP.addEventListener('pointermove',e=>{if(!dg||e.pointerId!==dg.id)return;const dy=e.clientY-dg.y0;if(Math.abs(dy)>6)dg.moved=true;if(dg.moved){dg.row.style.transform='translateY('+dy+'px)';dg.row.classList.add('drag')}});
APP.addEventListener('pointerup',e=>{if(!dg||e.pointerId!==dg.id)return;const d=dg;dg=null;d.row.style.transform='';d.row.classList.remove('drag');if(!d.moved)return;
 const rows=[...APP.querySelectorAll('.xlist .xr')].filter(r=>r!==d.row),y=e.clientY;let to=rows.length;for(let j=0;j<rows.length;j++){const b=rows[j].getBoundingClientRect();if(y<b.top+b.height/2){to=+rows[j].dataset.i;break}}
 if(to===rows.length&&rows.length)to=+rows[rows.length-1].dataset.i+1;xmove(d.i,to);render()});
APP.addEventListener('pointercancel',()=>{if(dg){dg.row.style.transform='';dg.row.classList.remove('drag');dg=null}});
APP.addEventListener('keydown',e=>{const g=e.target.closest&&e.target.closest('.grip');if(!g||!['ArrowUp','ArrowDown'].includes(e.key))return;e.preventDefault();const i=+g.dataset.g;xmove(i,e.key==='ArrowUp'?i-1:i+2);render();const g2=APP.querySelector('.grip[data-g="'+Math.max(0,e.key==='ArrowUp'?i-1:i+1)+'"]');if(g2)g2.focus()});

