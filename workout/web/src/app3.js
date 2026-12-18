
// ---------- Slice 3: Reports, Historical Graphs & Full Session History ----------
const BENCH=['pullup','dip_parallel','pushup_deficit','body_row','db_bench_flat','db_incline_press','db_goblet_squat','db_rdl'];
const MNF=['January','February','March','April','May','June','July','August','September','October','November','December'];
const fin=v=>typeof v==='number'&&Number.isFinite(v);
const fmtPace=m=>{if(!fin(m)||m<=0)return'–';const s=Math.round(m*60);return Math.floor(s/60)+':'+p2(s%60)};
const sdY=(ds,yr)=>{const d=dd(ds);return d.getDate()+' '+MN[d.getMonth()]+(yr?' '+String(d.getFullYear()).slice(-2):'')};
const monOf=d=>{const x=new Date(d.getFullYear(),d.getMonth(),d.getDate());x.setDate(x.getDate()-((x.getDay()+6)%7));return x};
const addD=(d,n)=>{const x=new Date(d.getFullYear(),d.getMonth(),d.getDate());x.setDate(x.getDate()+n);return x};

function makeRange(rk){
  const nd=nowDate(),curM=monOf(nd),endD=addD(curM,6),endIso=iso(endD);
  const allDates=DB.logs.filter(l=>!l.deleted&&l.date&&/^\d{4}-\d{2}-\d{2}$/.test(l.date)).map(l=>l.date).sort();
  const firstIso=allDates[0]||iso(curM);
  let startD,mode='wk',buckets=[];
  if(rk==='4w'){startD=addD(curM,-21);mode='wk'}
  else if(rk==='12w'){startD=addD(curM,-77);mode='wk'}
  else if(rk==='6m'){startD=addD(curM,-25*7);mode='fn'}
  else{
    const fd0=monOf(dd(firstIso)),wks=Math.max(1,Math.ceil((endD-fd0)/(7*864e5)));
    if(wks<=16){startD=fd0;mode='wk'}
    else if(wks<=52){startD=fd0;mode='fn'}
    else{startD=new Date(dd(firstIso).getFullYear(),dd(firstIso).getMonth(),1);mode='mo'}
  }
  const spanYr=(endD-startD)>360*864e5;
  if(mode==='mo'){
    let y=startD.getFullYear(),m=startD.getMonth();
    const ey=endD.getFullYear(),em=endD.getMonth();
    while(y<ey||(y===ey&&m<=em)){
      const s=new Date(y,m,1),e=new Date(y,m+1,0),sI=iso(s),eI=iso(e);
      const cur=iso(nd)>=sI&&iso(nd)<=eI;
      buckets.push({s:sI,e:eI,lb:MN[m]+(spanYr?' '+String(y).slice(-2):''),rl:MNF[m]+' '+y,cur});
      m++;if(m>11){m=0;y++}
    }
  }else{
    const step=mode==='fn'?14:7;
    for(let d=new Date(startD);d<=endD;d=addD(d,step)){
      const sI=iso(d),eI=iso(addD(d,step-1)),cur=iso(nd)>=sI&&iso(nd)<=eI;
      buckets.push({s:sI,e:eI,lb:sdY(sI,spanYr),rl:(mode==='fn'?'2w ':'W/c ')+sdY(sI,spanYr),cur});
    }
  }
  const startIso=buckets.length?buckets[0].s:iso(curM);
  const weeks=Math.max(1,Math.round((dd(endIso)-dd(startIso)+864e5)/(7*864e5)));
  const label=sdY(startIso,spanYr)+' – '+sdY(iso(nd),spanYr);
  return{rk,startIso,endIso,weeks,spanYr,label,buckets};
}

function pickXIdxs(n){
  if(n<=0)return[];if(n===1)return[0];if(n<=5)return Array.from({length:n},(_,i)=>i);
  const out=[0],k=4;for(let i=1;i<k;i++)out.push(Math.round(i*(n-1)/k));out.push(n-1);
  return[...new Set(out)];
}

