
// ---------- Profiles instead of pairing (Cody, 21 Dec 2026) ----------
// A new device enters the Buddy's 6-digit PIN once (pairing screen, bd_key), then picks a profile. The chosen profile is
// remembered per browser in localStorage (bd_profile = {id,name}); bd_remember='0' means "ask every time".
// Every data request carries X-Buddy-Profile (api.prof). A remembered profile that was deleted leads back to the
// picker with a note, never to another profile. Drafts are per profile (dkey), queued writes carry their profile.
const PF=S.pf;
const pfById=id=>PF.list.find(p=>p.id===id)||null;
const pfCur=()=>pfById(api.prof);
const pfName=()=>{const p=pfCur();return p?p.name:''};
const pfPoss=n=>n+'’s';
const pfInit=n=>{const c=[...String(n).trim()][0]||'?';return c.toUpperCase()};
const pfAv=(p,s)=>'<span class="pfav pfc'+(p?p.color|0:0)+'" style="width:'+s+'px;height:'+s+'px;font-size:'+Math.round(s*.42)+'px">'+esc(pfInit(p?p.name:''))+'</span>';
const pfChev=ic('i-chev',18,'i pfchev');
const pfSaved=()=>{try{const v=JSON.parse(lsGet('bd_profile')||'null');return v&&v.id?v:null}catch(e){return null}};
const pfRemember=(p)=>{if(PF.rem&&p)lsSet('bd_profile',JSON.stringify({id:p.id,name:p.name}));else lsSet('bd_profile',null)};
function pfSub(p,withDate){const n=p.workouts|0;if(!n)return p.origin?'No workouts yet':'New · no workouts yet';
 return n+' workout'+(n===1?'':'s')+(withDate&&p.last?' · '+fd(p.last):'')}
async function pfFetch(){const r=await api.raw('GET','/api/profiles');if(!r.ok)throw new Error('HTTP '+r.status);const j=await r.json();
 PF.list=Array.isArray(j.profiles)?j.profiles:[];if(j.max)PF.max=j.max;return PF.list}
async function pfPost(b){const r=await api.raw('POST','/api/profiles',JSON.stringify(b),{'Content-Type':'application/json'});
 const j=await r.json().catch(()=>({}));return{ok:r.ok,status:r.status,j}}

// Open profile p on this device. Loads its data; its own draft (if any) is offered on Home.
async function pfOpen(p,screen){
 api.prof=p.id;PF.cur=p.id;PF.gone=null;pfRemember(p);
 DB.plan=PLAN;DB.logs=[];DB.months=new Map();DB.logsLoaded=false;DB.etags={};DB.planLoaded=false;
 S.wo=null;S.draft=null;S.imp=null;S.modal=null;
 try{const d=JSON.parse(lsGet(dkey(p.id))||'null');if(d&&d.wo&&(!d.p||d.p===p.id))S.draft=d}catch(e){}
 S.screen=screen||'today';S.day=DOW[nowDate().getDay()];render();
 await api.loadAll(true);pump();
}
function pfShowPicker(){api.prof=null;PF.cur=null;S.modal=null;S.wo=null;S.screen='profiles';render()}
// The open (or remembered) profile no longer exists on the Buddy.
function pfGone(id){const p=pfById(id),sv=pfSaved();PF.gone=(p&&p.name)||(sv&&sv.id===id&&sv.name)||'That';
 if(sv&&sv.id===id)lsSet('bd_profile',null);
 try{localStorage.removeItem(dkey(id))}catch(e){}
 api.prof=null;PF.cur=null;S.wo=null;S.draft=null;S.modal=null;S.screen='profiles';
 pfFetch().catch(()=>{}).then(()=>render())}

async function pfBoot(){
 loadQ();
 // New device (Cody, 12:30): the 6-digit PIN on the Buddy's LCD first, same screen and /api/pair as before.
 if(!api.key()){S.screen='pair';render();pairPinShow();return}
 try{await pfFetch()}catch(e){if(!api.key())return;S.online=false;S.screen='profiles';PF.err=1;render();setTimeout(pfBoot,5000);return}
 PF.err=0;
 const sv=pfSaved();
 if(sv){
  const p=pfById(sv.id);
  if(!p){PF.gone=sv.name||'That';lsSet('bd_profile',null);pfShowPicker();return}   // deleted: picker + note, no fallback
  if(PF.rem){await pfOpen(p);return}
  pfShowPicker();return;   // "Remember" was unticked on this device
 }
 // A phone paired before profiles has bd_key but no bd_profile: it used the shared data, now p1 (Cody).
 const wasPaired=!lsGet('bd_profiles_seen');   // bd_key without this marker = paired before the profiles update
 lsSet('bd_profiles_seen','1');   // a device that entered the PIN after the update picks its profile instead
 if(wasPaired){const p=pfById('p1');if(p){await pfOpen(p);return}}
 pfShowPicker();
}

