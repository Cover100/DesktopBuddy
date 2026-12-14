// ---------- Slice 7: firmware update (ota.md §7) ----------
// sha256(Uint8Array) -> hex. Small FIPS 180-4 implementation (no crypto.subtle on http://buddy.local).
function sha256(d){const K=[],H=[],w=new Int32Array(64);let n=2,c=0;const fr=x=>(x-Math.floor(x))*4294967296|0;
 while(c<64){let p=1;for(let i=2;i*i<=n;i++)if(n%i===0){p=0;break}if(p){if(c<8)H[c]=fr(Math.pow(n,1/2));K[c++]=fr(Math.pow(n,1/3))}n++}
 const L=d.length,bl=((L+9+63)>>6)<<6,m=new Uint8Array(bl);m.set(d);m[L]=0x80;const dv=new DataView(m.buffer);dv.setUint32(bl-4,L*8>>>0);dv.setUint32(bl-8,Math.floor(L/536870912));
 const h=H.slice(),r=(x,k)=>x>>>k|x<<(32-k);
 for(let o=0;o<bl;o+=64){for(let i=0;i<16;i++)w[i]=dv.getInt32(o+i*4);
  for(let i=16;i<64;i++){const a=w[i-15],b=w[i-2];w[i]=(r(a,7)^r(a,18)^a>>>3)+w[i-16]+(r(b,17)^r(b,19)^b>>>10)+w[i-7]|0}
  let[a,b,e,f,g,k,l,q]=h;   // a,b,c,d,e,f,g,h
  for(let i=0;i<64;i++){const t1=q+(r(g,6)^r(g,11)^r(g,25))+(g&k^~g&l)+K[i]+w[i]|0,t2=(r(a,2)^r(a,13)^r(a,22))+(a&b^a&e^b&e)|0;q=l;l=k;k=g;g=f+t1|0;f=e;e=b;b=a;a=t1+t2|0}
  h[0]=h[0]+a|0;h[1]=h[1]+b|0;h[2]=h[2]+e|0;h[3]=h[3]+f|0;h[4]=h[4]+g|0;h[5]=h[5]+k|0;h[6]=h[6]+l|0;h[7]=h[7]+q|0}
 return h.map(x=>(x>>>0).toString(16).padStart(8,'0')).join('')}
const OTA_TAG='DBUDDY-IMG:buddy_workout:v1',OTA_MAX=3145728;
// Same header checks as the firmware (buddy_ota_core.h), so a wrong file is caught before arming.
function otaCheck(b){if(b.length<65536)return'File too small for a Buddy firmware';if(b.length>OTA_MAX)return'File too big for the update slot';
 if(b[0]!==0xE9)return'Not an app image (pick buddy_workout.ino.bin, not merged/bootloader)';if((b[12]|b[13]<<8)!==9)return'Built for a different chip';
 if((b[32]|b[33]<<8|b[34]<<16|b[35]<<24)>>>0!==0xABCD5432)return'Not an app image';
 const t=[...OTA_TAG].map(c=>c.charCodeAt(0));for(let i=b.indexOf(t[0]);i>=0;i=b.indexOf(t[0],i+1)){let k=1;while(k<t.length&&b[i+k]===t[k])k++;if(k===t.length)return''}
 return'Not a Buddy Workout firmware'}
async function otaPick(f){S.ota={name:f.name,size:f.size,st:'hash',pct:0,msg:''};render();
 const b=new Uint8Array(await f.arrayBuffer()),e=otaCheck(b);
 if(e){S.ota={name:f.name,size:f.size,st:'err',msg:e};return render()}
 S.ota={name:f.name,size:b.length,sha:sha256(b),buf:b,st:'ready',pct:0,msg:''};render()}
const otaWait=ms=>new Promise(r=>setTimeout(r,ms));
function otaUpload(o){return new Promise(res=>{const x=new XMLHttpRequest();x.open('POST','/api/ota');x.setRequestHeader('X-Buddy-Key',api.key());x.setRequestHeader('Content-Type','application/octet-stream');
 x.upload.onprogress=ev=>{const p=ev.lengthComputable?Math.floor(ev.loaded/ev.total*100):0;if(p!==o.pct){o.pct=p;const m=$('#otam');if(m){m.style.width=p+'%';$('#otap').textContent=p+'%'}}};
 x.onload=()=>{let j={};try{j=JSON.parse(x.responseText)}catch(e){}res({s:x.status,j})};x.onerror=x.ontimeout=()=>res({s:0,j:{}});x.send(o.buf)})}
const OTA_ERR={voice_listening:'Buddy is listening — try again in a moment',in_progress:'An update is already running',setup_mode:'Not available in Wi-Fi setup mode',rate:'Please wait a few seconds and try again',
 not_armed:'Update window closed — try again',arm_expired:'Update window expired — try again',size_mismatch:'Size changed — choose the file again',sha_mismatch:'File corrupted in transfer — nothing installed',
 wrong_project:'Not a Buddy Workout firmware',bad_image:'Not a Buddy Workout firmware',pending:'Buddy is still checking its current firmware — try again in a minute',short_body:'Upload incomplete — nothing installed',ota_begin:'Buddy could not start the update — try again',recv:'Upload interrupted — nothing installed',wrong_chip:'Built for a different chip',bad_magic:'Not an app image',bad_descriptor:'Not an app image',too_big:'File too big for the update slot',image_verify:'Image failed verification — nothing installed'};