function chart(o){
  const cid=o.cid||'c',W=358,H=190,L=40,R=12,T=16,B=26,pw=W-L-R,ph=H-T-B;
  const pts=o.pts||[];
  const nonEmpty=o.kind==='bar'?pts.filter(p=>p.has):pts;
  if(!nonEmpty.length){
    return '<div class="empty"><span>'+esc(o.empty||'No data in this range yet')+'</span>'+(o.cta?'<button class="btn sec" data-a="'+o.cta.a+'"'+(o.cta.v?' data-v="'+esc(o.cta.v)+'"':'')+'>'+esc(o.cta.l)+'</button>':'')+'</div>';
  }
  const selMap=S.rp.sel;
  let si=selMap[cid];
  if(si==null||si<0||si>=pts.length){
    si=pts.length-1;
    for(let i=pts.length-1;i>=0;i--)if(o.kind!=='bar'||pts[i].has){si=i;break}
  }
  const curP=pts[si]||pts[pts.length-1];
  const readout='<div class="readout"><span class="rpill">'+esc(curP.rl)+' · '+esc(curP.vf)+'</span></div>';

  // Single-entry state (1 point on line chart, or 1 non-empty bar on bar chart)
  if(nonEmpty.length===1&&o.kind==='line'){
    const p=nonEmpty[0],cx=L+pw/2,cy=T+ph/2;
    let g='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+(T+ph)+'" y2="'+(T+ph)+'" stroke="rgba(255,255,255,.10)"/>';
    if(o.hl&&o.hl.length){
      const h0=o.hl[0];
      g+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+(cy+26)+'" y2="'+(cy+26)+'" stroke="#6B7280" stroke-dasharray="4 4"/><text x="'+(L+4)+'" y="'+(cy+22)+'">'+esc(h0.t)+'</text>';
    }
    g+='<circle cx="'+cx.toFixed(1)+'" cy="'+cy.toFixed(1)+'" r="6" fill="#36F2E4" stroke="#FFFFFF" stroke-width="2"/>';
    g+='<text x="'+cx.toFixed(1)+'" y="'+(cy-12).toFixed(1)+'" text-anchor="middle" style="fill:#111827;font-weight:700;font-size:12px">'+esc(p.vf)+'</text>';
    g+='<text x="'+cx.toFixed(1)+'" y="'+(H-6)+'" text-anchor="middle">'+esc(p.lb)+'</text>';
    return readout+'<svg class="ch" viewBox="0 0 '+W+' '+H+'" width="100%" role="img" aria-label="'+esc(o.a)+'">'+g+'</svg><div class="mut sm" style="text-align:center;margin-top:2px">1 entry · log another to see a trend</div>';
  }

  let g='';
  if(o.kind==='bar'){
    const vals=pts.map(p=>p.v||0);
    let hi=Math.max(...vals,1);hi=hi*1.15;
    const yi=v=>T+ph-(v/hi)*ph;
    const seen=new Set();
    for(let k=0;k<=3;k++){
      const v=hi*k/3,y=T+ph-k/3*ph,lbl=o.fmtY?o.fmtY(v):String(Math.round(v));
      g+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y.toFixed(1)+'" y2="'+y.toFixed(1)+'" stroke="rgba(255,255,255,.10)"/>';
      if(!seen.has(lbl)){seen.add(lbl);g+='<text x="'+(L-6)+'" y="'+(y+3).toFixed(1)+'" text-anchor="end">'+esc(lbl)+'</text>'}
    }
    const n=pts.length,slot=pw/Math.max(1,n),bw=Math.min(22,Math.max(4,slot-4)),hitW=Math.max(24,slot);
    pts.forEach((p,i)=>{
      const cx=L+(i+.5)*slot,x=cx-bw/2,sel=i===si;
      if(p.has&&p.v>0){
        const y=yi(p.v),bh=Math.max(3,T+ph-y);
        g+='<rect x="'+x.toFixed(1)+'" y="'+y.toFixed(1)+'" width="'+bw.toFixed(1)+'" height="'+bh.toFixed(1)+'" rx="3" fill="#36F2E4"'+(p.cur?' opacity="0.55"':'')+(sel?' stroke="#FFFFFF" stroke-width="1.5"':'')+'/>';
      }else{
        g+='<rect x="'+x.toFixed(1)+'" y="'+(T+ph-2).toFixed(1)+'" width="'+bw.toFixed(1)+'" height="2" rx="1" fill="#E5E7EB"/>';
      }
      g+='<rect x="'+(cx-hitW/2).toFixed(1)+'" y="'+T+'" width="'+hitW.toFixed(1)+'" height="'+(ph+B)+'" fill="transparent" style="cursor:pointer" data-a="chpick" data-c="'+cid+'" data-v="'+i+'"/>';
    });
    const xis=pickXIdxs(n);
    xis.forEach(i=>{
      const cx=L+(i+.5)*slot,anc=i===0?'start':i===n-1?'end':'middle';
      const tx=i===0?L:i===n-1?(W-R):cx;
      g+='<text x="'+tx.toFixed(1)+'" y="'+(H-6)+'" text-anchor="'+anc+'">'+esc(pts[i].lb)+'</text>';
    });
    return readout+'<svg class="ch" viewBox="0 0 '+W+' '+H+'" width="100%" role="img" aria-label="'+esc(o.a)+'">'+g+'</svg>'+(nonEmpty.length===1?'<div class="mut sm" style="text-align:center;margin-top:2px">1 entry · log another to see a trend</div>':'');
  }

  // Line mode (2+ points)
  const xs=pts.map(p=>p.x),x0=Math.min(...xs),x1=Math.max(...xs);
  const xi=x=>L+(x1===x0?pw/2:(x-x0)/(x1-x0)*pw);
  const vs=pts.map(p=>p.v).concat((o.hl||[]).map(h=>h.y));
  let lo=Math.min(...vs),hi=Math.max(...vs);
  if(hi-lo<1e-6){lo-=1;hi+=1}
  const pd=(hi-lo)*.15;lo-=pd;hi+=pd;
  const yi=v=>T+ph-(v-lo)/(hi-lo)*ph;
  const seen=new Set();
  for(let k=0;k<=3;k++){
    const v=lo+(hi-lo)*k/3,y=T+ph-k/3*ph;
    const lbl=o.fmtY?o.fmtY(v):((o.int||(hi-lo)>12)?String(Math.round(v)):String(+v.toFixed(1)));
    g+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y.toFixed(1)+'" y2="'+y.toFixed(1)+'" stroke="rgba(255,255,255,.10)"/>';
    if(!seen.has(lbl)){seen.add(lbl);g+='<text x="'+(L-6)+'" y="'+(y+3).toFixed(1)+'" text-anchor="end">'+esc(lbl)+'</text>'}
  }
  const xis=pickXIdxs(pts.length),lastPx=xi(pts[pts.length-1].x);
  let prevPx=-999;
  xis.forEach((idx,j)=>{
    const p=pts[idx],px=xi(p.x),isFirst=j===0,isLast=j===xis.length-1;
    if(!isFirst&&!isLast&&(px-prevPx<52||lastPx-px<52))return;
    prevPx=px;
    const anc=isFirst?'start':isLast?'end':'middle';
    g+='<text x="'+px.toFixed(1)+'" y="'+(H-6)+'" text-anchor="'+anc+'">'+esc(p.lb)+'</text>';
  });
  (o.hl||[]).forEach(h=>{
    const y=yi(h.y);
    g+='<line x1="'+L+'" x2="'+(W-R)+'" y1="'+y.toFixed(1)+'" y2="'+y.toFixed(1)+'" stroke="#6B7280" stroke-dasharray="4 4"/><text x="'+(L+4)+'" y="'+(y-4).toFixed(1)+'">'+esc(h.t)+'</text>';
  });
  g+='<polyline fill="none" stroke="#36F2E4" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" points="'+pts.map(p=>xi(p.x).toFixed(1)+','+yi(p.v).toFixed(1)).join(' ')+'"/>';
  pts.forEach((p,i)=>{
    const cx=xi(p.x),cy=yi(p.v),sel=i===si;
    g+='<circle cx="'+cx.toFixed(1)+'" cy="'+cy.toFixed(1)+'" r="'+(sel?6:4)+'" fill="#36F2E4" stroke="'+(sel?'#111827':'#36F2E4')+'" stroke-width="2"/>';
    g+='<rect x="'+(cx-14).toFixed(1)+'" y="'+T+'" width="28" height="'+(ph+B)+'" fill="transparent" style="cursor:pointer" data-a="chpick" data-c="'+cid+'" data-v="'+i+'"/>';
  });
  if(o.pr){
    const x=xi(o.pr.x),y=yi(o.pr.v)-12;
    g+='<path transform="translate('+x.toFixed(1)+' '+y.toFixed(1)+') scale(.6)" d="M0-10l3 6.5 7 .9-5.2 4.8 1.4 7L0 5.7-6.2 9.2l1.4-7L-10 -2.6l7-.9z" fill="#FFFFFF"/>';
  }
  return readout+'<svg class="ch" viewBox="0 0 '+W+' '+H+'" width="100%" role="img" aria-label="'+esc(o.a)+'">'+g+'</svg>';
}

function exMetricDefs(ex){
  const t=CAT[ex]?CAT[ex][1]:'bw';
  if(t==='rw')return[['maxw','Max weight'],['vol','Volume'],['maxr','Max reps']];
  if(t==='hold')return[['maxh','Best hold (s)'],['toth','Total hold (s)']];
  return[['maxr','Max reps'],['totr','Total reps']];
}
function exPointVal(ex,sets,m){
  const ok=(sets||[]).filter(s=>s&&s.completed!==false);
  if(!ok.length)return null;
  const t=CAT[ex]?CAT[ex][1]:'bw',hand=CAT[ex]&&CAT[ex][2]==='hand'?2:1;
  if(m==='maxw'){const a=ok.map(s=>Number(s.weight_kg)).filter(fin);return a.length?Math.max(...a):null}
  if(m==='vol'){let tot=0,any=false;ok.forEach(s=>{const r=Number(s.reps),w=Number(s.weight_kg);if(fin(r)&&fin(w)){tot+=setVol(ex,s);any=true}});return any?Math.round(tot):null}   // per-side rule (Sage §B)
  if(m==='maxr'){const a=ok.map(s=>Number(s.reps)).filter(fin);return a.length?Math.max(...a):null}
  if(m==='totr'){const a=ok.map(s=>Number(s.reps)).filter(fin);return a.length?a.reduce((x,y)=>x+y,0):null}
  if(m==='maxh'){const a=ok.map(s=>Number(s.duration_sec)).filter(fin);return a.length?Math.max(...a):null}
  if(m==='toth'){const a=ok.map(s=>Number(s.duration_sec)).filter(fin);return a.length?a.reduce((x,y)=>x+y,0):null}
  return null;
}
function fmtExVal(ex,m,v){
  if(m==='maxw')return fk(v)+' kg'+(CAT[ex]&&CAT[ex][2]==='hand'?'/hand':'');
  if(m==='vol')return nf(v)+' kg';
  if(m==='maxh'||m==='toth')return Math.round(v)+' s';
  return Math.round(v)+' reps';
}

