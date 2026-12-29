"use strict";
const $=id=>document.getElementById(id);
const themeInfo={
 defense:["♖","Замечай угрозы и уводи атакованные фигуры."],
 hanging:["♗","Находи взятия, после которых фигуру не отберут обратно."],
 fork:["♞","Шах конём с одновременной атакой тяжёлой фигуры."],
 lines:["♜","Смотри вдоль диагоналей, горизонталей и вертикалей."],
 mate1:["♛","Находи решающий шах за один ход."],
 mate2:["♚","Рассчитывай все ответы противника."],
 exchange:["♟","Считай стоимость фигур после ответных взятий."],
 attack:["♚","Создавай угрозы королю в реальных партиях."],
 tactics:["♟","Рассчитывай последовательность ходов из своих партий."],
 best:["♛","Сравни сильный ход с тем, что произошло в партии."],
 personal:["↻","Повтори критические позиции своих завершённых партий."]
};
const glyph={k:"♚",q:"♛",r:"♜",b:"♝",n:"♞",p:"♟"};
const names={k:"король",q:"ферзь",r:"ладья",b:"слон",n:"конь",p:"пешка"};
const files="abcdefgh";
let data, duration=15, session=null, tick=null, selected=null, displayed={}, lastMove="", hintUsed=false, attempted=false, solved=false, current=null, wrong=false, finished=0, step=null, firstMove="", puzzleStart=0
const storageKey="lavder-chess-training-v1";
function loadHistory(){try{const val=JSON.parse(localStorage.getItem(storageKey)||'[]');return Array.isArray(val)?val:[]}catch{return []}}
let history=loadHistory();
function persist(){try{localStorage.setItem(storageKey,JSON.stringify(history.slice(0,200)))}catch{}}
function name(t){return data.themes[t]||"Из моих партий"}
function show(view){for(const x of ["loading","home","session","summary","history"])$(x).hidden=x!==view; $("nav-home").classList.toggle("active",view!=="history");$("nav-history").classList.toggle("active",view==="history");window.scrollTo(0,0)}
function el(tag,cl,txt){let e=document.createElement(tag);if(cl)e.className=cl;if(txt!==undefined)e.textContent=txt;return e}
function shuffle(arr,random=Math.random){const a=[...arr];for(let i=a.length-1;i>0;i--){let j=Math.floor(random()*(i+1));[a[i],a[j]]=[a[j],a[i]]}return a}
function rng(seed){let h=2166136261;for(let i=0;i<seed.length;i++)h=Math.imul(h^seed.charCodeAt(i),16777619);return ()=>{h=(Math.imul(1664525,h)+1013904223)|0;return(h>>>0)/4294967296}}
function day(){return new Intl.DateTimeFormat("sv-SE",{timeZone:"Europe/Moscow",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date())}
function stats(t){let items=history.flatMap(h=>h.items||[]).filter(p=>!t||p.theme===t).filter(p=>p.theme!=="personal");return {total:items.length,correct:items.filter(p=>p.first).length}}
const levels=["","Базовая","Развивающая","Продвинутая","Сложная"];
function recentItems(mode){return history.flatMap(h=>(h.items||[]).slice().reverse()).filter(p=>mode==="today"||mode==="personal"&&p.personal||p.theme===mode)}
function startingLevel(mode){
 const recent=recentItems(mode).slice(0,20);
 const minimum=["personal","best","attack","tactics"].includes(mode)?3:1;
 const latest=history.find(h=>h.mode===mode&&Number.isInteger(h.endLevel));
 if(latest)return Math.max(minimum,Math.min(4,latest.endLevel));
 const timed=recent.filter(p=>Number.isFinite(p.seconds));
 if(timed.length>=6){
    const l=Number(timed[0].level)||1;
    return Math.max(minimum,adjustLevel(l,timed.slice().reverse()));
 }
 return Math.max(minimum,recent.length>=12&&recent.filter(p=>p.first).length/recent.length>=.75?2:1);
}
function adjustLevel(l,items){
 const same=items.filter(p=>p.level===l).slice(-8);
 if(same.length<5)return l;
 const last=same.slice(-5),acc=last.filter(p=>p.first).length/last.length;
 const seconds=last.filter(p=>p.first&&Number.isFinite(p.seconds)).map(p=>p.seconds).sort((a,b)=>a-b);
 const med=seconds.length?seconds[Math.floor(seconds.length/2)]:Infinity;
 if(l<4&&acc>=.8&&med<=[0,25,35,50,60][l])return l+1;
 if(l>1&&acc<=.4)return l-1;
 if(l<4&&same.length>=8&&same.filter(p=>p.first).length>=7)return l+1;
 return l;
}
function home(){
  const desc=data.daily.sample_errors? "Акцент по последнему отчёту — "+name(data.daily.theme).toLowerCase()+".": "Начни с базовой тактики и защиты фигур.";
  $("daily-desc").textContent=desc+" В подборке тематические задачи и, если доступны, позиции из твоих партий.";
  $("daily-topics").replaceChildren(...data.daily.topics.map(t=>el("span","chip",name(t))));
  const stamp=data.daily.report_timestamp;
  $("data-date").textContent=stamp?"Источник подбора: отчёт "+new Date(stamp).toLocaleString("ru-RU",{timeZone:"Europe/Moscow",dateStyle:"medium",timeStyle:"short"})+" МСК · тема выбрана эвристически":"Отчёт ещё не получен · базовая подборка";
  const dur=$("duration");dur.replaceChildren();
  for(const n of [5,10,15,30]){const b=el("button",n===duration?"selected":"",n+" мин");b.setAttribute("aria-pressed",n===duration);b.onclick=()=>{duration=n;home()};dur.append(b)}
  const grid=$("themes");grid.replaceChildren();
  for(const [t,[icon,desc]] of Object.entries(themeInfo)){if(t==="personal"&&!data.personal.length||["best","attack","tactics"].includes(t)&&!data.personal.some(p=>p.theme===t))continue;
    const b=el("button","theme");b.append(el("span","symbol",icon),el("strong","",name(t)),el("p","",desc),el("span","launch",duration+" мин →"));b.onclick=()=>start(t,duration);grid.append(b)}
}
function makePlan(mode,n,requested){
 const random=rng(day()+"|"+mode+"|"+history.length+"|"+n);
 const recent=new Set(history.slice(0,8).flatMap(h=>(h.items||[]).map(x=>x.id)));
 let themes=mode==="today"?data.daily.topics.filter(t=>data.themes[t]&&t!=="best"):[mode];
 if(requested&&data.themes[requested]&&mode==="today")themes=[requested,...themes.filter(t=>t!==requested)].slice(0,3);
 if(!themes.length)themes=["defense"];
 const bank=[...data.puzzles,...data.personal];
 return {themes,bank:shuffle(bank,random),recent,used:new Set()};
}
function pickPuzzle(){
 const {mode,plan,level,idx}=session;
 const themes=plan.themes,personalTurn=["personal","best","attack","tactics"].includes(mode)||idx%5===4;
 const t=mode==="today"?themes[idx%4===0||idx%4===1?0:(idx%4-1)%themes.length]:mode;
 const free=plan.bank.filter(p=>!plan.used.has(p.id));
 const isPersonal=p=>!!p.personal||!!p.source||p.theme==="personal";
 let candidates;
 if(mode==="personal")candidates=free.filter(isPersonal);
 else if(personalTurn)candidates=free.filter(p=>isPersonal(p)&&(mode==="today"?themes.includes(p.theme):p.theme===t));
 else candidates=free.filter(p=>p.theme===t&&!isPersonal(p));
 if(!candidates.length&&personalTurn&&mode!=="personal")candidates=free.filter(p=>p.theme===t&&!isPersonal(p));
 if(!candidates.length&&mode!=="today"&&mode!=="personal")candidates=free.filter(p=>p.theme===t);
 if(!candidates.length&&mode==="today")candidates=free.filter(p=>themes.includes(p.theme));
 if(!candidates.length&&mode==="today")candidates=free;
 if(!candidates.length)return null;
 // Prefer new positions, but honour difficulty. A session never repeats a position.
 candidates.sort((a,b)=>(Math.abs(a.level-level)*3+Number(plan.recent.has(a.id)))-(Math.abs(b.level-level)*3+Number(plan.recent.has(b.id))));
 const p=candidates[0];plan.used.add(p.id);return p;
}
function start(mode,n,requested){
 if(session&&!confirm("Завершить текущее занятие и начать новое?"))return;
 if(session)end(false);
 const plan=makePlan(mode,n,requested);
 if(!plan.bank.length){alert("Для этой темы пока нет задач.");return}
 session={mode,minutes:n,plan,idx:0,left:n*60000,last:Date.now(),paused:false,items:[],started:new Date().toISOString(),level:startingLevel(mode),changed:"",adaptiveItems:[]};
 finished=0;$("pause").textContent="Пауза";
 if(tick)clearInterval(tick);
 tick=setInterval(updateClock,250);
 show("session");nextPuzzle();updateClock();
}
function updateClock(){
  if(!session)return;
  const now=Date.now();
  if(!session.paused)session.left=Math.max(0,session.left-(now-session.last));
  session.last=now;
  const s=Math.ceil(session.left/1000);$("timer").textContent=String(Math.floor(s/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0");
  $("progress").style.width=(100*(1-session.left/(session.minutes*60000)))+"%";
  // Let the current exercise finish after allotted time, without starting another.
  if(session.left<=0){$("timer").textContent="Готово";$("pause").disabled=true;$("next").textContent="Завершить занятие →";if(!solved)$("counter").textContent="Время занятия вышло · заверши задачу"; }
}
function nextPuzzle(){
  if(!session)return;
  if(!session.left&&session.idx>0){end();return}
  current=pickPuzzle();if(!current){end();return}
  step=null;firstMove="";selected=null;lastMove="";hintUsed=false;attempted=false;solved=false;wrong=false;
  displayed=parseFen(current.fen);$("counter").textContent="Задача "+(session.idx+1);puzzleStart=session.left;
  $("topic").textContent=name(current.theme);$("difficulty").textContent=levels[current.level]||levels[1];
  $("adaptation").textContent=session.changed; $("adaptation").hidden=!session.changed;session.changed="";
  $("prompt").textContent=current.prompt;
  $("source").replaceChildren();
  if(current.source&&/^https:\/\/www\.chess\.com\/game\/live\/\d+$/.test(current.source)){
    const a=el("a","","Из твоей партии · ход "+current.move);a.href=current.source;a.target="_blank";a.rel="noopener noreferrer";$("source").append(a);
  }
  $("feedback").className="feedback";$("feedback").textContent="Выбери ход.";
  $("hint-text").hidden=true;$("solution").hidden=true;$("next").hidden=true;$("reveal").hidden=false;$("hint").hidden=false;
  $("next").textContent="Следующая задача →";$("pause").disabled=false;
  const white=current.fen.split(" ")[1]==="w";$("turn").textContent=white?"Ход белых · белые внизу":"Ход чёрных · чёрные внизу";
  renderBoard();updateClock();
}
function parseFen(fen){
  const p={};fen.split(" ")[0].split("/").forEach((row,i)=>{let f=0;for(const c of row){if(/[1-8]/.test(c))f+=Number(c);else{p[files[f]+(8-i)]=c;f++}}});return p;
}
function renderBoard(){
  const white=current.fen.split(" ")[1]==="w", board=$("board");board.replaceChildren();
  for(let y=0;y<8;y++)for(let x=0;x<8;x++){
    let f=white?x:7-x,r=white?8-y:1+y,sq=files[f]+r,p=displayed[sq];
    const b=el("button","square "+((f+r)%2===0?"light":"dark"));
    // a1 dark; a8 light
    b.className="square "+((f+r)%2===0?"light":"dark");
    b.dataset.square=sq;b.setAttribute("aria-label",sq+(p?" "+(p===p.toUpperCase()?"белый ":"чёрный ")+names[p.toLowerCase()]:" пусто"));b.setAttribute("aria-pressed",String(sq===selected));
    if(sq===selected)b.classList.add("selected");
    if(lastMove&&(sq===lastMove.slice(0,2)||sq===lastMove.slice(2,4)))b.classList.add("last");
    if(current.focus===sq&&!solved)b.classList.add("focus");
    if(selected&&(step?.legal||current.legal).some(m=>m.slice(0,4)===selected+sq))b.classList.add("target");
    if(p){const piece=el("span","piece "+(p===p.toUpperCase()?"white":"black"),glyph[p.toLowerCase()]);b.append(piece)}
    if(x===0)b.append(el("span","coord rank",r));if(y===7)b.append(el("span","coord file",files[f]));
    b.onclick=()=>clickSquare(sq);board.append(b);
  }
}
function clickSquare(sq){
  if(!session||session.paused||solved)return;
  const p=displayed[sq],white=current.fen.split(" ")[1]==="w";
  if(selected===sq){selected=null;renderBoard();return}
  if(selected){const possible=(step?.legal||current.legal).filter(m=>m.slice(0,4)===selected+sq);if(possible.length===1){move(possible[0]);return}
    if(possible.length>1){let dialog=$("promotion");$("promo-options").replaceChildren(...possible.map(m=>{const b=el("button","secondary",names[m[4]]);b.onclick=()=>{dialog.close();move(m)};return b}));dialog.showModal();return}}
  if(p&&(p===p.toUpperCase())===white){selected=sq;renderBoard();return}
  selected=null;renderBoard();
}
function applyUci(m){
  const f=m.slice(0,2),t=m.slice(2,4),p=displayed[f];if(!p)return;
  const white=p===p.toUpperCase(),kind=p.toLowerCase(),target=displayed[t];
  if(kind==="p"&&f[0]!==t[0]&&!target)delete displayed[t[0]+f[1]];
  if(kind==="k"&&Math.abs(files.indexOf(f[0])-files.indexOf(t[0]))===2){let rf=(t[0]==="g"?"h":"a")+f[1],rt=(t[0]==="g"?"f":"d")+f[1];displayed[rt]=displayed[rf];delete displayed[rf]}
  delete displayed[f];displayed[t]=m[4]?(white?m[4].toUpperCase():m[4]):p;lastMove=m;selected=null;renderBoard()
}
function record(first,result){
 updateClock();
 const item={id:current.id,theme:current.theme,first,result,level:current.level,hint:hintUsed,personal:!!current.personal||!!current.source,seconds:Math.max(0,Math.round((puzzleStart-session.left)/1000))};
 session.items.push(item);finished++;
 // Only comparable tasks contribute to the active level; never promote on speed alone.
 if(item.level===session.level){
  session.adaptiveItems.push(item);
  const old=session.level,next=Math.max(["personal","best","attack","tactics"].includes(session.mode)?3:1,adjustLevel(old,session.adaptiveItems));
  if(next!==old){session.level=next;session.adaptiveItems=[];session.changed=next>old?"Сложность повышена: "+levels[next]+" — уверенные решения без подсказок.":"Сложность снижена: "+levels[next]+" — закрепим навык."}
 }
}
function move(m){
 if(!session||session.paused||solved||!(step?.legal||current.legal).includes(m))return;
 const correct=(step?.answers||current.answers).includes(m),fb=$("feedback");
 if(correct){
   const continuation=!step&&current.continuations?.[m];
   if(continuation){
     firstMove=m;step=continuation;displayed=parseFen(step.fen);selected=null;lastMove=step.reply;renderBoard();
     fb.className="feedback good";fb.textContent="Первый ход верный. Соперник ответил: "+step.reply_san+". Найди продолжение.";
     $("prompt").textContent=current.theme==="mate2"?"Теперь поставь мат.":"Теперь выиграй фигуру.";
     $("hint-text").hidden=true;return;
   }
   const first=firstMove||m;record(!attempted&&!hintUsed,"solved");attempted=true;solved=true;applyUci(m);
   fb.className="feedback good";fb.textContent=current.personal||current.source?"Верно — это проверенное сильное решение!":"Верно!";showSolution(first,step?m:null);return
 }
 attempted=true;wrong=true;
 fb.className="feedback bad";
 fb.textContent=current.engine_checked?"Этот ход не входит в проверенные сильные решения. Он может быть легальным, но выбери ещё один вариант.":"Этот ход не выполняет условие задачи. Попробуй ещё раз.";
 selected=null;renderBoard();
}
function showSolution(m,second=null){
 const sol=$("solution"),san=current.answer_san[m]||"";
 sol.replaceChildren(el("strong","",san+(second&&step?"; "+step.answer_san[second]:"")),el("p","",current.explanations?.[m]||current.explanation));
 if(current.lines[m])sol.append(el("p","","Пример продолжения: "+current.lines[m]));
 if(session.changed){$("adaptation").textContent=session.changed;$("adaptation").hidden=false}
 sol.hidden=false;$("hint").hidden=true;$("reveal").hidden=true;$("next").hidden=false;
 $("next").textContent=session.left<=0?"Завершить занятие →":"Следующая задача →";
}
function reveal(){
 if(!session||session.paused||solved)return;
 const m=step?step.answers[0]:current.answers[0],first=firstMove||m;
 record(false,"revealed");attempted=true;solved=true;applyUci(m);
 $("feedback").className="feedback";$("feedback").textContent="Разберём решение. Попробуй запомнить идею, а не только ход.";showSolution(first,step?m:null)
}
function end(render=true){
  if(!session)return;
  updateClock();
  const elapsed=Math.round((session.minutes*60000-session.left)/1000);
  const item={date:new Date().toISOString(),mode:session.mode,minutes:session.minutes,elapsed,items:session.items,endLevel:session.level};
  if(item.items.length){history.unshift(item);persist()}
  session=null;current=null;clearInterval(tick);tick=null;
  if(!render)return;show("summary");
  const total=item.items.length,correct=item.items.filter(x=>x.first).length,solvedN=item.items.filter(x=>x.result==="solved").length;
  $("summary-text").textContent=total?"Текущая сложность: "+levels[item.endLevel]+". Разбери ошибки без спешки; точность важнее скорости.":"Можно закончить занятие в любой момент и вернуться позже.";
  $("summary-metrics").replaceChildren(metric(total,"Задач разобрано"),metric(solvedN,"Решено"),metric(Math.floor(elapsed/60)+" мин "+elapsed%60+" с","В занятии"));
  const skill=$("summary-skills");skill.replaceChildren();
  for(const t of Object.keys(themeInfo)){const a=item.items.filter(x=>x.theme===t);if(a.length)skill.append(el("div","skill-row",name(t)+" · "+a.filter(x=>x.first).length+"/"+a.length+" без подсказок с первой попытки"))}
}
function metric(n,label){let d=el("div","metric");d.append(el("strong","",String(n)),el("span","",label));return d}
function historyView(){
  show("history");const items=history.flatMap(x=>x.items||[]);
  const thematic=items.filter(x=>x.theme!=="personal"), good=thematic.filter(x=>x.first).length;
  $("history-metrics").replaceChildren(metric(history.length,"Занятий"),metric(items.length,"Задач разобрано"),metric(thematic.length?Math.round(good/thematic.length*100)+"%":"—","С первой попытки (темы)"));
  const s=$("skill-list");s.replaceChildren();
  for(const t of Object.keys(data.themes)){let x=stats(t),row=el("div","skill-row"),bar=el("div","skill-bar"),fill=el("i");fill.style.width=(x.total?100*x.correct/x.total:0)+"%";bar.append(fill);row.append(el("span","",name(t)),bar,el("span","muted small",x.total?x.correct+"/"+x.total:"Нет задач"));s.append(row)}
  const list=$("history-list");list.replaceChildren();
  if(!history.length)list.append(el("p","muted","Здесь появятся результаты после первого занятия."));
  for(const h of history.slice(0,15)){let row=el("div","history-row");row.append(el("span","",h.mode==="today"?"Тренировка дня":name(h.mode)),el("span","muted small",new Date(h.date).toLocaleDateString("ru-RU")+" · "+h.items.length+" задач"));list.append(row)}
}
function leave(view){if(session&&!confirm("Завершить тренировку и сохранить разобранные задачи?"))return;if(session)end(false);if(view==="history")historyView();else {home();show("home")}}
$("nav-home").onclick=()=>leave("home");$("nav-history").onclick=()=>leave("history");$("back").onclick=()=>leave("home");$("summary-home").onclick=()=>leave("home");
$("start-daily").onclick=()=>start("today",duration);
$("pause").onclick=()=>{if(!session)return;updateClock();session.paused=!session.paused;$("pause").textContent=session.paused?"Продолжить":"Пауза";$("feedback").textContent=session.paused?"Занятие на паузе.":solved?"Задача разобрана.":"Выбери ход.";};
$("hint").onclick=()=>{if(!session||session.paused||solved)return;hintUsed=true;$("hint-text").textContent=(step?current.theme==="mate2"?"Перебери шахи и поля короля.":"Конь одновременно атаковал короля и тяжёлую фигуру.":current.hint);$("hint-text").hidden=false};
$("reveal").onclick=reveal;$("next").onclick=()=>{if(!session||session.paused||!solved)return;session.idx++;nextPuzzle()};
$("finish").onclick=()=>end();$("promo-cancel").onclick=()=>$("promotion").close();
$("export").onclick=()=>{const blob=new Blob([JSON.stringify({version:1,history},null,2)],{type:"application/json"}),url=URL.createObjectURL(blob),a=el("a");a.href=url;a.download="chess-training-progress.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
async function boot(){
 try{
  const response=await fetch("training.json",{cache:"no-cache"});if(!response.ok)throw Error("HTTP "+response.status);data=await response.json();
  if(!data.puzzles?.length)throw Error("Нет задач");
  const p=new URLSearchParams(location.search),n=Number(p.get("minutes"));
  if([5,10,15,30].includes(n))duration=n;
  home();show("home");
  const t=p.get("theme"),mode=t==="personal"&&data.personal.length?"personal":data.themes[t]?t:"today";
  if(p.get("start")==="1")start(p.get("session")==="today"?"today":mode,duration,p.get("focus"));
 }catch(err){$("loading").textContent="Не удалось загрузить тренировки. Обнови страницу позже. "+err.message;show("loading")}
}
boot();
