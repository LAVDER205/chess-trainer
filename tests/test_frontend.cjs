const {JSDOM}=require("jsdom");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const data=JSON.parse(fs.readFileSync("site/training.json","utf8"));
const html=fs.readFileSync("site/index.html","utf8");
const js=fs.readFileSync("site/app.js","utf8");
(async()=>{
 const dom=new JSDOM(html,{url:"https://example.test/?theme=defense&minutes=15&start=1",runScripts:"outside-only"});
 const w=dom.window;w.scrollTo=()=>{};w.confirm=()=>true;w.fetch=async()=>({ok:true,json:async()=>data});
 w.eval(js+'\nwindow.__test={get current(){return current},get session(){return session},get step(){return step},get history(){return history},start,move,adjustLevel};');
 await new Promise(r=>setTimeout(r,20));
 const t=w.__test,$=id=>w.document.getElementById(id);
 assert.equal($("session").hidden,false);
 assert.equal(w.document.querySelectorAll(".square").length,64);
 const first=t.current.answers[0];
 w.document.querySelector('[data-square="'+first.slice(0,2)+'"]').click();
 w.document.querySelector('[data-square="'+first.slice(2,4)+'"]').click();
 assert.match($("feedback").textContent,/Верно/);
 $("next").click();
 // Fast and accurate solves change difficulty mid-session, without a fixed count of tasks.
 for(let i=1;i<36;i++){
   t.move(t.current.answers[0]);
   if(t.step&&$("next").hidden){t.move(t.step.answers[0]);}
   assert.equal($("next").hidden,false);
   $("next").click();
 }
 assert.equal(t.session.level,4);assert.equal(t.session.items.length,36);
 assert.equal(new Set(t.session.items.map(x=>x.id)).size,36);
 if(data.personal.some(p=>p.theme==="defense"))assert.equal(t.session.items.filter(x=>x.personal).length>0,true);
 $("finish").click();assert.equal($("summary").hidden,false);
 assert.equal(t.history[0].endLevel,4);assert.ok(w.localStorage.getItem("lavder-chess-training-v1"));
 // Fast errors do not promote; low precision lowers difficulty.
 assert.equal(t.adjustLevel(2,Array(5).fill({level:2,first:false,seconds:1})),1);
 assert.equal(t.adjustLevel(1,Array(5).fill({level:1,first:false,seconds:1})),1);
 assert.equal(t.adjustLevel(2,Array(5).fill({level:2,first:true,seconds:120})),2);
 // Explicit multi-move exercise at a high level.
 t.start("mate2",15);
 t.session.level=3;
 // Force fresh selection through normal button transition.
 t.move(t.current.answers[0]);if(t.step&&$("next").hidden)t.move(t.step.answers[0]);$("next").click();
 const a=t.current.answers[0];assert.ok(t.current.continuations[a]);t.move(a);
 assert.ok(t.step);assert.equal($("next").hidden,true);
 t.move(t.step.answers[0]);assert.equal($("next").hidden,false);
 $("finish").click();
 if(data.personal.length){t.start("personal",10);
 assert.ok(t.current.source);assert.notEqual(t.current.theme,"personal");assert.ok($("source").textContent.includes("Из твоей партии"));
 t.move(t.current.answers[0]);assert.ok($("solution").textContent.includes("В партии было"));assert.ok($("solution").textContent.includes("Сравнение оценок"));
 $("finish").click();}w.close();
 console.log("PASS: browser logic, dynamic difficulty, >30 tasks, no duplicates, personal themes, full continuation and explanations");
})().catch(e=>{console.error(e);process.exit(1)});