// ---------- views ----------
const pfRow=(p,o)=>'<button class="g pfrow'+(o&&o.sug?' pfsug':'')+(o&&o.cur?' pfcur':'')+'" data-a="'+(o&&o.cur?'pfclose':'pfpick')+'" data-v="'+esc(p.id)+'">'+pfAv(p,52)+
 '<span class="pfmain"><b class="pfname">'+esc(p.name)+(p.origin&&o&&o.tag?'<span class="pftag">Existing data</span>':'')+'</b><small>'+esc(pfSub(p,!(o&&o.sheet)||false))+'</small></span>'+
 (o&&o.cur?'<span class="pfcurl">'+ic('i-check',18)+'Current</span>':'<span class="pfgo">'+pfChev+'</span>')+'</button>';
const pfAddRow=()=>PF.list.length>=PF.max?'<div class="pfadd pffull"><span class="pfplus">'+ic('i-users',26)+'</span><span><b>'+PF.max+' profiles maximum</b><small>Delete a profile to add another</small></span></div>'
 :'<button class="pfadd" data-a="pfnew">'+(PF.sheet?'<span class="pc pfplus">':'<span class="pfplus">')+ic('i-plus',26)+'</span><span><b>Add profile</b><small>Your own workouts, history and plan</small></span></button>';
function vProfiles(){PF.sheet=0;const only=PF.list.length===1&&PF.list[0].origin&&!PF.gone;
 return '<div class="scr pfpick"><div class="pflogo">'+ic('i-users',28)+'</div><div class="cap">buddy.local</div><h1>Who’s <em>training?</em></h1>'+
 '<div class="pflead">Pick your profile.</div>'+
 (PF.gone?'<div class="pfnote amber" role="alert">'+ic('i-alert',18)+'<span><b>'+esc(PF.gone)+(PF.gone==='That'?'':'’s')+' profile was deleted.</b> Choose another profile or add a new one.</span></div>':'')+
 (PF.err?'<div class="pfnote amber" role="alert">'+ic('i-alert',18)+'<span>Can’t reach Buddy. Retrying…</span></div>':'')+
 '<div class="pflist">'+PF.list.map((p,i)=>pfRow(p,{sug:only&&i===0,tag:only&&i===0})).join('')+pfAddRow()+'</div>'+
 (only?'<div class="pfnote">'+ic('i-info',18)+'<span>Everything already saved on this Buddy is kept in <b>'+esc(PF.list[0].name)+'</b>. You can rename it from Settings.</span></div>':'')+
 '<button class="pfrem" role="checkbox" aria-checked="'+PF.rem+'" data-a="pfrem"><span class="pfbox'+(PF.rem?' on':'')+'">'+(PF.rem?ic('i-check',18):'')+'</span>Remember my choice on this device</button>'+
 '<p class="pffoot">Each profile keeps its own workouts, history, plan and My workouts.</p></div>'}
const pfChip=()=>{const p=pfCur();return p?'<button class="pfchip" data-a="pfswitch" aria-haspopup="dialog" aria-label="Profile '+esc(p.name)+'. Switch profile"><span class="pfnmx">'+esc(p.name)+'</span>'+ic('i-chev',16)+'</button>':''};
function pfSwitchSheet(){PF.sheet=1;const c=pfCur();
 return '<div class="ov mwov" data-a="pfclose"><div class="bsheet" data-a="noop"><div class="grab"></div>'+
 '<div class="shh"><div class="sp"><h2>Switch <em>profile</em></h2><div class="sub">You’re viewing '+esc(c?pfPoss(c.name):'')+' data</div></div><button class="xb" data-a="pfclose" aria-label="Close">'+ic('i-x',24)+'</button></div>'+
 '<div class="pflist pfsheet">'+PF.list.map(p=>pfRow(p,{sheet:1,cur:p.id===api.prof})).join('')+pfAddRow()+'</div>'+
 '<p class="pffoot" style="margin-top:12px">Each profile keeps its own workouts, history, plan and My workouts.</p></div></div>'}