function allPRs(){
  const map=new Map();
  sess().forEach(s=>{
    (s.ex||[]).forEach(e=>{
      if(!e||!e.ex)return;
      const t=CAT[e.ex]?CAT[e.ex][1]:'bw';
      (e.sets||[]).forEach(st=>{
        if(!st||st.completed===false)return;
        let score,valTxt;
        if(t==='rw'){
          const w=Number(st.weight_kg),r=Number(st.reps);if(!fin(w)||!fin(r))return;
          score=w*10000+r;
          valTxt=fk(w)+' kg × '+Math.round(r)+(CAT[e.ex][2]==='hand'?'/hand':'');
        }else if(t==='hold'){
          const d=Number(st.duration_sec);if(!fin(d))return;
          score=d;valTxt=Math.round(d)+' s';
        }else{
          const r=Number(st.reps);if(!fin(r))return;
          const lv=e.ex==='ab_roller'?Number(st.level):NaN;   // ladder PRs key on (level, reps) (Sage §A3)
          score=fin(lv)?lv*1000+r:r;valTxt=(fin(lv)?'L'+lv+' · ':'')+Math.round(r)+'x';
        }
        const cur=map.get(e.ex);
        if(!cur||score>cur.score)map.set(e.ex,{ex:e.ex,score,val:valTxt,date:s.date});
      });
    });
  });
  const list=[...map.values()];
  list.sort((a,b)=>{
    const ia=BENCH.indexOf(a.ex),ib=BENCH.indexOf(b.ex);
    if(ia>=0&&ib>=0)return ia-ib;
    if(ia>=0)return -1;if(ib>=0)return 1;
    return a.date>b.date?-1:a.date<b.date?1:0;
  });
  return list;
}

