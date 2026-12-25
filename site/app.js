"use strict";
const $=id=>document.getElementById(id);
const themeInfo={
 defense:["♖","Замечай угрозы и уводи атакованные фигуры."],
 hanging:["♗","Находи взятия, после которых фигуру не отберут обратно."],
 fork:["♞","Шах конём с одновременной атакой тяжёлой фигуры."],
 lines:["♜","Смотри вдоль диагоналей, горизонталей и вертикалей."],
 mate1:["♛","Находи решающий шах за один ход."],
 mate2:["♚","Рассчитывай все ответы противника."],
 personal:["↻","Повтори критические позиции своих завершённых партий."]
};
const glyph={k:"♚",q:"♛",r:"♜",b:"♝",n:"♞",p:"♟"};
const names={k:"король",q:"ферзь",r:"ладья",b:"слон",n:"конь",p:"пешка"};
const files="abcdefgh";
let data, duration=15, session=null, tick=null, selected=null, displayed={}, lastMove="", hintUsed=false, attempted=false, solved=false, current=null, wrong=false, finished=0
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
function level(t){const s=stats(t);return s.total>=12&&s.correct/s.total>=.75?2:1}
function home(){
  const desc=data.daily.sample_errors? "Акцент по последнему отчёту — "+name(data.daily.theme).toLowerCase()+".": "Начни с базовой тактики и защиты фигур.";
  $("daily-desc").textContent=desc+" В подборке тематические задачи и, если доступны, позиции из твоих партий.";
  $("daily-topics").replaceChildren(...data.daily.topics.map(t=>el("span","chip",name(t))));
  const stamp=data.daily.report_timestamp;
  $("data-date").textContent=stamp?"Источник подбора: отчёт "+new Date(stamp).toLocaleString("ru-RU",{timeZone:"Europe/Moscow",dateStyle:"medium",timeStyle:"short"})+" МСК · тема выбрана эвристически":"Отчёт ещё не получен · базовая подборка";
  const dur=$("duration");dur.replaceChildren();
  for(const n of [5,10,15,30]){const b=el("button",n===duration?"selected":"",n+" мин");b.setAttribute("aria-pressed",n===duration);b.onclick=()=>{duration=n;home()};dur.append(b)}
  const grid=$("themes");grid.replaceChildren();
  for(const [t,[icon,desc]] of Object.entries(themeInfo)){if(t==="personal"&&!data.personal.length)continue;
    const b=el("button","theme");b.append(el("span","symbol",icon),el("strong","",name(t)),el("p","",desc),el("span","launch",duration+" мин →"));b.onclick=()=>start(t,duration);grid.append(b)}
}
function choose(mode,n,requested){
  const random=rng(day()+"|"+mode+"|"+history.length+"|"+n);
  const recent=new Set(history.slice(0,8).flatMap(h=>(h.items||[]).map(x=>x.id)));
  const pools={};
  for(const t of Object.keys(themeInfo)){
    let arr=t==="personal"?data.personal:data.puzzles.filter(p=>p.theme===t&&p.level===level(t));
    pools[t]=[...shuffle(arr.filter(p=>!recent.has(p.id)),random),...shuffle(arr.filter(p=>recent.has(p.id)),random)];
  }
  let out=[],themes=mode==="today"?data.daily.topics:[mode];
  if(requested&&data.themes[requested]&&mode==="today")themes=[requested,...themes.filter(t=>t!==requested)].slice(0,3);
  const thematic=themes.length?themes:["defense"];
  // Plan 80% thematic, 20% personal when available; repetition only after pool is exhausted.
  const amount=Math.max(5,n*2);
  for(let i=0;i<amount;i++){
    let t=mode==="today"?(i%5===4&&pools.personal.length?"personal":thematic[i%4===0||i%4===1?0:(i%4-1)%thematic.length]):mode;
    if(!pools[t]?.length)t=thematic.find(x=>pools[x]?.length)||Object.keys(pools).find(x=>pools[x].length);
    if(!t)break;
    out.push(pools[t].shift());
  }
  return out;
}
function start(mode,n,requested){
  if(session&&!confirm("Завершить текущее занятие и начать новое?"))return;
  if(session)end(false);
  const bank=choose(mode,n,requested);
  if(!bank.length){alert("Для этой темы пока нет задач.");return}
  session={mode,minutes:n,bank,idx:0,left:n*60000,last:Date.now(),paused:false,items:[],started:new Date().toISOString()};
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
  if(session.idx>=session.bank.length||(!session.left&&session.idx>0)){end();return}
  current=session.bank[session.idx]; selected=null;lastMove="";hintUsed=false;attempted=false;solved=false;wrong=false;
  displayed=parseFen(current.fen);$("counter").textContent="Задача "+(session.idx+1);
  $("topic").textContent=name(current.theme);$("difficulty").textContent=current.theme==="personal"?"Позиция из партии":current.level===2?"Усложнённая":"Базовая";
  $("prompt").textContent=current.prompt;
  $("source").replaceChildren();
  if(current.source&&/^https:\/\/www\.chess\.com\/game\/live\/\d+$/.test(current.source)){
    const a=el("a","","Исходная партия · ход "+current.move);a.href=current.source;a.target="_blank";a.rel="noopener noreferrer";$("source").append(a);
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
    if(selected&&current.legal.some(m=>m.slice(0,4)===selected+sq))b.classList.add("target");
    if(p){const piece=el("span","piece "+(p===p.toUpperCase()?"white":"black"),glyph[p.toLowerCase()]);b.append(piece)}
    if(x===0)b.append(el("span","coord rank",r));if(y===7)b.append(el("span","coord file",files[f]));
    b.onclick=()=>clickSquare(sq);board.append(b);
  }
}
function clickSquare(sq){
  if(!session||session.paused||solved)return;
  const p=displayed[sq],white=current.fen.split(" ")[1]==="w";
  if(selected===sq){selected=null;renderBoard();return}
  if(selected){const possible=current.legal.filter(m=>m.slice(0,4)===selected+sq);if(possible.length===1){move(possible[0]);return}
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
  session.items.push({id:current.id,theme:current.theme,first,result,level:current.level,hint:hintUsed});finished++;
}
function move(m){
  if(!session||session.paused||solved||!current.legal.includes(m))return;
  const correct=current.answers.includes(m);const fb=$("feedback");
  if(correct){record(!attempted&&!hintUsed,"solved");attempted=true;solved=true;applyUci(m);fb.className="feedback good";fb.textContent=current.theme==="personal"?"Совпало с рекомендацией Stockfish!":"Верно!";showSolution(m);return}
  attempted=true;wrong=true;
  if(current.theme==="personal"){fb.className="feedback bad";fb.textContent="Это не сохранённая рекомендация движка. Ход может быть допустимым или сильным; попробуй ещё либо открой ответ."}
  else {fb.className="feedback bad";fb.textContent="Этот ход не выполняет условие задачи. Попробуй ещё раз."}
  selected=null;renderBoard();
}
function showSolution(m){
  const sol=$("solution"),san=current.answer_san[m]||"";
  sol.replaceChildren(el("strong","",san),el("p","",current.explanation));
  if(current.lines[m])sol.append(el("p","","Пример продолжения: "+current.lines[m]));
  sol.hidden=false;$("hint").hidden=true;$("reveal").hidden=true;$("next").hidden=false;
  $("next").textContent=session.left<=0||session.idx+1>=session.bank.length?"Завершить занятие →":"Следующая задача →";
}
function reveal(){
  if(!session||session.paused||solved)return;
  const m=current.answers[0];record(false,"revealed");attempted=true;solved=true;applyUci(m);
  $("feedback").className="feedback";$("feedback").textContent="Разберём решение. Попробуй запомнить идею, а не только ход.";showSolution(m)
}
function end(render=true){
  if(!session)return;
  updateClock();
  const elapsed=Math.round((session.minutes*60000-session.left)/1000);
  const item={date:new Date().toISOString(),mode:session.mode,minutes:session.minutes,elapsed,items:session.items};
  if(item.items.length){history.unshift(item);persist()}
  session=null;current=null;clearInterval(tick);tick=null;
  if(!render)return;show("summary");
  const total=item.items.length,correct=item.items.filter(x=>x.first).length,solvedN=item.items.filter(x=>x.result==="solved").length;
  $("summary-text").textContent=total?"Разбери ошибки без спешки. Результат — это обратная связь, а не оценка твоих способностей.":"Можно закончить занятие в любой момент и вернуться позже.";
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
$("hint").onclick=()=>{if(!session||session.paused||solved)return;hintUsed=true;$("hint-text").textContent=current.hint;$("hint-text").hidden=false};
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
