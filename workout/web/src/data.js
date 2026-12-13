'use strict';
const DOW=['sun','mon','tue','wed','thu','fri','sat'],DN=['Sun','Mon','Tue','Wed','Thu','Fri','Sat'],MN=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const clk=()=>(window.__BUDDY_TEST__&&typeof window.__BUDDY_TEST__.now==='function')?window.__BUDDY_TEST__.now():Date.now();
const nowDate=()=>new Date(clk());
const p2=n=>String(n).padStart(2,'0'),iso=d=>d.getFullYear()+'-'+p2(d.getMonth()+1)+'-'+p2(d.getDate());
const dd=s=>{const[a,b,c]=s.split('-');return new Date(+a,b-1,+c)};
const fd=s=>{const d=dd(s);return DN[d.getDay()]+' '+d.getDate()+' '+MN[d.getMonth()]};
const sd=s=>{const d=dd(s);return d.getDate()+' '+MN[d.getMonth()]};
// id:[name,type(bw|rw|hold|cardio),basis(bw|hand|total),perSide,svg]  (architecture.md section 5)
const CAT={pullup:['Pull-up','bw','bw',0,'ex-pullup'],chinup:['Chin-up','bw','bw',0,'ex-chinup'],dip_parallel:['Parallel bar dip','bw','bw',0,'ex-dip'],
pushup_deficit:['Deficit push-up','bw','bw',0,'ex-pushup-bars'],pushup_incline_light:['Light incline push-up','bw','bw',0,'ex-pushup-incline'],body_row:['Body row','bw','bw',0,'ex-bodyrow'],
db_incline_press:['Incline DB press 30°','rw','hand',0,'ex-db-incline-press'],db_bench_flat:['Flat DB bench press','rw','hand',0,'ex-db-bench'],db_ohp_seated:['Seated DB overhead press','rw','hand',0,'ex-db-ohp'],
db_lateral_raise:['DB lateral raise','rw','hand',0,'ex-db-lateral'],db_row_1arm:['One-arm DB row','rw','total',1,'ex-db-row-1arm'],db_row_chest_supported:['Chest-supported DB row','rw','hand',0,'ex-db-row-incline'],
db_hammer_curl:['DB hammer curl','rw','hand',0,'ex-db-hammer'],db_goblet_squat:['DB goblet squat','rw','total',0,'ex-goblet'],db_bulgarian_split_squat:['Bulgarian split squat','rw','hand',1,'ex-bulgarian'],
db_rdl:['DB Romanian deadlift','rw','hand',0,'ex-rdl'],db_reverse_lunge:['DB reverse lunge','rw','hand',1,'ex-lunge'],hip_thrust_bench:['Bench hip thrust','rw','total',0,'ex-hipthrust'],
hanging_knee_raise:['Hanging knee raise','bw','bw',0,'ex-knee-raise'],deadbug_hold:['Dead bug / hollow hold','hold','bw',0,'ex-deadbug'],plank:['Plank','hold','bw',0,'ex-plank'],
ab_roller:['Ab roller','bw','bw',0,'ex-ab-roller'],kneeling_walkout:['Kneeling walkout','bw','bw',0,'ex-walkout'],tm_incline_walk:['Treadmill incline walk','cardio','',0,'ex-treadmill'],tm_intervals:['Treadmill jog/walk intervals','cardio','',0,'ex-treadmill-run']};
// Ab roller variant labels (display only, Sage §A2). DISABLED is now dynamic: see dis() in plan.js.
const ABVAR={k_partial_wall:'kneeling partial, wall stop',k_partial:'kneeling partial',k_full:'kneeling full',s_wall:'standing, wall stop',s_full:'standing full'};
// id:[name,dose,timerSec,svg,perSide]  (section 6)
const FX={wu_arm_circles_passthru:['Arm circles + band pass-throughs','60 s',60,'fx-armcircle',0],wu_wgs:["World's greatest stretch",'5 / side',0,'fx-wgs',0],wu_leg_swings:['Leg swings front / side','10 / side',0,'fx-legswing',0],
wu_primer_upper_a:['Scapular pull-ups','2 × 8',0,'fx-scap-pullup',0],wu_primer_upper_b:['Light incline push-ups','2 × 8',0,'ex-pushup-incline',0],wu_primer_lower_a:['Slow bodyweight squats','2 × 8',0,'fx-bwsquat',0],wu_primer_lower_b:['Hip hinges','2 × 8',0,'fx-hinge',0],
cd_deadhang:['Dead hang','30–45 s',30,'fx-deadhang',0],cd_hip_flexor:['Kneeling hip flexor stretch','30–45 s / side',30,'fx-hipflexor',1],cd_hamstring:['Hamstring stretch','30–45 s / side',30,'fx-hamstring',1],
cd_figure4:['Figure-four glute stretch','30–45 s / side',30,'fx-fig4',1],cd_calf:['Calf stretch','30–45 s / side',30,'fx-calf',1]};
const ALT={cd_deadhang:['Lat / chest stretch','fx-latstretch']};
const SN={upper_a:'Upper A',lower_a:'Lower A',cardio_a:'Cardio A',upper_push:'Upper Push',upper_pull:'Upper Pull',lower_b:'Lower B',cardio_b:'Cardio B',baseline:'Baseline'};
// R-N2: session label with an own-property lookup; an unknown id falls back to the raw name (as the week sheet)
const snm=s=>Object.prototype.hasOwnProperty.call(SN,s)?SN[s]:String(s==null?'':s);
const E=(ex,sets,reps,rest_s,o)=>Object.assign({ex,sets,reps,rest_s},o||{});
const PLAN={schema:2,version:'2026-12-14-w1',effective_from:'2026-12-14',rest_defaults:{'60':60,'90':90},days:{
mon:{session:'upper_a',type:'upper',exercises:[E('pullup',3,[6,8],90,{load:'bw'}),E('dip_parallel',3,[8,10],90,{load:'bw'}),E('db_incline_press',3,[8,10],60,{weight_kg:15}),E('db_row_1arm',3,[10,10],60,{weight_kg:20,per_side:true})]},
tue:{session:'lower_a',type:'lower',exercises:[E('db_goblet_squat',4,[10,10],90,{weight_kg:25}),E('db_bulgarian_split_squat',3,[8,10],90,{weight_kg:10,per_side:true}),E('db_rdl',3,[10,10],90,{weight_kg:20}),E('deadbug_hold',3,[30,40],60)]},
wed:{session:'cardio_a',type:'cardio',cardio:{mode:'zone2_walk',duration_min:30,speed_kmh:[5,6],incline_pct:[6,10]}},
thu:{session:'upper_push',type:'upper',exercises:[E('db_bench_flat',4,[8,10],90,{weight_kg:20}),E('db_ohp_seated',3,[8,10],90,{weight_kg:15}),E('pushup_deficit',3,[8,12],60,{load:'bw'}),E('db_lateral_raise',3,[12,15],60,{weight_kg:[5,10]})]},
fri:{session:'upper_pull',type:'upper',exercises:[E('chinup',4,[5,7],90,{load:'bw'}),E('db_row_chest_supported',3,[10,12],60,{weight_kg:15}),E('body_row',3,[6,8],60,{load:'bw'}),E('db_hammer_curl',3,[10,12],60,{weight_kg:[10,15],ss:'g1'}),E('hanging_knee_raise',3,[10,12],60,{ss:'g1'})]},
sat:{session:'lower_b',type:'lower',exercises:[E('db_rdl',4,[8,10],90,{weight_kg:[20,25]}),E('db_reverse_lunge',3,[10,10],90,{weight_kg:15,per_side:true}),E('hip_thrust_bench',3,[12,12],90,{weight_kg:[20,25]}),E('plank',3,[40,40],60)]},
sun:{session:'cardio_b',type:'cardio',cardio:{mode:'intervals',duration_min:30,speed_kmh:[8,8],incline_pct:[1,1]}}},
cycle:{start:'2026-12-14',pattern:['prog','prog','prog','deload'],deload:{set_factor:.5,min_sets:1,rir:'2-3',cardio_easy:{mode:'easy_walk',speed_kmh:[5,6],incline_pct:[6,10]}}},
milestones:{ab_roller:{v:1,slots:{tue:'deadbug_hold',sat:'plank'},rest_s:75,pass:{sessions:2},levels:[
 {n:0,name:'Plank + kneeling walkouts',items:[{ex:'plank',sets:3,reps:[40,40]},{ex:'kneeling_walkout',sets:3,reps:[6,6]}]},
 {n:1,name:'Kneeling partial, wall stop',items:[{ex:'ab_roller',var:'k_partial_wall',sets:3,reps:[8,8]}]},
 {n:2,name:'Kneeling partial, no wall',items:[{ex:'ab_roller',var:'k_partial',sets:3,reps:[8,8]}]},
 {n:3,name:'Kneeling full',items:[{ex:'ab_roller',var:'k_full',sets:3,reps:[10,10]}]},
 {n:4,name:'Standing, wall stop / incline',items:[{ex:'ab_roller',var:'s_wall',sets:3,reps:[5,5]}]},
 {n:5,name:'Standing full (long-term goal)',items:[{ex:'ab_roller',var:'s_full',sets:3,reps:[5,5]}]}]}},
blocks:{warmup:['wu_arm_circles_passthru','wu_wgs','wu_leg_swings'],cooldown:['cd_deadhang','cd_hip_flexor','cd_hamstring','cd_figure4','cd_calf']},
baselines:{'2026-12-13':{pullup:[7,6,6],dip_parallel:[10,8,7],pushup_deficit:[10,8,8],body_row:[5,5,5]}}};
const primer=t=>t==='upper'?['wu_primer_upper_a','wu_primer_upper_b']:['wu_primer_lower_a','wu_primer_lower_b'];
const mid=a=>Array.isArray(a)?Math.round((a[0]+a[1])/2*10)/10:a;
const wlo=x=>Array.isArray(x)?x[0]:x;
// Real 13 Dec 2026 baseline records (imported once if device log is empty; architecture.md §8)
function seed(){return[
 {t:'session',id:'20261213-baseline',date:'2026-12-13',day:'sun',session:'baseline',src:'baseline',ex:Object.entries(PLAN.baselines['2026-12-13']).map(([ex,a])=>({ex,sets:a.map(n=>({reps:n,completed:true}))}))},
 {t:'body',id:'20261213-body',date:'2026-12-13',weight_kg:71.7,body_fat_pct:18.3,subcutaneous_fat_kg:11.8,lean_mass_kg:58.6,visceral_fat:5.0,src:'baseline'}
]}