async function otaGo(){const o=S.ota;if(!o||o.st!=='ready')return;o.st='arming';o.msg='';render();
 let r,j={};
 for(let i=0;i<6;i++){r=await api.raw('POST','/api/ota/arm',JSON.stringify({size:o.size,sha256:o.sha}),{'Content-Type':'application/json'}).catch(()=>null);
  if(!r){o.st='err';o.msg='Buddy offline';return render()}
  j=await r.json().catch(()=>({}));if(r.status===503&&j.err==='busy'){await otaWait((parseInt(r.headers.get('Retry-After')||'3',10)||3)*1000);continue}break}   // compaction stands down
 if(!r.ok){o.st='err';o.msg=OTA_ERR[j.err]||('Could not start (HTTP '+r.status+')');return render()}
 o.st='up';o.pct=0;render();
 const u=await otaUpload(o);
 if(u.s!==200){o.st='err';o.msg=u.s?(OTA_ERR[u.j.err]||'Update failed (HTTP '+u.s+')'):'Connection lost — nothing installed, Buddy keeps the current firmware';return render()}
 o.st='boot';o.buf=null;o.pct=100;o.fw0=S.status&&S.status.fw;render();
 const t0=Date.now();   // poll: ping back, then status until the new image is marked valid or rolled back
 while(Date.now()-t0<240000){await otaWait(2000);
  const s=await api.raw('GET','/api/status').catch(()=>null);if(!s||!s.ok)continue;
  const st=await s.json().catch(()=>null);if(!st||!st.ota)continue;S.status=st;
  if(st.ota.phase==='rebooting'||st.ota.state==='pending')continue;
  if(st.ota.state==='rolled_back'){o.st='err';o.msg='New firmware failed its health check — Buddy rolled back to the previous version';return render()}
  o.st='done';o.msg='Updated · firmware '+st.fw;return render()}
 o.st='err';o.msg='Buddy did not come back — check its screen';render()}
function otaCard(){const o=S.ota,st=S.status&&S.status.ota,busy=o&&/^(hash|arming|up|boot)$/.test(o.st);
 const pill=st?(st.state==='rolled_back'?'<span class="pill bad">Rolled back</span>':st.state==='pending'?'<span class="pill warn">Checking</span>':'<span class="pill ok">'+esc(st.slot)+'</span>'):'';
 let b='<div class="card sec" id="ota"><div class="row"><h2 class="sp">Firmware update</h2>'+pill+'</div><p class="mut sm" style="margin:2px 0 12px">'+(S.status?'Running '+esc(S.status.fw||'—')+'. ':'')+'Choose <b>buddy_workout.ino.bin</b> from the build. Your logs, plan and voice model are not touched.</p>';
 if(!busy)b+='<label class="btn out sm2" style="cursor:pointer">'+ic('i-up',22)+'Choose firmware (.bin)<input type="file" accept=".bin,application/octet-stream" data-c="otafile" class="sr"'+(S.online?'':' disabled')+'></label>';
 if(o){b+='<div style="margin-top:14px;background:var(--soft);border-radius:16px;padding:12px"><b>'+esc(o.name)+'</b><div class="sm mut">'+Math.round(o.size/1024)+' KB'+(o.sha?' · SHA-256 '+o.sha.slice(0,12)+'…':'')+'</div>';
  if(o.st==='hash')b+='<p class="sm" style="margin-top:8px">Checking file…</p>';
  if(o.st==='ready')b+='<button class="btn" style="margin-top:12px" data-a="otago">Install update</button><p class="sm mut" style="margin-top:8px">Buddy shows “Updating…” and restarts. Keep this page open and Buddy plugged in.</p>';
  if(o.st==='arming')b+='<p class="sm" style="margin-top:8px">Preparing Buddy…</p>';
  if(o.st==='up'||o.st==='boot')b+='<div class="meter" role="progressbar" aria-label="Upload progress" aria-valuemin="0" aria-valuemax="100" aria-valuenow="'+o.pct+'"><i id="otam" style="width:'+o.pct+'%"></i></div><div class="sm"><b id="otap">'+o.pct+'%</b> '+(o.st==='up'?'Uploading — keep this page open':'Restarting and checking the new firmware…')+'</div>';
  if(o.st==='done')b+='<p class="sm" style="margin-top:8px;color:#0B6E9E"><b>'+esc(o.msg)+'</b></p>';
  if(o.st==='err')b+='<p class="sm" role="alert" style="margin-top:8px;color:#B91C1C"><b>'+esc(o.msg)+'</b></p>';
  b+='</div>'}
 return b+'</div>'}
const OTA_ACT={otago(){otaGo()}};