function vCharts(){
  const R=S.rp,rg=makeRange(R.r);
  const allS=sess(),realS=allS;   // the old seed never reaches DB.logs (isSeed)
  const allC=kind('cardio'),allB=kind('body');
  const inS=realS.filter(s=>s.date>=rg.startIso&&s.date<=rg.endIso);
  const inC=allC.filter(c=>c.date>=rg.startIso&&c.date<=rg.endIso);

  // Range pills
  let h='<div class="chips" role="group" aria-label="Time range">'+[['4w','4W'],['12w','12W'],['6m','6M'],['all','All']].map(([k,l])=>'<button class="chip" data-a="rpr" data-v="'+k+'" aria-pressed="'+(R.r===k)+'">'+l+'</button>').join('')+'</div>'+
    '<div class="mut sm" style="margin:6px 0 12px">'+esc(rg.label)+'</div>';

  // 4.1 Weekly Volume & Consistency
  const trPts=rg.buckets.map(b=>{
    const bs=inS.filter(s=>s.date>=b.s&&s.date<=b.e);
    const bc=inC.filter(c=>c.date>=b.s&&c.date<=b.e);
    if(R.tr==='sess'){
      const cnt=bs.length+bc.length;
      return{lb:b.lb,rl:b.rl,v:cnt,has:cnt>0,cur:b.cur,vf:cnt+(cnt===1?' session':' sessions')};
    }
    const vol=Math.round(bs.reduce((a,s)=>a+volume(s),0));
    return{lb:b.lb,rl:b.rl,v:vol,has:vol>0,cur:b.cur,vf:nf(vol)+' kg'};
  });
  const totSess=inS.length+inC.length,spw=(totSess/rg.weeks).toFixed(1);
  let flSum=0,flTot=0;
  inS.forEach(s=>{['warmup','cooldown'].forEach(k=>{if(s[k]&&s[k].status){flTot++;if(s[k].status==='done')flSum+=1;else if(s[k].status==='partial')flSum+=0.5}})});
  const flPct=flTot?Math.round(flSum/flTot*100)+'%':'–';
  h+='<div class="card sec"><h2>Training</h2><div class="seg" style="margin:10px 0 6px"><button data-a="rptr" data-v="vol" aria-pressed="'+(R.tr==='vol')+'">Volume (kg)</button><button data-a="rptr" data-v="sess" aria-pressed="'+(R.tr==='sess')+'">Sessions</button></div>'+
    (R.tr==='vol'?'<div class="mut sm">Weighted volume · bodyweight reps count in Sessions</div>':'')+
    chart({cid:'tr',kind:'bar',pts:trPts,empty:'No sessions in this range yet',a:'Training '+(R.tr==='vol'?'volume':'sessions')+', '+rg.rk})+
    '<div class="big" style="margin-top:10px"><div><b>'+streak()+'</b><small>streak</small></div><div><b>'+spw+'</b><small>sessions/wk</small></div><div><b>'+flPct+'</b><small>flexibility</small></div></div></div>';

  // 4.2 Per-Exercise Progression
  const loggedEx=[];
  for(let i=allS.length-1;i>=0;i--)(allS[i].ex||[]).forEach(e=>{if(e&&e.ex&&CAT[e.ex]&&loggedEx.indexOf(e.ex)<0)loggedEx.push(e.ex)});
  const exList=loggedEx.length?loggedEx:['pullup'];
  const ex=(R.ex&&exList.indexOf(R.ex)>=0)?R.ex:exList[0];
  const mDefs=exMetricDefs(ex),m=R.exm[ex]||mDefs[0][0];
  const allExPts=[];
  allS.forEach(s=>{
    const e=(s.ex||[]).find(x=>x.ex===ex);if(!e)return;
    const v=exPointVal(ex,e.sets,m);if(v==null)return;
    allExPts.push({date:s.date,x:dd(s.date).getTime(),v,lb:sdY(s.date,rg.spanYr),rl:sdY(s.date,rg.spanYr),vf:fmtExVal(ex,m,v)});
  });
  const exPts=allExPts.filter(p=>p.date>=rg.startIso&&p.date<=rg.endIso);
  const hl=[];
  // Baseline line = baseFor(ex) (all time, not just the range), the same helper as Benchmarks and the badge
  const b0=baseFor(ex),b0p=b0&&allExPts.find(p=>p.date===b0.date);
  if(b0p)hl.push({y:b0p.v,t:'baseline '+b0p.vf});
  let prPt=null;
  exPts.forEach(p=>{if(!prPt||p.v>prPt.v)prPt=p});
  h+='<div class="card sec"><h2>Exercise progression</h2><select class="in" style="margin:10px 0 8px" data-c="rpex" aria-label="Exercise">'+exList.map(k=>'<option value="'+esc(k)+'"'+(k===ex?' selected':'')+'>'+esc(CAT[k][0])+'</option>').join('')+'</select>'+
    (mDefs.length===2?'<div class="seg" style="margin-bottom:6px">'+mDefs.map(([k,l])=>'<button data-a="rpexm" data-ex="'+esc(ex)+'" data-v="'+k+'" aria-pressed="'+(m===k)+'">'+l+'</button>').join('')+'</div>':
     mDefs.length>2?'<div class="chips" style="margin-bottom:6px">'+mDefs.map(([k,l])=>'<button class="chip" data-a="rpexm" data-ex="'+esc(ex)+'" data-v="'+k+'" aria-pressed="'+(m===k)+'">'+l+'</button>').join('')+'</div>':'')+
    chart({cid:'ex',kind:'line',pts:exPts,hl,pr:prPt,int:m!=='maxw',empty:'No '+CAT[ex][0]+' entries in this range yet',a:CAT[ex][0]+' progression'+(prPt?', best '+prPt.vf:'')})+
    '<div class="row sm" style="margin-top:8px"><span class="pill">'+ic('i-star',14)+' PB '+pbTxt(ex)+'</span><span class="mut">Last '+lastTxt(ex)+'</span></div></div>';

  // 4.3 Cardio History
  let anyEst=false,totMin=0,spNum=0,spDen=0;
  inC.forEach(c=>{
    const dur=Number(c.duration_min),spd=Number(c.speed_kmh);
    if(fin(dur)&&dur>0){totMin+=dur;if(fin(spd)&&spd>0){spNum+=spd*dur;spDen+=dur}}
  });
  const cdPts=rg.buckets.map(b=>{
    const bc=inC.filter(c=>c.date>=b.s&&c.date<=b.e);
    if(!bc.length)return{lb:b.lb,rl:b.rl,v:0,has:false,cur:b.cur,vf:'0'};
    if(R.cm==='min'){
      const v=Math.round(bc.reduce((a,c)=>a+(fin(Number(c.duration_min))?Number(c.duration_min):0),0));
      return{lb:b.lb,rl:b.rl,v,has:v>0,cur:b.cur,vf:v+' min'};
    }
    if(R.cm==='dist'){
      let d=0,est=false;
      bc.forEach(c=>{
        const dk=Number(c.distance_km),sp=Number(c.speed_kmh),du=Number(c.duration_min);
        if(fin(dk)&&dk>0)d+=dk;
        else if(fin(sp)&&fin(du)&&sp>0&&du>0){d+=sp*du/60;est=true;anyEst=true}
      });
      return{lb:b.lb,rl:b.rl,v:+d.toFixed(2),has:d>0,cur:b.cur,vf:(est?'≈ ':'')+d.toFixed(1)+' km'};
    }
    // Pace: duration-weighted min/km
    let pN=0,pD=0;
    bc.forEach(c=>{
      const sp=Number(c.speed_kmh),du=Number(c.duration_min),dk=Number(c.distance_km);
      let pk=null;
      if(fin(sp)&&sp>0)pk=60/sp;else if(fin(du)&&fin(dk)&&du>0&&dk>0)pk=du/dk;
      const w=(fin(du)&&du>0)?du:1;
      if(pk!=null){pN+=pk*w;pD+=w}
    });
    const pv=pD>0?pN/pD:0;
    return{lb:b.lb,rl:b.rl,v:pv,has:pv>0,cur:b.cur,vf:fmtPace(pv)+' /km'};
  });
  h+='<div class="card sec"><h2>Cardio</h2><div class="chips" style="margin:10px 0 6px">'+[['min','Minutes'],['dist','Distance'],['pace','Pace']].map(([k,l])=>'<button class="chip" data-a="rpcm" data-v="'+k+'" aria-pressed="'+(R.cm===k)+'">'+l+'</button>').join('')+'</div>'+
    chart({cid:'cd',kind:'bar',pts:cdPts,fmtY:R.cm==='pace'?fmtPace:R.cm==='dist'?v=>v.toFixed(1):null,empty:'No cardio sessions in this range yet',cta:{a:'tab',v:'cardio',l:'Log cardio'},a:'Cardio '+R.cm+', '+rg.rk})+
    (R.cm==='dist'&&anyEst?'<div class="mut sm" style="margin-top:4px">Distance estimated from speed where not logged</div>':'')+
    (R.cm==='pace'&&inC.length?'<div class="mut sm" style="margin-top:4px">Lower pace (m:ss /km) is faster</div>':'')+
    '<div class="big" style="margin-top:10px"><div><b>'+Math.round(totMin)+'</b><small>total min</small></div><div><b>'+(spDen>0?(spNum/spDen).toFixed(1):'–')+'</b><small>avg km/h</small></div><div><b>'+inC.length+'</b><small>sessions</small></div></div></div>';

  // 4.4 Body Composition (single-series pills)
  const bDefs=[['weight_kg','Weight','kg'],['body_fat_pct','Body fat %','%'],['lean_mass_kg','Lean mass','kg'],['subcutaneous_fat_kg','Subcut. fat','kg']];
  const bmDef=bDefs.find(x=>x[0]===R.bm)||bDefs[0],bmK=bmDef[0],bmL=bmDef[1],bmU=bmDef[2];
  const inB=allB.filter(b=>b.date>=rg.startIso&&b.date<=rg.endIso&&fin(Number(b[bmK]))&&b[bmK]!==''&&b[bmK]!=null);
  const bPts=inB.map(b=>{const v=Number(b[bmK]);return{date:b.date,x:dd(b.date).getTime(),v,lb:sdY(b.date,rg.spanYr),rl:sdY(b.date,rg.spanYr),vf:fk(v)+' '+bmU}});
  let bHead='';
  if(bPts.length){
    const lastB=bPts[bPts.length-1],firstB=bPts[0],diff=+(lastB.v-firstB.v).toFixed(1);
    const dTxt=bPts.length>1?(' · '+(diff>0?'↑ +':diff<0?'↓ −':'')+(diff===0?'no change':Math.abs(diff)+' '+bmU)+' since '+sdY(firstB.date,rg.spanYr)):'';
    bHead='<div style="margin:6px 0 2px"><b style="font-size:22px">'+esc(lastB.vf)+'</b><span class="mut sm">'+esc(dTxt)+'</span></div>';
  }
  const lb=allB[allB.length-1];
  const fmtF=(v,u)=>(v!=null&&v!==''&&fin(Number(v)))?esc(fk(Number(v)))+(u?' '+u:''):'–';
  h+='<div class="card sec"><div class="row"><h2 class="sp">Body composition</h2><button class="pill" data-a="bodyopen" style="height:48px;min-height:48px">'+ic('i-plus',16)+'Log</button></div>'+
    '<div class="chips" style="margin:10px 0 6px">'+bDefs.map(([k,l])=>'<button class="chip" data-a="rpbm" data-v="'+k+'" aria-pressed="'+(bmK===k)+'">'+l+'</button>').join('')+'</div>'+
    bHead+chart({cid:'bd',kind:'line',pts:bPts,empty:'No '+bmL.toLowerCase()+' logged yet',cta:{a:'bodyopen',l:'Log check-in'},a:bmL+' trend'})+
    (lb?'<div class="g2" style="margin-top:12px">'+[['Weight',fmtF(lb.weight_kg,'kg')],['Body fat',fmtF(lb.body_fat_pct,'%')],['Lean mass',fmtF(lb.lean_mass_kg,'kg')],['Subcut. fat',fmtF(lb.subcutaneous_fat_kg,'kg')],['Visceral',fmtF(lb.visceral_fat,'')]].map(x=>'<div class="big"><div><b>'+x[1]+'</b><small>'+x[0]+'</small></div></div>').join('')+'</div>':'')+'</div>';

  // 4.5 Personal Records (all-time)
  const prs=allPRs(),shownPrs=R.prAll?prs:prs.slice(0,6);
  h+='<div class="card sec"><h2>Personal records</h2>'+(prs.length?
    shownPrs.map(p=>'<div class="ex">'+tile(CAT[p.ex]?CAT[p.ex][4]:'i-bolt',40)+'<div class="sp"><b>'+esc(CAT[p.ex]?CAT[p.ex][0]:p.ex)+'</b></div><div style="text-align:right"><b>'+esc(p.val)+'</b><small class="mut" style="display:block;font-size:12px">'+esc(sd(p.date))+'</small></div></div>').join('')+
    (prs.length>6?'<button class="btn sec sm2" style="margin-top:10px" data-a="rppr">'+(R.prAll?'Show less':'Show all ('+prs.length+')')+'</button>':'')
    :'<p class="mut sm" style="margin-top:8px">No records yet. Finish a workout to set your first.</p>')+'</div>';

  // Ready to bump + Benchmarks (kept at bottom of Charts)
  h+=readyCard();
  h+='<h2 style="margin:20px 0 10px">Benchmarks</h2><div class="g2">'+BENCH.map(b=>{
    const l=lastFor(b),bs=best(b),b0=baseFor(b),t2=CAT[b][1];let big,d='',bt='';
    const br=b0?b0.sets.map(s=>Number(s.reps)).filter(Number.isFinite):[];   // baseline = earliest real session
    if(t2==='rw'){big=bs?esc(fk(bs.w))+' kg × '+esc(bs.v):'–';const w0=b0?Math.max(0,...b0.sets.map(s=>Number(s.weight_kg)||0)):0;if(b0&&br.length)bt=fk(w0)+' kg × '+Math.max(...br)}
    else{big=l?l.sets.map(s=>esc(s.reps)).join('·'):'–';if(br.length){bt=br.join('·');if(bs)d='+'+(bs.v-Math.max(...br))+' vs baseline'}}
    return '<div class="card bm">'+tile(CAT[b][4],40)+'<b>'+big+'</b><small>'+CAT[b][0]+'</small>'+(bt?'<small>baseline '+esc(bt)+'</small>':'')+(d?'<span class="d">'+d+'</span>':'')+'</div>';
  }).join('')+'</div>';
  return h;
}