function pfFormSheet(){const f=PF.f,nm=f.name.trim(),edit=f.mode!=='new';
 const dup=!edit?PF.list.some(p=>p.name.toLowerCase()===nm.toLowerCase()):PF.list.some(p=>p.id!==f.id&&p.name.toLowerCase()===nm.toLowerCase());
 return '<div class="ov mwov" data-a="pfclose"><div class="bsheet" data-a="noop"><div class="grab"></div>'+
 '<div class="shh"><div class="sp"><h2>'+(edit?'Edit <em>profile</em>':'New <em>profile</em>')+'</h2><div class="sub">'+(edit?'Change the name or colour':'Starts fresh with the default plan')+'</div></div><button class="xb" data-a="pfclose" aria-label="Close">'+ic('i-x',24)+'</button></div>'+
 '<div class="pfprev">'+pfAv({name:nm||'?',color:f.color},76)+'</div>'+
 '<div class="pfsws" role="radiogroup" aria-label="Colour">'+[0,1,2,3,4].map(c=>'<button class="pfsw'+(c===f.color?' on':'')+'" role="radio" aria-checked="'+(c===f.color)+'" data-a="pfcol" data-v="'+c+'" aria-label="Colour '+(c+1)+'"><i class="pfav pfc'+c+'"></i></button>').join('')+'</div>'+
 '<div class="lbl3">Profile name</div><div class="nin"><input id="pfn" data-i="pfname" maxlength="16" autocomplete="off" placeholder="Name" aria-label="Profile name" value="'+esc(f.name)+'"></div>'+
 '<div class="cnt2"><span id="pfdup">'+(dup?'Another profile already has this name':'')+'</span><span id="pfnc">'+[...f.name].length+'/16</span></div>'+
 '<button class="cta2" id="pfgo" data-a="pfsave"'+(nm?'':' disabled')+'>'+(edit?'Save':'Create profile')+'</button></div></div>'}
function pfManageSheet(){return '<div class="ov mwov" data-a="pfclose"><div class="bsheet" data-a="noop"><div class="grab"></div>'+
 '<div class="shh"><div class="sp"><h2>Manage <em>profiles</em></h2><div class="sub">Tap a profile to rename it or change its colour</div></div><button class="xb" data-a="pfclose" aria-label="Close">'+ic('i-x',24)+'</button></div>'+
 '<div class="pflist pfsheet">'+PF.list.map(p=>'<button class="pfrow" data-a="pfedit" data-v="'+esc(p.id)+'">'+pfAv(p,52)+'<span class="pfmain"><b class="pfname">'+esc(p.name)+(p.id===api.prof?'<span class="pftag">Open</span>':'')+'</b><small>'+esc(pfSub(p,true))+'</small></span><span class="pfgo">'+ic('i-pencil',18)+'</span></button>').join('')+'</div></div></div>'}
function pfDelDlg(){const c=pfCur(),n=c?c.name:'this';return '<div class="ov mwov ctr" data-a="noop"><div class="dlg" role="dialog" aria-modal="true" data-a="noop"><h2>Delete <em>'+esc(pfPoss(n))+'</em> profile?</h2>'+
 '<p>'+esc(pfPoss(n))+' workouts, history, plan and My workouts are deleted from this Buddy. Other profiles are not changed. Export a backup first if you want to keep them.</p>'+
 '<button class="b2" style="margin-top:0" data-a="pfdelexp">Export backup first</button><button class="b3" data-a="pfdelgo">Delete profile</button><button class="b2" data-a="pfclose" data-af="1">Cancel</button></div></div>'}
function pfAskDlg(){return '<div class="ov mwov ctr" data-a="noop"><div class="dlg" role="dialog" aria-modal="true" data-a="noop"><h2>Switch <em>profile?</em></h2><p>Save or discard this workout before switching? Keeping it saves it as an unfinished workout in '+esc(pfPoss(pfName()))+' profile.</p>'+
 '<button class="b1" data-a="pfswkeep">Keep workout &amp; switch</button><button class="b3" data-a="pfswdisc">Discard workout &amp; switch</button><button class="b2" data-a="pfclose" data-af="1">Cancel</button></div></div>'}
function pfModal(){const m=S.modal;if(m==='pfswitch')return pfSwitchSheet();if(m==='pfnew'||m==='pfedit')return pfFormSheet();if(m==='pfmanage')return pfManageSheet();if(m==='pfdel')return pfDelDlg();if(m==='pfswask')return pfAskDlg();return null}
function pfCard(){const p=pfCur();if(!p)return'';
 return '<div class="card pfcard"><h2>Profile</h2><div class="pfid">'+pfAv(p,48)+'<div><b>'+esc(p.name)+'</b><small>Viewing and backing up '+esc(pfPoss(p.name))+' data</small></div></div>'+
 '<div class="pfbrow"><button class="pfbp" data-a="pfswitch">'+ic('i-users',20)+'Switch profile</button><button class="pfbs" data-a="pfedit" data-v="'+esc(p.id)+'">'+ic('i-pencil',18)+'Rename</button></div>'+
 '<div style="margin-top:10px"><button class="pflnk" data-a="pfmanage">Manage profiles<small>'+PF.list.length+' profile'+(PF.list.length===1?'':'s')+'</small>'+pfChev+'</button><button class="pflnk red" data-a="pfdel">Delete this profile…</button></div></div>'}

