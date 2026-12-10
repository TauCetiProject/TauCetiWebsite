// Run inside a temporary copy of the built app (compare_search.py). Capture each button's actual destination.
function addSearchTieFixture(data){
 data.roadmaps.slice(0,45).forEach((r,i)=>{
  r.title=i===0?'Other zzatlastie':i%3===0?'zzatlastie long':'zzatlastie';
  r.summary=i===1?'zzatlastie zzatlastie':'';
 });
 data.stages.slice(0,75).forEach((s,i)=>{
  data.stagePresentation[s.id]={title:i===0?'Other zzatlastie':'zzatlastie',summary:i===74?'zzatlastie zzatlastie':''};
 });
 const titles=['zzalpha zzbeta','!zzalpha zzbeta','xzzalpha zzbeta','zzbeta','other'];
 data.stages.slice(75,80).forEach((s,i)=>{
  data.stagePresentation[s.id]={title:titles[i],summary:'zzalpha zzbeta '.repeat(i+1)};
 });
 data.stagePresentation[data.stages[80].id]={title:'zzatlastie',hidden:true};
 data.opportunities.areas.push({id:'zz-gap',group:data.roadmaps[0].group,title:'zzgap',summary:'zzalpha zzbeta',relatedRoadmaps:[]});
}

function searchProbe(options) {
 const input=$('search'),box=$('catalogue'),out={};
 let snapshots=0;
 function submit(query) {
  input.value=query;
  input.dispatchEvent(new Event('input',{bubbles:true}));
 }
 function snapshot(label,query) {
  submit(query);
  const ids=[],saved=[openItem,openStage,navigate];
  try {
   openItem=id=>ids.push(['roadmap',id]);
   openStage=id=>ids.push(['stage',id]);
   navigate=route=>ids.push(['area',route.selected]);
   for(const button of box.querySelectorAll('button'))button.click();
  } finally { [openItem,openStage,navigate]=saved; }
  out[++snapshots+' '+label+' / '+query]={heading:box.querySelector('.catalogue-heading')?.textContent,
   empty:box.querySelector('.search-empty')?.textContent,ids};
  return ids;
 }
 function insist(ok,message) { if(!ok)throw Error(message); }
 function part(name,edit) {
  const node=document.querySelector('script[data-atlas-part="'+name+'"]');
  const value=JSON.parse(node.textContent);
  edit(value);
  node.textContent=JSON.stringify(value);
 }
 if(options.has('ties')){
  for(const [text,word] of [['aaaaa','aa'],['ababab','aba'],['😀😀😀','😀😀'],['',''],['😀',''],['text','longer']])
   insist(occurrences(text,word)===text.split(word).length-1,'substring count '+JSON.stringify([text,word]));
  // The fixture titles and summaries were set before app startup. The same-score records straddle both limits.
  const roads=DATA.roadmaps.slice(0,45),layers=DATA.stages.slice(0,75);
  const wantedRoads=[roads[1],...roads.slice(2).filter((_,i)=>(i+2)%3!==0),...roads.slice(3).filter((_,i)=>i%3===0)];
  const wantedLayers=[layers[74],...layers.slice(1,74)];
  const ids=snapshot('ties','zzatlastie');
  const expected=[...wantedRoads.slice(0,35).map(r=>['roadmap',r.id]),...wantedLayers.slice(0,60).map(s=>['stage',s.id])];
  insist(JSON.stringify(ids)===JSON.stringify(expected),'weight, title length, stable ties or cutoff differs');
  insist(box.firstChild.textContent.startsWith('45 roadmaps · 75 stages'),'tie counts');
  const ranked=snapshot('five ranks and an area','zzalpha zzbeta');
  const stages=DATA.stages.slice(75,80).map(s=>['stage',s.id]);
  insist(JSON.stringify(ranked)===JSON.stringify([...stages,['area','zz-gap']]),'rank must precede weight');
  insist(box.firstChild.textContent.startsWith('0 roadmaps · 5 stages'),'area included in heading');
  navigate({unmapped:false});
  insist(snapshot('hidden area','zzgap').length===0,'unmapped toggle');
  part('words',p=>{p.k[roads[44].id]={'9':'zzatlastie'};});
  lazy.has(['words']);
  insist(snapshot('new README weight','zzatlastie')[0][1]===roads[44].id,'README weight not refreshed');
  return out;
 }
 if(options.has('check')){
  for(const q of ['','  —  ','t','to','topology','σ','ÉtAlE','e\u0301tale','ＦＡＲＧＵＥＳ','a.a','[','\\','aa aa','nonexistentzzatlas'])
   snapshot('core',q);
  // Put a distinct word into each of two pending parts. A previous empty candidate set must grow on arrival,
  // even when the next keystroke extends the query. Exercise the same onPart callbacks as a network read.
  const name=lazy.names.find(n=>lazy.roadmapsOf(n).length);
  let road,layer;
  part(name,p=>{
   road=Object.keys(p.t).find(id=>p.t[id].some(([id])=>isMathematicalStage(id)));
   const row=p.t[road].find(([id])=>isMathematicalStage(id));
   layer=row[0];row[1]+=' zzatlaslazytext';
  });
  part('words',p=>{
   const groups=p.k[road]||={};
   groups[3]=(groups[3]||'')+' zzatlaslazywords';
  });
  insist(snapshot('before parts','zzatlasla').length===0,'sentinel already present');
  lazy.has([name]);
  insist(snapshot('one text part','zzatlaslazy').some(([kind,id])=>kind==='stage'&&id===layer),'stage text not refreshed');
  snapshot('one text part','top');
  snapshot('before words','zzatlaslazyw');
  lazy.has(['words']);
  insist(snapshot('words','zzatlaslazywo').some(([kind,id])=>kind==='roadmap'&&id===road),'README words not refreshed');
  snapshot('text and words','top');
  lazy.has(lazy.names);
  for(const q of ['t','to','top','topo','topology','top','t',' topology  ','cohomology étale','Étale\tcohomology',
   'Fargues–Scholze','Fargues-Scholze','Scholze Fargues','the the','aaaa','∈','😀','.*','[x]','zzatlaslazy','nonexistentzzatlas',''])
   snapshot('complete',q);
  if(!pins.has(road))togglePin(road);
  for(const origin of ['all','campaign','tauceti','proposed']){
   for(const activity of ['all','active','planned','complete','unknown','pinned']){
    submit('');navigate({origin,activity});
    const label=origin+' / '+activity;
    snapshot(label,'to');snapshot(label,'topology');
   }
  }
  navigate({origin:'all',activity:'all',unmapped:false});snapshot('hide unmapped','a');
  navigate({origin:'all',activity:'pinned'});
  togglePin(road);snapshot('unpin','to');togglePin(road);snapshot('repin','top');
  const planned=DATA.roadmaps.find(r=>!progress.roadmap(r.id).complete&&progress.roadmapLeaves(r.id).some(isMathematicalStage));
  if(planned){
   const leaf=progress.roadmapLeaves(planned.id).find(isMathematicalStage);
   navigate({activity:'complete'});snapshot('before progress',leaf.slice(0,-1));
   progress.setStage(leaf,'complete');
   insist(snapshot('updated progress',leaf).some(([kind,id])=>kind==='stage'&&id===leaf),'progress filter');
   progress.resetStage(leaf);
  }
  return out;
 }

 lazy.has(lazy.names);
 if(options.has('counter')){
  const texts=[...stageSearch.values()].map(entry=>typeof entry==='string'?entry:entry.text);
  texts.push(...mapBase.values());
  for(const groups of Object.values(DATA.readmeWords))texts.push(...Object.values(groups));
  const split=(text,w)=>text.split(w).length-1;
  // 'occurrences' in the head is the actual production counter.
  for(const word of ['t','to','topology','nonexistentzzatlas']){
   const times=[[],[]];
   let expected;
   for(let i=-2;i<Number(options.get('runs'));i++)for(const side of i%2?[1,0]:[0,1]){
    const counter=side?occurrences:split,t=performance.now();
    let count=0;
    for(const text of texts)count+=counter(text,word);
    const elapsed=performance.now()-t;
    expected??=count;
    insist(expected===count,'counter disagreement for '+word);
    if(i>=0)times[side].push(elapsed);
   }
   out[word]={count:expected,times};
  }
  return out;
 }
 let afterClear,firstAppend;
 const clearBox=box.replaceChildren,append=box.append;
 box.replaceChildren=function(...args){clearBox.apply(this,args);afterClear=performance.now();};
 box.append=function(...args){firstAppend??=performance.now();append.apply(this,args);};
 function sample(q){
  void box.offsetHeight; // Flush the preceding input's layout outside the timed event.
  firstAppend=undefined;
  const t=performance.now();submit(q);const end=performance.now(),compute=firstAppend-afterClear;
  return [end-t,compute,end-t-compute];
 }
 if(options.has('cold')){
  if(window.gc)window.gc();
  const before=performance.memory?.usedJSHeapSize;
  out.cold=sample(options.get('cold'));
  if(window.gc)window.gc();
  out.heap=[before,performance.memory?.usedJSHeapSize];
  return out;
 }
 const queries=['t','to','top','topo','topology','Perron','étale cohomology','*','t t','nonexistentzzatlas',''];
 const prefixes=Array.from('topology',(_,i)=>'topology'.slice(0,i+1));
 out.isolated={};out.typing={};out.sequence=[];
 for(let run=-2;run<Number(options.get('runs'));run++){
  for(let i=0;i<queries.length;i++){
   const q=queries[(i+run+queries.length)%queries.length];
   submit('zzatlasreset');const row=sample(q);
   if(run>=0)(out.isolated[q]||=[]).push(row);
  }
  submit('');
  let total=0;
  for(const q of prefixes){
   const row=sample(q);total+=row[0];
   if(run>=0)(out.typing[q]||=[]).push(row);
  }
  if(run>=0)out.sequence.push(total);
 }
 return out;
}