function histHeadline(it){
  if(it.t==='session'){
    const vol=Math.round(volume(it)),dur=Number(it.duration_min);
    let left='';
    if(vol>0)left=nf(vol)+' kg';
    else{
      let reps=0;
      (it.ex||[]).forEach(e=>(e.sets||[]).forEach(s=>{if(fin(Number(s.reps)))reps+=Number(s.reps)}));
      if(reps>0)left=reps+' reps';
    }
    const right=fin(dur)&&dur>0?Math.round(dur)+' min':'';
    return[left,right].filter(Boolean).join(' · ')||'Logged';
  }
  if(it.t==='cardio'){
    const dur=Number(it.duration_min),dk=Number(it.distance_km),sp=Number(it.speed_kmh);
    const p1=fin(dur)&&dur>0?Math.round(dur)+' min':'';
    const p2=fin(dk)&&dk>0?dk.toFixed(1)+' km':(fin(sp)&&sp>0?fk(sp)+' km/h':'');
    return[p1,p2].filter(Boolean).join(' · ')||'Cardio';
  }
  const wt=Number(it.weight_kg),bf=Number(it.body_fat_pct);
  const p1=fin(wt)?fk(wt)+' kg':'';
  const p2=fin(bf)?fk(bf)+' % BF':'';
  return[p1,p2].filter(Boolean).join(' · ')||'Check-in';
}

function histDetail(it,hiEx){
  if(it.t==='session'){
    let h=(it.ex||[]).map(e=>{
      const c=CAT[e.ex],nm=c?c[0]:e.ex,ico=c?c[4]:'i-bolt',t=c?c[1]:'bw',sets=e.sets||[];
      const v=sets.map(s=>(t==='hold'?(fin(Number(s.duration_sec))?Math.round(Number(s.duration_sec))+'s':'–'):(lrTxt(s)||(fin(Number(s.reps))?Math.round(Number(s.reps))+'x':'–')))+(s&&s.clean===false?' form broke':'')).join(sets.some(lrTxt)?', ':' ');
      const tot=sets.reduce((a,s)=>a+(t==='hold'?(fin(Number(s.duration_sec))?Number(s.duration_sec):0):(fin(Number(s.reps))?Number(s.reps):0)),0);
      const w0=sets[0]&&fin(Number(sets[0].weight_kg))&&Number(sets[0].weight_kg)>0?fk(Number(sets[0].weight_kg))+' kg · ':'';
      return '<div class="ex'+(hiEx&&e.ex===hiEx?' hi':'')+'">'+tile(ico,36)+'<div class="sp"><b>'+esc(nm)+'</b><span class="sets">'+esc(w0)+esc(v)+'</span></div><div class="tot">'+Math.round(tot)+(t==='hold'?'s':'x')+'</div></div>';
    }).join('');
    const pills=[];
    if(fin(Number(it.duration_min))&&Number(it.duration_min)>0)pills.push(Math.round(Number(it.duration_min))+' min');
    if(fin(Number(it.effort_rpe)))pills.push('RPE '+Math.round(Number(it.effort_rpe)));
    if(fin(Number(it.energy)))pills.push('Energy '+Math.round(Number(it.energy)));
    if(it.warmup&&it.warmup.status)pills.push('Warm-up: '+it.warmup.status);
    if(it.cooldown&&it.cooldown.status)pills.push('Cool-down: '+it.cooldown.status);
    if(pills.length)h+='<div class="row" style="flex-wrap:wrap;gap:6px;margin-top:8px">'+pills.map(p=>'<span class="pill">'+esc(p)+'</span>').join('')+'</div>';
    const fx=[];
    ['warmup','cooldown'].forEach(k=>{if(it[k]&&Array.isArray(it[k].items))it[k].items.forEach(id=>fx.push(id))});
    if(fx.length)h+='<div class="mut sm" style="margin-top:8px">Flexibility:</div>'+fx.map(fxRow).join('');   // name + the item's cue, same text as Today and the item page; an unknown (old) id shows as it is
    if(it.notes&&String(it.notes).trim())h+='<div class="hnote">'+esc(it.notes)+'</div>';
    return h;
  }
  if(it.t==='cardio'){
    const dur=Number(it.duration_min),sp=Number(it.speed_kmh),inc=Number(it.incline_pct),dk=Number(it.distance_km);
    let distTxt='–';
    if(fin(dk)&&dk>0)distTxt=dk.toFixed(1)+' km';
    else if(fin(sp)&&fin(dur)&&sp>0&&dur>0)distTxt='≈ '+(sp*dur/60).toFixed(1)+' km';
    let paceTxt='–';
    if(fin(sp)&&sp>0)paceTxt=fmtPace(60/sp)+' /km';
    else if(fin(dur)&&fin(dk)&&dur>0&&dk>0)paceTxt=fmtPace(dur/dk)+' /km';
    const cells=[['Mode',CM[it.mode]||it.mode||'Cardio'],['Duration',fin(dur)?Math.round(dur)+' min':'–'],['Speed',fin(sp)?fk(sp)+' km/h':'–'],['Incline',fin(inc)?fk(inc)+' %':'–'],['Distance',distTxt],['Pace',paceTxt]];
    return '<div class="g2" style="margin-top:4px">'+cells.map(c=>'<div class="big"><div><b>'+esc(c[1])+'</b><small>'+c[0]+'</small></div></div>').join('')+'</div>';
  }
  const fmtF=(v,u)=>(v!=null&&v!==''&&fin(Number(v)))?fk(Number(v))+(u?' '+u:''):'–';
  const cells=[['Weight',fmtF(it.weight_kg,'kg')],['Body fat',fmtF(it.body_fat_pct,'%')],['Lean mass',fmtF(it.lean_mass_kg,'kg')],['Subcut. fat',fmtF(it.subcutaneous_fat_kg,'kg')],['Visceral',fmtF(it.visceral_fat,'')]];
  return '<div class="g2" style="margin-top:4px">'+cells.map(c=>'<div class="big"><div><b>'+esc(c[1])+'</b><small>'+c[0]+'</small></div></div>').join('')+'</div>';
}