// ---------- switching ----------
function pfAskSwitch(id){if(S.wo){PF.sw=id;S.modal='pfswask';render();return}pfSwitch(id)}
async function pfSwitch(id){const p=pfById(id);if(!p)return;
 if(S.wo){save();S.wo=null}   // kept as this profile's draft (already saved on every change)
 await pfOpen(p)}
async function pfRefresh(){try{await pfFetch()}catch(e){}render()}

Object.assign(act,{
 pfpick(v){const p=pfById(v);if(!p)return;PF.gone=null;pfOpen(p)},
 pfrem(){PF.rem=!PF.rem;lsSet('bd_remember',PF.rem?null:'0');if(!PF.rem)lsSet('bd_profile',null);else if(pfCur())pfRemember(pfCur());render()},
 pfnew(){if(PF.list.length>=PF.max){toast(PF.max+' profiles maximum');return}PF.back=S.modal==='pfswitch'?'pfswitch':null;PF.f={mode:'new',name:'',color:PF.list.length%5};S.modal='pfnew';render();setTimeout(()=>{const e=$('#pfn');if(e)e.focus()},50)},
 pfedit(v){const p=pfById(v||api.prof);if(!p)return;PF.back=S.modal==='pfmanage'?'pfmanage':null;PF.f={mode:'edit',id:p.id,name:p.name,color:p.color|0};S.modal='pfedit';render()},
 pfcol(v){PF.f.color=+v;render()},
 async pfsave(){const f=PF.f;if(!f)return;const nm=f.name.trim();if(!nm)return;
  const r=f.mode==='new'?await pfPost({op:'create',name:nm,color:f.color}):await pfPost({op:'update',id:f.id,name:nm,color:f.color});
  if(!r.ok){toast(r.j&&r.j.err==='profile_limit'?PF.max+' profiles maximum':'Could not save profile (HTTP '+r.status+')','t503',4000);return}
  PF.list=r.j.profiles||PF.list;
  if(f.mode==='new'){const ids=new Set(PF.list.map(p=>p.id));const p=PF.list.filter(x=>x.name===nm).pop();PF.f=null;if(p){if(S.wo){save();S.wo=null}await pfOpen(p)}return}
  PF.f=null;S.modal=PF.back;PF.back=null;render()},
 pfswitch(){S.modal='pfswitch';pfRefresh()},
 pfclose(){S.modal=null;PF.f=null;PF.sw=null;render()},
 pfmanage(){S.modal='pfmanage';pfRefresh()},
 pfdel(){S.modal='pfdel';render()},
 pfdelexp(){act.xfull();S.modal='pfdel';render()},
 async pfdelgo(){const id=api.prof,nm=pfName();const r=await pfPost({op:'delete',id});
  if(!r.ok&&r.status!==404){toast('Could not delete profile (HTTP '+r.status+')','t503',4000);return}
  try{localStorage.removeItem(dkey(id))}catch(e){}
  lsSet('bd_profile',null);PF.list=(r.j&&r.j.profiles)||PF.list.filter(p=>p.id!==id);
  api.prof=null;PF.cur=null;S.wo=null;S.draft=null;S.modal=null;PF.gone=null;S.screen='profiles';render();toast(pfPoss(nm)+' profile deleted')},
 pfswkeep(){const id=PF.sw;PF.sw=null;S.modal=null;pfSwitch(id)},
 pfswdisc(){const id=PF.sw;PF.sw=null;S.modal=null;try{localStorage.removeItem(dkey())}catch(e){}S.wo=null;S.draft=null;pfSwitch(id)},
});
APP.addEventListener('click',e=>{const b=e.target.closest('[data-a="pfpick"],[data-a^="pfsw"]');if(!b)return;
 if(b.dataset.a==='pfpick'&&S.modal==='pfswitch'){e.stopImmediatePropagation();pfAskSwitch(b.dataset.v)}},true);

// Auto pairing PIN: while the pairing screen is open, ask the Buddy to show the PIN on its LCD
// (GET /api/ping?pair=1, open route, response never contains the PIN). Repeated every 20 s as a keep-alive;
// the Buddy keeps it up for 60 s after the last request, at most 180 s per burst.
let pairPinTimer=null;
function pairPinShow(){
 if(pairPinTimer){clearInterval(pairPinTimer);pairPinTimer=null}
 const ping=()=>{if(S.screen!=='pair'||api.key()){clearInterval(pairPinTimer);pairPinTimer=null;return}
  fetch('/api/ping?pair=1',{cache:'no-store'}).catch(()=>{})};
 ping();pairPinTimer=setInterval(ping,20000);
}
