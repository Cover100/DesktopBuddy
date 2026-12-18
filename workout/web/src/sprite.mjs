
const h=(x,y,r=4.5)=>'<circle cx="'+x+'" cy="'+y+'" r="'+r+'" fill="currentColor" stroke="none"/>';
const p=(d,w)=>'<path'+(w?' stroke-width="'+w+'"':'')+' d="'+d+'"/>';
const q=d=>'<path stroke-width="3" opacity=".55" d="'+d+'"/>';          // equipment, thin + lighter
const db=(x,y,l=5)=>'<path stroke="#7FA6BE" stroke-width="6" d="M'+(x-l)+' '+y+'h'+2*l+'"/>'; // dumbbell head (horizontal)
const dv=(x,y,l=5)=>'<path stroke="#7FA6BE" stroke-width="6" d="M'+x+' '+(y-l)+'v'+2*l+'"/>'; // dumbbell (vertical plates)
const T=(d)=>p(d,8);                                                    // torso
const floor=q('M3 59H61');
export const SYM={
'ex-pullup':q('M8 6H56')+p('M22 6L26 15L28 24M42 6L38 15L36 24')+h(32,15)+T('M32 26V42')+p('M32 42L28 58M32 42L36 58'),
'ex-chinup':q('M8 6H56')+p('M27 6L21 15L27 24M37 6L43 15L37 24')+h(32,13)+T('M32 26V42')+p('M32 42L28 58M32 42L36 58'),
'ex-dip':q('M4 30H20M44 30H60')+p('M26 22L19 24L13 29M38 22L45 24L51 29')+h(32,11)+T('M32 23V42')+p('M32 42L27 52L22 58M32 42L37 52L42 58'),
'ex-pushup-bars':floor+q('M36 48H52M38 48V59M50 48V59')+p('M8 55L44 33',7)+h(51,29)+p('M44 33V48')+p('M8 55L6 58'),
'ex-pushup-incline':q('M46 38H60M48 38V59M58 38V59')+floor+p('M8 55L42 31',7)+h(49,27)+p('M42 31L48 36'),
'ex-bodyrow':q('M26 20H60M28 20V59M58 20V59')+floor+p('M8 54L36 35',7)+h(41,32)+p('M36 35L40 20'),
'ex-db-incline-press':q('M6 47H27L51 30M10 47V59M24 47V59M45 34V59')+h(47,25)+T('M20 43L41 29')+p('M20 43L10 49L12 58')+p('M41 29V15')+db(41,12),
'ex-db-bench':q('M4 47H46M8 47V59M42 47V59')+h(46,40)+T('M14 41H38')+p('M14 41L10 50L16 58')+p('M34 40V18')+db(34,16),
'ex-db-ohp':q('M14 46H32M16 46V59')+h(24,12)+T('M24 21V40')+p('M24 40H40V58')+p('M24 24L34 18V7')+db(34,5),
'ex-db-lateral':h(32,10)+T('M32 20V38')+p('M32 38L28 58M32 38L36 58')+p('M26 21L12 24M38 21L52 24')+dv(9,24,6)+dv(55,24,6),
'ex-db-row-1arm':q('M4 47H32M7 47V59M29 47V59')+h(16,22)+T('M44 31L24 26')+p('M28 28V45')+p('M36 29L42 36L38 41')+db(38,44,5)+p('M44 31L50 45L48 58'),
'ex-db-row-incline':q('M8 57L42 43M14 57V59')+h(45,32)+T('M39 38L21 47')+p('M31 42L29 52')+db(29,55,5)+p('M21 47L15 58'),
'ex-db-hammer':h(32,10)+T('M32 20V38')+p('M32 38L28 58M32 38L36 58')+p('M27 21L25 36')+dv(25,42,5)+p('M37 21L38 33L42 22')+dv(43,18,5),
'ex-goblet':h(32,10)+T('M32 20V34')+p('M30 34L18 44L24 58M34 34L46 44L40 58')+p('M27 22L23 29L32 27M37 22L41 29L32 27')+db(32,27,7),
'ex-bulgarian':q('M3 41H18M5 41V59M16 41V59')+h(34,9)+T('M34 19V36')+p('M34 36L26 49L13 39')+p('M34 36L47 44L43 58')+p('M34 22L36 36')+db(36,38,4),
'ex-rdl':h(50,26)+T('M20 35L42 28')+p('M20 35L23 47L21 58')+p('M40 30V46')+db(40,49,5),
'ex-lunge':h(32,9)+T('M32 19V36')+p('M32 36L45 41L45 58')+p('M32 36L22 49L11 55')+p('M32 22L33 35')+db(33,38,4),
'ex-hipthrust':q('M3 40H20M6 40V59M17 40V59')+floor+h(7,32)+T('M13 37L36 35')+p('M36 35L50 42V58')+db(34,27,6),
'ex-knee-raise':q('M12 5H52')+p('M40 5L36 23')+h(32,15)+T('M33 25L31 40')+p('M31 40L47 36L45 52')+p('M31 40L44 31'),
'ex-deadbug':floor+h(7,49)+T('M13 51H30')+p('M16 48V28M21 48L26 36')+p('M30 51L34 38L47 38')+p('M30 51H56'),
'ex-plank':floor+h(53,41)+p('M7 52L46 44',7)+p('M46 44V54H55')+p('M7 52V58'),
'ex-ab-roller':floor+h(46,32)+T('M12 50L40 36')+p('M12 50L8 58')+p('M38 38L50 50')+'<circle cx="52" cy="52" r="6"/>',
'ex-treadmill':q('M6 57L52 53M52 53V20M46 20H60')+h(26,10)+T('M26 20L27 38')+p('M27 38L35 47L33 52M27 38L18 47L12 53')+p('M26 22L34 30M26 22L18 30'),
'ex-treadmill-run':q('M6 58H54M2 20H12M0 28H8')+h(30,10)+T('M26 20L31 38')+p('M31 38L42 44L36 56M31 38L22 48L10 52')+p('M27 22L36 28L42 22M27 22L18 28L12 36'),
'fx-armcircle':h(32,10)+T('M32 20V38')+p('M32 38L28 58M32 38L36 58')+p('M26 21L12 18M38 21L52 18')+'<circle cx="9" cy="14" r="6" stroke-width="2.5" opacity=".6"/><circle cx="55" cy="14" r="6" stroke-width="2.5" opacity=".6"/>',
'fx-wgs':floor+h(37,16)+T('M28 41L34 26')+p('M28 41L8 54')+p('M28 41L42 43V57')+p('M34 28L45 56')+p('M34 28L25 9'),
'fx-legswing':q('M8 6V59')+h(32,9)+T('M32 19V38')+p('M32 38L30 58')+p('M32 38L54 31')+p('M32 22L12 26'),
'fx-scap-pullup':q('M8 6H56')+p('M23 6L27 20M41 6L37 20')+h(32,25)+T('M32 33V46')+p('M32 46L28 58M32 46L36 58')+p('M54 30V20M50 24L54 20L58 24',3),
'fx-bwsquat':floor+h(38,15)+T('M22 40L34 22')+p('M22 40L40 44L37 58')+p('M34 24L48 27'),
'fx-hinge':floor+h(50,26)+T('M20 35L42 28')+p('M20 35L23 47L21 58')+p('M40 30L46 38'),
'fx-deadhang':q('M8 6H56')+p('M24 6L28 24M40 6L36 24')+h(32,16)+T('M32 28V44')+p('M32 44L29 59M32 44L35 59'),
'fx-latstretch':q('M9 4V59M55 4V59')+h(32,11)+T('M32 21V40')+p('M32 40L28 58M32 40L36 58')+p('M26 23L11 15M38 23L53 15'),
'fx-hipflexor':floor+h(30,14)+T('M30 42V23')+p('M30 42L44 43V58')+p('M30 42L20 56L6 56')+p('M30 25L37 10'),
'fx-hamstring':floor+h(44,34)+T('M18 53L36 39')+p('M18 53H53')+p('M18 53L26 46L31 53')+p('M34 41L48 51'),
'fx-fig4':floor+h(6,50)+T('M12 53H28')+p('M28 53L36 38L46 53')+p('M30 52L44 40L34 40'),
'fx-calf':q('M54 4V59')+floor+h(46,16)+T('M28 36L40 23')+p('M28 36L16 58')+p('M28 36L38 47L36 58')+p('M40 25L52 29'),
'ex-walkout':floor+h(46,30)+T('M14 50L38 36')+p('M14 50L10 58H4')+p('M38 37L47 48')+'<circle cx="50" cy="53" r="5"/>',
'ex-ab-roller-off':'',
};
delete SYM['ex-ab-roller-off'];
export const ICO={ // 24x24 UI icons, drawn with the .i class
'i-check':'<path d="M5 12.5l4.5 4.5L19 7.5"/>',
'i-x':'<path d="M6 6l12 12M18 6L6 18"/>',
'i-star':'<path fill="currentColor" d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 17l-5.2 2.7 1-5.9L3.5 9.7l5.9-.8z"/>',
'i-redo':'<path d="M19 12a7 7 0 1 1-2.2-5.1M19 4v4h-4"/>',
'i-today':'<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M9 3.5v3M15 3.5v3M9 15l2 2 4-4"/>',
'i-home':'<path d="M3.5 10.5 12 3.5l8.5 7M5.5 9v10.5h4.5v-6h4v6h4.5V9"/>',
'i-arrow':'<path d="M5 12h14M13 6l6 6-6 6"/>',
'i-cardio':'<path d="M3 12h4l2-5 4 10 2-5h6"/>',
'i-chart':'<path d="M4 20V4M4 20h16M8 15l4-4 3 3 5-6"/>',
'i-backup':'<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M5 20h14"/>',
'i-chev':'<path d="M6 9l6 6 6-6"/>',
'i-plus':'<path d="M12 5v14M5 12h14"/>',
'i-minus':'<path d="M5 12h14"/>',
'i-up':'<path d="M12 16V5M7.5 9.5L12 5l4.5 4.5M5 20h14"/>',
'i-wifi':'<path d="M3 9a13 13 0 0 1 18 0M6 12.5a8.5 8.5 0 0 1 12 0M9 16a4 4 0 0 1 6 0"/><circle cx="12" cy="19" r="1" fill="currentColor"/>',
'i-play':'<path fill="currentColor" d="M8 5.5v13l11-6.5z"/>',
'i-alert':'<path d="M12 4l9 16H3zM12 10v4.5M12 17.5v.1"/>',
'i-clock':'<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3 2"/>',
'i-bell':'<path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 2h-15zM10 21h4"/>','i-bellx':'<path d="M6 17V11a6 6 0 0 1 12 0v6l1.5 2h-15zM10 21h4M4 4l16 16"/>','i-bolt':'<path fill="currentColor" d="M13 2L5 13h6l-1 9 8-11h-6z"/>',
};
export const sprite=()=>'<svg width="0" height="0" style="position:absolute" aria-hidden="true">'+Object.entries(SYM).map(([k,v])=>'<symbol id="'+k+'" viewBox="0 0 64 64">'+v+'</symbol>').join('')+Object.entries(ICO).map(([k,v])=>'<symbol id="'+k+'" viewBox="0 0 24 24">'+v+'</symbol>').join('')+'</svg>';