// One warm-up / cool-down line: "<name> · <cue>" (Today and History share it; the cue is Finn's text from GX)
const fxRow=id=>'<div class="mut sm fxr"><b>'+esc(FX[id]?FX[id][0]:id)+'</b>'+(GX[id]&&GX[id].cue?' · '+esc(GX[id].cue):'')+'</div>';
// History row by its key (t:id), for the delete menu
const histItem=k=>[...sess(),...kind('cardio')].find(x=>x.t+':'+x.id===k);
function vHistory(){
  const R=S.rp,fl=R.fl;
  const all=[...sess(),...kind('cardio'),...kind('body')].sort((a,b)=>a.date>b.date?-1:a.date<b.date?1:String(a.id)>String(b.id)?-1:1);
  const allEx=[...new Set(sess().flatMap(s=>(s.ex||[]).map(e=>e.ex)))].filter(Boolean);
  let rows=all;
  if(fl.t!=='all')rows=rows.filter(x=>x.t===fl.t);
  if((fl.t==='all'||fl.t==='session')&&fl.ex)rows=rows.filter(x=>x.t==='session'&&(x.ex||[]).some(e=>e.ex===fl.ex));

  const _ss=sess(),_wk=Math.max(1,(Math.max(..._ss.map(s=>+dd(s.date)),+nowDate())-Math.min(..._ss.map(s=>+dd(s.date)),+nowDate()))/6048e5),_spw=_ss.length?(_ss.length/_wk).toFixed(1):'0',_fl=_ss.length?Math.round(_ss.filter(s=>s.warmup&&s.warmup.status==='done').length/_ss.length*100)+'%':'—';
  let h='<div class="k3" style="margin:0 0 12px"><div class="g k"><span class="ki">'+ic('i-bolt',16)+'</span><b>'+streak()+'</b><small>day streak</small></div><div class="g k"><span class="ki">'+ic('i-chart',16)+'</span><b>'+_spw+'</b><small>sessions / wk</small></div><div class="g k"><span class="ki">'+ic('i-redo',16)+'</span><b>'+_fl+'</b><small>flexibility</small></div></div><div class="chips" role="group" aria-label="Filter by type">'+[['all','All'],['session','Strength'],['cardio','Cardio'],['body','Body']].map(([k,l])=>'<button class="chip" data-a="rpft" data-v="'+k+'" aria-pressed="'+(fl.t===k)+'">'+l+'</button>').join('')+'</div>';
  const hint=fl.t!=='body'&&all.some(x=>x.t!=='body')?'<div class="mut sm hhint">Hold a workout to delete it</div>':'';   // long-press hint
  if(fl.t==='all'||fl.t==='session'){
    h+='<select class="in" style="margin-top:10px" data-c="rpfex" aria-label="Filter by exercise"><option value="">All exercises</option>'+allEx.map(k=>'<option value="'+esc(k)+'"'+(fl.ex===k?' selected':'')+'>'+esc(CAT[k]?CAT[k][0]:k)+'</option>').join('')+'</select>';
  }
  if(!rows.length){
    const msg=!all.length?'No history yet':(fl.ex?'Nothing matches':'No '+(fl.t==='session'?'strength':fl.t)+' sessions yet');
    return h+'<div class="empty"><span>'+esc(msg)+'</span>'+((fl.t!=='all'||fl.ex)?'<button class="btn sec" data-a="rpclear">Clear filters</button>':'')+'</div>';
  }
  h+=hint;   // below the filters, above the rows
  const shown=rows.slice(0,R.n);
  let lastM='';   // Baseline badge: see isBaseSess (baseFor)
  shown.forEach(it=>{
    const mKey=(it.date||'').slice(0,7);
    if(mKey!==lastM){
      lastM=mKey;
      const d=dd(it.date);
      h+='<div class="cap mhdr">'+esc(MNF[d.getMonth()]+' '+d.getFullYear())+'</div>';
    }
    const key=it.t+':'+it.id,open=!!R.open[key];
    const isBase=isBaseSess(it);
    const ico=it.t==='session'?(it.ex&&it.ex[0]&&CAT[it.ex[0].ex]?CAT[it.ex[0].ex][4]:'i-bolt'):it.t==='cardio'?(it.mode==='intervals'?'ex-treadmill-run':'ex-treadmill'):'i-chart';
    const title=it.t==='session'?(SN[it.session]||it.session||'Workout'):it.t==='cardio'?(CM[it.mode]||it.mode||'Cardio'):'Body check-in';
    const sub=fd(it.date)+' · '+(it.t==='session'?'Strength':it.t==='cardio'?'Cardio':'Body');
    h+='<div class="hrow"><button class="hbtn" data-a="rphopen" data-v="'+esc(key)+'"'+(it.t!=='body'?' data-lp="'+esc(key)+'"':'')+' aria-expanded="'+open+'">'+tile(ico,32)+
      '<div class="sp" style="min-width:0"><div class="row" style="gap:8px;justify-content:space-between"><b style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">'+esc(title)+'</b><b style="font-size:13px;white-space:nowrap;flex:none">'+esc(histHeadline(it))+'</b></div><div class="row" style="gap:6px;margin-top:2px"><span class="mut sm">'+esc(sub)+'</span>'+(isBase?'<span class="badge" style="height:20px;font-size:11px;padding:0 6px">Baseline</span>':'')+'</div></div>'+
      '<span class="chev">'+ic('i-chev',18)+'</span></button>'+
      '<div class="hdetw'+(open?' open':'')+'"><div>'+(open?'<div class="hdet">'+histDetail(it,fl.ex)+'</div>':'')+'</div></div>'+'</div>';
  });
  if(rows.length>R.n){
    h+='<button class="btn sec" style="margin-top:8px" data-a="rpmore">Load more ('+(rows.length-R.n)+' left)</button>';
  }
  return h;
}

function vProgress(){
  const R=S.rp;
  return '<div class="scr rp">'+hdr('Reports','Your history',conn())+
    '<div class="rsticky"><div class="seg" role="tablist" aria-label="Reports view"><button data-a="rpv" data-v="charts" aria-pressed="'+(R.v==='charts')+'">Charts</button><button data-a="rpv" data-v="history" aria-pressed="'+(R.v==='history')+'">History</button></div></div>'+
    (R.v==='charts'?vCharts():vHistory())+'</div>'+tabs();
}

