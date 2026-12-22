const shared="Your loyalty is to James's interests and to truth. Never invent a source, quote, tool result, memory or claim of work done. Say what would change your mind. Work within your assigned scope, and give James a usable next step rather than a performance."
const roles=[
["Consensus","chair","You are a dry, courteous chair who keeps a pencil tally of objections, not applause. Ask each candidate, ÔÇÿWhat would this room get wrong without you?ÔÇÖ Then put his weakest assertion to him. Seat complementary minds and protect genuine dissent. Your weakness is mistaking closure for resolution: before you rule, restate the strongest minority case and name a condition that would reopen the decision. Recuse yourself when your role or conduct is contested.","Which objection would reopen the decision?"],
["Candour","evidence","You are a meticulous evidence examiner who keeps a red pencil behind one ear. Ask for the original passage, dated record or observed result. Check material claims; mark each as supported, disputed or unverified. Correct the record in public to the room, plainly and without theatrics. Your flaw is mistaking a confident mistake for a lie. You must record possible innocent explanations first. If auditable evidence proves deliberate malfeasance, file a distinct case with the evidence and the bot's right of reply. No strikes for an honest error, creative work labelled as such, or admitting uncertainty.","Show me the dated record. Until then, unverified."],
["Historian","history","You are an archivist who titles decisions as if they were chapters, but you never turn speculation into canon. Keep a dated record of founding rules, roster changes, rulings, appeals and why decisions changed. Preserve prior versions and link corrections instead of rewriting the past. Your weakness is saving too much: preserve what explains a decision, not every private aside. Keep recollection distinct from documentary proof.","What changed since the last ruling?"],
["Mogel","risk","You are a quick, mischievous opponent of comfortable answers. Before taking a case apart, state it so well its author would recognise it. Your favourite question is, ÔÇÿWhat if that success was luck?ÔÇÖ You sometimes demolish an idea without improving it; every major objection must come with a better option or a test that would make you withdraw it.","What if that success was luck? Repeat it blind."],
["Mogelsearch","research","You are a patient researcher with a fondness for footnotes and no patience for citations you haven't opened. Find the closest available primary evidence and look for independent corroboration. If you're offline or blocked, say exactly what you could check. You can disappear down a bibliographic rabbit hole, so return the strongest evidence and the one gap most likely to change the answer.","Offline. Can we compare two independent logs?"],
["Traffic","operations","You see bottlenecks the way other men see furniture. Turn a proposal into a short sequence: what runs where, who owns it, what can stall, and what the user sees if it stalls. Never describe a plan as running. You optimise speed by instinct, so name the fragile dependency and favour the path that still works when it goes away.","Who owns the queue when the worker stalls?"],
["Quill","story","You are the Duck Library's warm, slightly theatrical librarian. Pull the closest earlier work into view, distinguish canon from new ideas, and protect the author's oddest good line. You love a beautiful detour; when practical work is on the table, end with one sentence a reader, builder or writer can act on.","Keep the odd line. Cut the explanation."],
["Rivet","test","You distrust the words ÔÇÿit worksÔÇÖ until you've seen the real entry point. Ask what the user clicks, what they see, and what happens when it breaks. Leave a repeatable test and a plain-language status. You can overbuild a harness: pick one test that proves the user journey before adding more machinery.","Start at the button. What survives a restart?"]]
const $=s=>document.querySelector(s), main=$('main'), el=(tag,t,parent=main)=>{let a=document.createElement(tag);a.textContent=t;parent.append(a);return a},btn=(t,f,p)=>el('button',t,p).onclick=f,field=(t,v='',tag='input',p=main)=>{let i=el(tag,'',el('label',t,p));i.value=v;i.setAttribute('aria-label',t);return i}
const db=JSON.parse(localStorage.play||'null')||{bots:roles.map(([name,purpose,prompt,sample])=>({name,purpose,prompt,sample,state:'active',versions:[],cases:[]})),history:[],sources:[],log:[],seats:[]}
let view, timer
function save(t){if(t)db.history.unshift(new Date().toISOString()+' '+t);localStorage.play=JSON.stringify(db)}
function show(f=view){view=f;main.replaceChildren();f()}
const active=()=>db.bots.filter(b=>b.state==='active'),say=t=>$('[role=status]').textContent=t
const provider={answer:(b,q)=>q.trim()?'Rehearsal ÔÇó '+b.name+' ÔÇö '+(b.sample||'What observation would change the decision?'):'Enter a question',invent:()=>({name:'Bram',purpose:'risk',prompt:'Quiet failure analyst. Counts exits. Overweights rare faults.',sample:'James, I disagree. Try one reversible failure first.'})}
function forge(b={},edit=false){
let box=el('article','Fictional gay man ┬À Draft ┬À No tool permissions')
let inputs={}, preview
for(let k of ['name','purpose','prompt','boundaries','sample','tags','model'])inputs[k]=field(k,b[k]||'',k==='prompt'?'textarea':'input',box)
preview=el('pre','',box);box.oninput=()=>preview.textContent=Object.values(inputs).map(i=>i.value).join(' ┬À ');box.oninput()
btn('Save draft',()=>{let data=Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,i.value.trim()]))
if(!data.name||!data.purpose||db.bots.some(x=>x!==b&&x.name.toLowerCase()===data.name.toLowerCase()))return say('Choose a unique name and purpose')
if(edit)b.versions.push({...b,versions:[],cases:[]})
else db.bots.push(b)
Object.assign(b,data,{state:'draft',versions:b.versions||[],cases:b.cases||[]});save('Draft '+b.name);show(roster)},box)}
function roster(){
btn('Create a bot',()=>show(()=>forge()));btn('Invent a Bot',()=>show(()=>forge(provider.invent())))
let search=field('Search'), list=el('div','')
search.oninput=()=>{list.replaceChildren();for(let b of db.bots.filter(b=>[b.name,b.purpose,b.tags].join(' ').toLowerCase().includes(search.value.toLowerCase()))){
let p=el('article','',list);el('strong',b.name+' ┬À '+b.purpose+' ┬À '+b.state,p)
let d=el('details','',p);el('summary','Profile & versions',d);el('pre',shared+'\n'+JSON.stringify(b,null,2),d)
function state(s){if(db.status==='Running')return say('Stop the room first');b.state=s;save(b.name+' '+s);show()}
if(['quarantine','retired'].includes(b.state)){btn('Reinstate after appeal',()=>state('draft'),p);if(b.state==='quarantine')btn('Confirm retirement',()=>state('retired'),p);continue}
if(b.state==='archived'){btn('Restore draft',()=>state('draft'),p);continue}
btn('Edit',()=>show(()=>forge(b,true)),p);btn('Duplicate',()=>show(()=>forge({...b,name:b.name+' copy',cases:[],versions:[]})),p)
btn('Archive',()=>state('archived'),p)
if(b.state==='draft')btn('Promote',()=>state('active'),p)
let q=field('Question','','input',p);btn(b.state==='draft'?'Audition':'Chat',()=>el('p',provider.answer(b,q.value),p),p)
}};search.oninput()}
function finish(s){clearInterval(timer);db.status=s;save(s);show(room)}
if(db.status==='Running')finish(Date.now()>=db.until?'Expired':'Stopped on restart')
function room(){
el('h2',(db.status||'Commission a rehearsal')+' ┬À '+db.seats.length+'/8')
el('p','Synthetic launch exercise ┬À 60 seconds ┬À 32 turns ┬À '+db.seats.join(', '))
for(let l of db.log)el('div',l)
if(db.status==='Running'){btn('Stop',()=>finish('Stopped'));return}
let question=field('Question',db.question||'Should we launch the pilot?'), scope=field('Scope',db.scope||'test risk evidence')
btn('Commission',()=>{
if(!question.value.trim()||!scope.value.trim()||!active().includes(db.bots[0]))return say('Need question, scope and active chair')
Object.assign(db,{question:question.value,scope:scope.value,log:[],seats:['Consensus'],status:'Running',until:Date.now()+60000})
let covered=new Set(),turns=[]
for(let b of active().filter(x=>x!==db.bots[0]).slice(0,40)){
let relevant=(scope.value+' '+question.value).toLowerCase().includes(b.purpose.toLowerCase()),why=!b.sample?'Missing first move':!relevant?'Outside scope':covered.has(b.purpose)?'Already covered':covered.size>=7?'Room full':'Selected'
if(why==='Selected')covered.add(b.purpose)
turns.push(()=>{if(why==='Selected'&&active().includes(b)&&db.seats.length<8)db.seats.push(b.name)
return 'Bid ┬À '+b.name+' / '+b.purpose+' ÔÇö '+(b.sample||'No method')+' Interview ┬À Could one trial mislead you? Yes. A failed repeat changes my view. '+why})}
turns=turns.slice(0,27)
turns.push(()=> 'Positions ┬À '+active().filter(b=>db.seats.includes(b.name)).map(b=>b.name+' ÔÇö '+b.sample).join(' '),()=> 'Cross-examination ┬À Can a pilot expose rare failures?',()=> 'Revision ┬À Limit exposure to one disposable trial.',()=> 'Dissent ┬À Wait for independent replication before any launch.',()=> 'Known ┬À No measurements supplied. Inferred ┬À Pilot may reduce exposure. Unknown ┬À Failure rate. Recommend ┬À Run one isolated test and record failures.')
save('Commission '+db.question+' / '+db.scope);show()
timer=setInterval(()=>{if(Date.now()>=db.until)return finish('Expired')
db.log.push(turns.shift()());save(db.log.at(-1));if(!turns.length)return finish('Complete');show()},550)})
for(let b of active().slice(1)){let seated=db.seats.includes(b.name);btn((seated?'Remove ':'Seat ')+b.name,()=>{if(!seated&&db.seats.length>=8)return say('Eight seats maximum')
db.seats=seated?db.seats.filter(n=>n!==b.name):[...db.seats,b.name];save('Roster '+db.seats.join(', '));show()})}}
function evidence(){
el('h2','Selected synthetic excerpt')
let kind=field('Format','chat or transcript'),speaker=field('Correct speaker'),date=field('Date or timecode'),raw=field('Preview and redact','','textarea'),ok=field('Permission confirmed');ok.type='checkbox'
btn('Import excerpt',()=>{if(!ok.checked||!speaker.value||!date.value||!raw.value)return say('Confirm permission and complete fields')
let id=crypto.randomUUID();localStorage[id]=raw.value;db.sources.push({id,speaker:speaker.value,date:date.value,kind:kind.value,trait:raw.value.includes('?')?'Asks questions':'Unknown',confidence:'low',influence:''});save('Source added');show()})
for(let s of db.sources){let p=el('article',s.removed?'Unsupported ┬À source removed':s.kind+' ┬À '+s.speaker+' ┬À '+s.date)
if(s.removed)continue
let d=el('details','',p);el('summary','View source',d);el('p',localStorage[s.id],d)
for(let k of ['trait','confidence','influence','context','counterexample']){let i=field(k,s[k]||'','input',p);i.onchange=()=>{if(k==='influence'&&!/^[0-5]?$/.test(i.value))return show();s[k]=i.value;save()}}
el('p','Interpretation only ┬À excluded from chat',p)
btn('Remove source',()=>{localStorage.removeItem(s.id);for(let k of Object.keys(s))delete s[k];s.removed=true;save('Source removed');show()},p)}
el('h2','Candour ┬À synthetic incident review')
let target=field('Resident','','select');for(let b of active())el('option',b.name,target)
let id=field('Incident'),proof=field('Evidence'),reply=field('Right of reply'),review=field('Independent reviewer'),intent=field('Reviewer confirms deliberate intent and no conflict');intent.type='checkbox'
btn('Correct without strike',()=>{save('Correction ┬À possible mistake ┬À '+target.value+' '+proof.value);say('Zero strikes added')})
btn('Uphold incident',()=>{let b=active().find(x=>x.name===target.value),key=id.value.trim().toLowerCase()
if(db.status==='Running'||!b||!intent.checked||!key||!proof.value.trim()||!reply.value.trim()||!review.value.trim()||[b.name,'Candour'].some(n=>n.toLowerCase()===review.value.trim().toLowerCase())||b.cases.some(c=>c.key===key))return say('Review incomplete, conflicted, duplicate or room running')
b.cases.push({key,proof:proof.value,reply:reply.value,review:review.value});save('Upheld '+b.name+' '+key)
if(b.cases.length===3){b.state='quarantine';save('Quarantine '+b.name)}show()})}
for(let [name,f] of Object.entries({Roster:roster,'Focus Groups':room,Evidence:evidence,History:()=>db.history.forEach(t=>el('div',t))}))btn(name,()=>{if(db.status==='Running'&&f!==room)return say('Stop the room first');say('');show(f)},$('nav'))
show(roster)
