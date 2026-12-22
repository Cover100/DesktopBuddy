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
hanging_knee_raise:['Hanging knee raise','bw','bw',0,'ex-knee-raise'],side_plank:['Side plank','hold','bw',1,'ex-side-plank'],bicycle_crunch:['Bicycle crunches','bw','bw',0,'ex-bicycle-crunch'],lying_leg_raise:['Lying leg raises','bw','bw',0,'ex-lying-leg-raise'],deadbug_hold:['Dead bug / hollow hold','hold','bw',0,'ex-deadbug'],plank:['Plank','hold','bw',0,'ex-plank'],
ab_roller:['Ab roller','bw','bw',0,'ex-ab-roller'],kneeling_walkout:['Kneeling walkout','bw','bw',0,'ex-walkout'],tm_incline_walk:['Treadmill incline walk','cardio','',0,'ex-treadmill'],tm_intervals:['Treadmill jog/walk intervals','cardio','',0,'ex-treadmill-run']};
// Ab roller variant labels (display only, Sage §A2). Kept so old ladder logs still render.
const ABVAR={k_partial_wall:'kneeling partial, wall stop',k_partial:'kneeling partial',k_full:'kneeling full',s_wall:'standing, wall stop',s_full:'standing full'};
const EX_CUE={hanging_knee_raise:'Control swing · curl pelvis up',side_plank:'Hips stacked · straight line',bicycle_crunch:'Slow twist · elbow to knee',lying_leg_raise:'Lower back flat · slow down',plank:'Squeeze glutes · ribs down'};
// id:[name,dose,timerSec,svg,perSide]  (section 6). Numbers and cues are Finn's stretch-timings spec (14 Dec 2026): one exact value each, no ranges.
const FX={wu_arm_circles_passthru:['Arm circles + band pass-throughs','60 s',60,'fx-armcircle',0],wu_wgs:["World's greatest stretch",'5 per side',0,'fx-wgs',1],wu_leg_swings:['Leg swings front / side','10 + 10 per side',0,'fx-legswing',1],
wu_primer_upper_a:['Scapular pull-ups','2 × 8',0,'fx-scap-pullup',0],wu_primer_upper_b:['Light incline push-ups','2 × 8',0,'ex-pushup-incline',0],wu_primer_lower_a:['Slow bodyweight squats','2 × 8',0,'fx-bwsquat',0],wu_primer_lower_b:['Hip hinges','2 × 8',0,'fx-hinge',0],
cd_deadhang:['Dead hang','30 s',30,'fx-deadhang',0],cd_hip_flexor:['Kneeling hip flexor stretch','40 s each side',40,'fx-hipflexor',1],cd_hamstring:['Hamstring stretch','40 s each side',40,'fx-hamstring',1],
cd_figure4:['Figure-four glute stretch','40 s each side',40,'fx-fig4',1],cd_calf:['Calf stretch','30 s each side',30,'fx-calf',1],
wu_wrist_rolls:['Wrist rolls','10 each way',0,'fx-wrist-rolls',0],wu_arm_circles:['Arm circles','10 fwd + 10 back',0,'fx-armcircle',0],wu_mountain_climbers:['Mountain climbers','30 total',0,'fx-mountain-climbers',0],wu_pushups:['Push-ups','1 × 15',0,'ex-pushup-bars',0],
cd_shoulder_ext:['Shoulder extension stretch','60 s',60,'fx-shoulder-ext',0],cd_cobra:['Cobra / abdominal stretch','40 s',40,'fx-cobra',0],cd_childs_pose:["Child's pose",'45 s',45,'fx-childs-pose',0],cd_spinal_twist:['Supine spinal twist','40 s each side',40,'fx-spinal-twist',1]};
// Short LCD names (designer review, 14 Dec 2026): every LCD payload uses these instead of auto-shortening, so no name is cut and no
// trailing "." appears, and a side suffix (" - R", " - L", " - LEFT") always fits. Unknown ids fall back to the full name, cut at a word boundary.
const LCDN={pullup:'Pull-up',chinup:'Chin-up',dip_parallel:'Parallel bar dip',pushup_deficit:'Deficit push-up',pushup_incline_light:'Incline push-up',body_row:'Body row',
db_incline_press:'Incline DB press',db_bench_flat:'Flat DB bench',db_ohp_seated:'Seated DB press',db_lateral_raise:'DB lateral raise',db_row_1arm:'One-arm DB row',db_row_chest_supported:'Chest-supp DB row',
db_hammer_curl:'DB hammer curl',db_goblet_squat:'DB goblet squat',db_bulgarian_split_squat:'Bulgarian split squat',db_rdl:'DB Romanian deadlift',db_reverse_lunge:'DB reverse lunge',hip_thrust_bench:'Bench hip thrust',
hanging_knee_raise:'Hanging knee raise',deadbug_hold:'Dead bug hold',plank:'Plank',ab_roller:'Ab roller',kneeling_walkout:'Kneeling walkout',tm_incline_walk:'Incline walk',tm_intervals:'Jog/walk intervals',
wu_arm_circles_passthru:'Arm circles',wu_wgs:'WGS',wu_leg_swings:'Leg swings',wu_primer_upper_a:'Scap pull-ups',wu_primer_upper_b:'Incline push-ups',wu_primer_lower_a:'BW squats',wu_primer_lower_b:'Hip hinges',
cd_deadhang:'Dead hang',cd_hip_flexor:'Hip flexor',cd_hamstring:'Hamstring',cd_figure4:'Figure-four',cd_calf:'Calf stretch',side_plank:'Side plank',bicycle_crunch:'Bicycle crunches',lying_leg_raise:'Lying leg raises',wu_wrist_rolls:'Wrist rolls',wu_arm_circles:'Arm circles',wu_mountain_climbers:'Mtn climbers',wu_pushups:'Push-ups',cd_shoulder_ext:'Shoulder ext',cd_cobra:'Cobra stretch',cd_childs_pose:"Child's pose",cd_spinal_twist:'Spinal twist'};
const LCDN_ALT={cd_deadhang:'Lat / chest'};
const ALT={cd_deadhang:['Lat / chest stretch','fx-latstretch']};
// Guided-item spec (Finn): ty = 'timed' (s = seconds) | 'reps' (check when done) | 'rephold' (guided per-rep hold: reps, hold = [[position label, seconds],...] per rep).
// side = per side (Right, switch, Left); sets/rest = primer sets and the rest between them; cue = the on-screen cue (item page, Today, History);
// half = [switch second, [lead, joiner, tail]] for the arm-circles cue change; lcd = short LCD label for a per-rep hold run; big = Ready-page dose for reps items.
const GX={wu_arm_circles_passthru:{ty:'timed',s:60,cue:'Circles 30 s, then pass-throughs 30 s',half:[30,['Circles 30 s',', then ','pass-throughs 30 s']]},
wu_wgs:{ty:'rephold',side:1,reps:5,hold:[['Elbow drop',3],['Rotation',3]],cue:'Hold 3 s each position · 5 per side',lcd:'WGS'},
wu_leg_swings:{ty:'reps',side:1,cue:'10 front + 10 side, hold support',big:'10 + 10'},
wu_primer_upper_a:{ty:'reps',reps:8,sets:2,rest:20,cue:'Arms straight · squeeze at top'},
wu_primer_upper_b:{ty:'reps',reps:8,sets:2,rest:20,cue:'Easy reps · 2 s down'},
wu_primer_lower_a:{ty:'reps',reps:8,sets:2,rest:20,cue:'3 s down · stand tall'},
wu_primer_lower_b:{ty:'reps',reps:8,sets:2,rest:20,cue:'Hips back · flat back'},
cd_deadhang:{ty:'timed',s:30,cue:'Relax shoulders · breathe slowly'},
cd_hip_flexor:{ty:'timed',s:40,side:1,cue:'Squeeze glute · tuck pelvis'},
cd_hamstring:{ty:'timed',s:40,side:1,cue:'Hinge at hips · soft knee'},
cd_figure4:{ty:'timed',s:40,side:1,cue:'Ankle over knee · sit back'},
cd_calf:{ty:'timed',s:30,side:1,cue:'Heel down · lean into wall'},
wu_wrist_rolls:{ty:'reps',cue:'10 circles each way',big:'10 each way'},wu_arm_circles:{ty:'reps',cue:'10 forward + 10 back',big:'10 + 10'},wu_mountain_climbers:{ty:'reps',cue:'Steady pace · hips level',big:'30 total'},wu_pushups:{ty:'reps',reps:15,cue:'Full range · chest to floor',big:'1 × 15'},
cd_shoulder_ext:{ty:'timed',s:60,cue:'Hands behind · open chest'},cd_cobra:{ty:'timed',s:40,cue:'Hips down · lift chest gently'},cd_childs_pose:{ty:'timed',s:45,cue:'Sit back on heels · breathe slowly'},cd_spinal_twist:{ty:'timed',s:40,side:1,cue:'Shoulders flat · relax into twist'}};
// the dead hang's alternative (grip fried): its own 40 s per side and cue
const ALTX={cd_deadhang:{s:40,side:1,cue:'Lean in gently · no pain'}};
const SN={upper_a:'Upper A',lower_a:'Lower A',cardio_a:'Cardio A',upper_push:'Upper Push',upper_pull:'Upper Pull',lower_b:'Lower B',abs_core:'Abs & Core',cardio_b:'Cardio B'};
// R-N2: session label with an own-property lookup; an unknown id falls back to the raw name (as the week sheet)
// My workouts (PR #19): a name given in My workouts (plan.labels, kept after a delete) wins, so a renamed workout shows
// its new name on Home and old or deleted ones keep their History label.
const snm=s=>{const L=typeof DB!=='undefined'&&DB.plan&&DB.plan.labels;if(L&&typeof L==='object'&&typeof L[s]==='string'&&L[s])return L[s];return Object.prototype.hasOwnProperty.call(SN,s)?SN[s]:String(s==null?'':s)};
const E=(ex,sets,reps,rest_s,o)=>Object.assign({ex,sets,reps,rest_s},o||{});
const PLAN={schema:2,version:'2026-12-22-7day',effective_from:'2026-12-22',rest_defaults:{'60':60,'90':90},days:{
mon:{session:'upper_push',type:'upper',exercises:[E('db_bench_flat',4,[8,10],90,{weight_kg:20}),E('db_ohp_seated',3,[8,10],90,{weight_kg:15}),E('dip_parallel',3,[8,10],90,{load:'bw'}),E('db_lateral_raise',3,[12,15],60,{weight_kg:[5,10]})]},
tue:{session:'lower_a',type:'lower',exercises:[E('db_goblet_squat',4,[10,10],90,{weight_kg:25}),E('db_bulgarian_split_squat',3,[8,10],90,{weight_kg:10,per_side:true}),E('db_rdl',3,[10,10],90,{weight_kg:20})]},
wed:{session:'cardio_a',type:'cardio',cardio:{mode:'zone2_walk',duration_min:30,speed_kmh:[5,6],incline_pct:[6,10]}},
thu:{session:'upper_pull',type:'upper',exercises:[E('pullup',4,[6,8],90,{load:'bw'}),E('db_row_1arm',3,[10,10],60,{weight_kg:20,per_side:true}),E('db_row_chest_supported',3,[10,12],60,{weight_kg:15}),E('db_hammer_curl',3,[10,12],60,{weight_kg:[10,15]})]},
fri:{session:'lower_b',type:'lower',exercises:[E('db_rdl',4,[8,10],90,{weight_kg:[20,25]}),E('db_reverse_lunge',3,[10,10],90,{weight_kg:15,per_side:true}),E('hip_thrust_bench',3,[12,12],90,{weight_kg:[20,25]})]},
sat:{session:'abs_core',type:'core',exercises:[E('hanging_knee_raise',3,[10,10],60,{load:'bw'}),E('side_plank',3,[40,40],60,{per_side:true}),E('bicycle_crunch',3,[20,20],60,{load:'bw'}),E('lying_leg_raise',3,[10,10],60,{load:'bw'}),E('plank',3,[45,45],60)]},
sun:{session:'cardio_b',type:'cardio',cardio:{mode:'intervals',duration_min:30,speed_kmh:[8,8],incline_pct:[1,1]}}},
blocks:{warmup:['wu_arm_circles_passthru','wu_wgs','wu_leg_swings'],cooldown:['cd_deadhang','cd_hip_flexor','cd_hamstring','cd_figure4','cd_calf'],core_warmup:['wu_wrist_rolls','wu_arm_circles','wu_mountain_climbers','wu_pushups'],core_cooldown:['cd_shoulder_ext','cd_cobra','cd_childs_pose','cd_hip_flexor','cd_spinal_twist']}};
const primer=t=>t==='upper'?['wu_primer_upper_a','wu_primer_upper_b']:['wu_primer_lower_a','wu_primer_lower_b'];
const mid=a=>Array.isArray(a)?Math.round((a[0]+a[1])/2*10)/10:a;
const wlo=x=>Array.isArray(x)?x[0]:x;