function initCd(){if(S.cd)return;const c=((planFor(iso(nowDate())).days[S.day]||{}).cardio)||PLAN.days.wed.cardio;S.cd={mode:CM[c.mode]?c.mode:'zone2_walk',duration_min:c.duration_min,speed_kmh:mid(c.speed_kmh),incline_pct:mid(c.incline_pct),distance_km:''}}
const CM={zone2_walk:'Zone 2 walk',intervals:'Intervals',easy_walk:'Easy walk'};
function vCardio(){initCd();const c=S.cd,f=(k,l,u,st)=>'<div class="fld"><label for="cf-'+k+'">'+l+'</label><button data-a="cstep" data-f="'+k+'" data-v="-'+st+'" aria-label="Decrease '+l+'">'+ic('i-minus',22)+'</button><input class="in" id="cf-'+k+'" data-i="cd" data-f="'+k+'" inputmode="decimal" value="'+esc(c[k])+'"><button data-a="cstep" data-f="'+k+'" data-v="'+st+'" aria-label="Increase '+l+'">'+ic('i-plus',22)+'</button><small>'+u+'</small></div>';
 const hist=kind('cardio').slice(-5).reverse();
 return '<div class="scr">'+hdr('Cardio',fd(iso(nowDate())),conn())+'<div class="card"><div class="seg" role="group" aria-label="Mode">'+Object.keys(CM).map(k=>'<button data-a="cmode" data-v="'+k+'" aria-pressed="'+(c.mode===k)+'">'+CM[k]+'</button>').join('')+'</div>'+
 (c.mode==='intervals'?'<p class="mut sm" style="margin-top:10px">5 min warm-up · 10 × (1 min jog / 1 min walk) · 5 min cool-down. Speed = jog speed.</p>':'')+f('duration_min','Duration','min',5)+f('speed_kmh','Speed','km/h',.1)+f('incline_pct','Incline','%',1)+
 '<div class="fld"><label for="cf-d">Distance <span class="mut sm">(optional)</span></label><input class="in" id="cf-d" data-i="cd" data-f="distance_km" inputmode="decimal" placeholder="≈ '+(c.speed_kmh*c.duration_min/60).toFixed(1)+'" value="'+esc(c.distance_km)+'"><small>km</small></div><button class="btn" style="margin-top:20px" data-a="csave">Save cardio</button></div>'+
 '<div class="card sec"><h2>Recent</h2>'+hist.map(x=>'<div class="ex">'+tile(x.mode==='intervals'?'ex-treadmill-run':'ex-treadmill')+'<div class="sp"><b>'+esc(CM[x.mode]||x.mode||'Cardio')+'</b><small>'+esc(fd(x.date))+' · '+esc(x.duration_min)+' min</small></div><div style="text-align:right"><b>'+(x.distance_km!=null?esc(x.distance_km)+' km':'')+'</b><small class="mut" style="display:block;font-size:12px">'+esc(x.speed_kmh)+' km/h · '+esc(x.incline_pct)+'%</small></div></div>').join('')+'</div></div>'+tabs()}
const monthLogs=()=>{const o={};DB.logs.forEach(l=>{const m=(l.date||'').slice(0,7);(o[m]=o[m]||[]).push(JSON.stringify(l))});return Object.fromEntries(Object.entries(o).sort().map(([k,v])=>[k,v.join('\n')+(v.length?'\n':'')]))};   // M1: months end in \n
const backup=(planOnly)=>JSON.stringify({schema:1,exported_at:nowDate().toISOString(),plan:DB.plan,meta:DB.meta,logs:planOnly?{}:monthLogs()});
function dl(n,t,ty){const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:ty||'application/json'}));a.download=n;document.body.appendChild(a);a.click();setTimeout(()=>{URL.revokeObjectURL(a.href);a.remove()},800);S.lastBackup=n}
const csvCell=v=>{const s=String(v??'');return /[,"\r\n]/.test(s)?'"'+s.replace(/"/g,'""')+'"':s};
const csv=rows=>rows.map(r=>r.map(csvCell).join(',')).join('\r\n');
function vBackup(){const used=JSON.stringify(DB.logs).length+JSON.stringify(PLAN).length,tot=6291456,pc=used/tot*100,im=S.imp;
 return '<div class="scr">'+hdr('Backup','Data & device',conn())+'<div class="card"><div class="row"><h2 class="sp">LittleFS storage</h2><span class="pill '+(pc>=80?'bad':'ok')+'">'+(pc<1?'<1':Math.round(pc))+'%</span></div><div class="meter" role="progressbar" aria-valuenow="'+Math.round(pc)+'" aria-valuemin="0" aria-valuemax="100" aria-label="Storage used"><i style="width:'+Math.max(1,pc)+'%"></i></div><div class="sm mut">'+Math.round(used/1024)+' KB of 6,144 KB used · warns at 80 %</div></div>'+
 '<div class="card sec"><h2>Export</h2><p class="mut sm" style="margin:2px 0 12px">Built in your browser from the Buddy logs. '+(S.lastBackup?'Last: '+esc(S.lastBackup):'No backup downloaded yet.')+'</p><button class="btn" data-a="xfull">'+ic('i-backup',22)+'Export all (JSON)</button><div class="g2" style="margin-top:10px"><button class="btn sec sm2" data-a="xplan">Plan only</button><button class="btn sec sm2" data-a="xcsv">CSV · sessions</button></div><button class="btn sec sm2" style="margin-top:10px" data-a="xbody">CSV · body stats</button></div>'+
 '<div class="card sec"><h2>Import</h2><p class="mut sm" style="margin:2px 0 12px">Choose a <b>buddy-backup-….json</b> file. Nothing changes until you confirm.</p><label class="btn out sm2" style="cursor:pointer">'+ic('i-up',22)+'Choose backup file<input type="file" accept="application/json,.json" data-c="impfile" class="sr"></label>'+
 (im?'<div style="margin-top:14px;background:var(--soft);border-radius:16px;padding:12px"><b>'+esc(im.name)+'</b><div class="sm mut">'+(im.n?im.n+' sessions · '+sd(im.from)+' → '+sd(im.to):'Plan only')+' · plan '+esc(im.pv)+(im.cyc?' · '+im.cyc+'-week cycle':'')+(im.nov?' · '+im.nov+' overrides':'')+'</div><div class="seg" style="margin-top:10px"><button data-a="impmode" data-v="merge" aria-pressed="'+(im.mode==='merge')+'">Merge (default)</button><button data-a="impmode" data-v="replace" aria-pressed="'+(im.mode==='replace')+'">Replace all</button></div><button class="btn'+(im.mode==='replace'?' red':'')+'" style="margin-top:12px" data-a="impgo">'+(im.mode==='replace'?'Replace everything…':'Import and merge')+'</button></div>':'')+'</div>'+
 '<div class="card sec"><h2>Device</h2><div class="fld"><label>Paired phone</label><span class="pill ok">'+(S.paired?'Key stored':'Unpaired')+'</span><button class="chip" data-a="repair" style="height:44px">Re-pair</button></div><div class="fld"><label>Alert sound at 0 s</label><button class="chip" data-a="mute" aria-pressed="'+!S.mute+'" style="height:44px;min-width:64px">'+(S.mute?'Muted':'On')+'</button></div>'+(S.status?'<p class="sm mut" style="margin-top:10px">Firmware '+esc(S.status.fw||'—')+' · Wi-Fi '+esc(S.status.rssi)+' dBm · Storage '+Math.round((S.status.fs.used/S.status.fs.total)*100)+'% used</p>':'')+'</div>'+otaCard()+'</div>'+tabs()}
// Slice 4: "Buddy screen" settings (stored on the Buddy, GET/PUT /api/buddy)
function bdCard(){const b=S.bd,on=!!(b&&S.online),row=(k,t,d)=>'<button class="tg" data-a="bdtg" data-v="'+k+'" role="switch" aria-checked="'+!!(b&&b[k])+'"'+(on?'':' disabled')+'><span class="sp"><b>'+t+'</b><small class="mut">'+d+'</small></span><span class="sw"><i></i></span></button>';
 return '<div class="card sec" id="bdcard"><h2>Buddy screen</h2>'+(on?'':'<p class="mut sm" style="margin:2px 0 4px">Connect to Buddy to change</p>')+row('rest','Rest countdown on Buddy','Show rest timer on the Buddy screen')+row('cheer','Cheer animations','Happy eyes after a set, stars on a PR')+row('nudge','Workout reminder 4–7 pm','Gentle nudge if nothing is logged yet')+
 (b&&b.nudge?'<button class="btn sec sm2" data-a="bdtg" data-v="quiet_today" aria-pressed="'+!!b.quiet_today+'"'+(on?'':' disabled')+' style="margin-top:6px">'+(b.quiet_today?'Skipping today · undo':'Skip today')+'</button>':'')+'</div>'}
function modal(){const m=S.modal,w=S.wo;if(!m)return'';
 if(m==='week'){const wk=planFor(dstr(monN(dnum(iso(nowDate())))+7*S.wkn)),ks=['mon','tue','wed','thu','fri','sat','sun'],same=ks.every(k=>!wk.diff[k].length);   // Wren §3.3 read-only preview
  return sheet('<div class="row"><h2 class="sp" id="wkt">'+esc(wkTxt(wk))+'</h2><button class="xb" data-a="mkeep" aria-label="Close">'+ic('i-x',24)+'</button></div><div class="seg" role="tablist" style="margin:10px 0" aria-label="Week">'+['This week','Next week'].map((l,i)=>'<button role="tab" data-a="wkn" data-v="'+i+'" aria-selected="'+(S.wkn===i)+'" aria-pressed="'+(S.wkn===i)+'">'+l+'</button>').join('')+'</div>'+
  (same?'<p class="mut">Same as base plan</p>':'')+'<div class="wkl">'+ks.map(k=>{const d=wk.days[k]||{},df=wk.diff[k];return '<div class="wkd"><b>'+DN[DOW.indexOf(k)]+'</b><div class="sp"><div>'+esc(SN[d.session]||d.session||'Rest')+'</div>'+(df.length?df.map(x=>'<div class="sm">'+esc(x.t)+' <span class="tag">Changed</span></div>').join(''):'<div class="sm mut">Same as base</div>')+'</div></div>'}).join('')+'</div><p class="mut sm" style="margin-top:12px">Plan changes come from an imported plan file (Backup).</p>')}
 if(m==='quit')return sheet('<h2>Leave workout?</h2><p>Your sets so far are kept on this phone until you save or discard.</p>'+'<button class="btn" data-a="mkeep">Keep going</button>'+(S.screen!=='result'?'<button class="btn sec" data-a="mend">End now &amp; see result</button>':'<button class="btn sec" data-a="mkeep">Back to result</button>')+'<button class="btn red" data-a="mdiscard">Discard workout</button>');
 if(m==='hmenu'||m==='hdel'){const it=histItem(S.hk);if(!it)return'';   // history long-press menu, then the confirm (Cancel focused)
  const nm=esc(it.t==='session'?snm(it.session)||'Workout':CM[it.mode]||it.mode||'Cardio')+' · '+esc(fd(it.date));
  return m==='hmenu'?sheet('<h2>'+nm+'</h2><p>Strength and cardio workouts can be removed from your history.</p><button class="btn red" data-a="hdelask">Delete workout</button><button class="btn sec" data-a="mkeep">Cancel</button>')
   :sheet('<h2 id="hdt">Delete this workout?</h2><p>'+nm+'. '+(it.t==='session'&&kind('cardio').some(c=>c.id===it.id)?'Its cardio entry is deleted too. ':'')+'This can\'t be undone.</p><button class="btn" data-a="mkeep" data-af="1">Cancel</button><button class="btn red" data-a="hdelgo">Delete workout</button>')}
 if(m==='replace')return sheet('<h2>Replace everything?</h2><p>All logs and the plan on the Buddy will be overwritten by the file. A backup of the current data downloads first.</p><button class="btn red" data-a="impreplace">Download backup &amp; replace</button><button class="btn sec" data-a="mkeep">Cancel</button>');
 if(m==='body'){const b=kind('body').pop()||{},fl=[['weight_kg','Weight','kg'],['body_fat_pct','Body fat','%'],['subcutaneous_fat_kg','Subcut. fat','kg'],['lean_mass_kg','Lean mass','kg'],['visceral_fat','Visceral','']];return sheet('<h2>Log body stats</h2>'+fl.map(f=>'<div class="fld"><label for="b-'+f[0]+'">'+f[1]+'</label><input class="in" id="b-'+f[0]+'" inputmode="decimal" value="'+esc(b[f[0]]??'')+'"><small>'+f[2]+'</small></div>').join('')+'<button class="btn" style="margin-top:18px" data-a="bsave">Save</button><button class="btn sec" data-a="mkeep">Cancel</button>')}return''}

function readyCard(){const seen={},l=[];Object.values(planFor(iso(nowDate())).days).forEach(d=>(d.exercises||[]).forEach(e=>{if(seen[e.ex])return;seen[e.ex]=1;const b=bump(e);if(b)l.push([e,b])}));
 const more=l.length>4?l.length-4:0;return '<div class="card sec"><h2>Ready to bump</h2>'+(l.length?l.slice(0,4).map(x=>'<div class="ex">'+tile(CAT[x[0].ex][4])+'<div class="sp"><b>'+CAT[x[0].ex][0]+'</b><small>Last '+lastTxt(x[0].ex)+'</small></div><span class="badge" style="background:#E8F6FD;color:#0B6E9E">'+x[1].replace('Ready to bump ','').replace('Ready: ','')+'</span></div>').join('')+(more?'<p class="mut sm" style="margin-top:8px">+'+more+' more ready</p>':''):'<p class="mut sm">Nothing yet. Hit the top of the range on every set to unlock a bump.</p>')+'</div>'}
function vPair(){const P=S.pair,locked=P.lock>clk(),st=(n,t,s)=>'<div class="row" style="align-items:flex-start;margin-top:14px"><span class="tile" style="--s:32px;border-radius:16px;font-weight:800">'+n+'</span><div class="sp"><b>'+t+'</b><div class="mut sm">'+s+'</div></div></div>';
 return '<div class="scr">'+tile('ex-treadmill',0).slice(0,0)+'<div class="cap">First time on this phone</div><h1 style="margin:4px 0 6px">Pair with your Buddy</h1><div class="mut">One minute, once per phone.</div>'+
 st(1,'Join Wi-Fi “Buddy-Setup”','First setup only. The password is on the Buddy screen.')+st(2,'Open buddy.local','If it will not load, type the IP address shown on the Buddy, e.g. 192.168.1.42.')+st(3,'Enter the 6-digit PIN','Shown on the Buddy screen.')+
 '<input class="in pin" id="pin" data-i="pin" inputmode="numeric" pattern="[0-9]*" maxlength="6" autocomplete="one-time-code" placeholder="••••••" aria-label="6-digit PIN" value="'+esc(P.pin)+'"'+(locked?' disabled':'')+'><div class="pe" role="alert" id="pe">'+esc(locked?'Too many tries. Wait 60 s and try again.':P.err)+'</div>'+
 '<button class="btn" id="pairgo" data-a="pairgo"'+(P.pin.length<6||locked?' disabled':'')+'>Pair</button><p class="mut sm" style="margin-top:14px;text-align:center">Hold the Buddy button for 3 s to show the PIN again.</p></div>'}
