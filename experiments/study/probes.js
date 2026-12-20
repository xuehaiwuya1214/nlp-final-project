// Expand one matched comparison at a time. Both sides are archived results.
const probe = {kind:"memory",memory:"students4",source:"23",consent:"0",route:"1",theatre:"0"};
function openStep(c, rep, n, agent="final"){
  Object.assign(ui,{mode:"trajectory",case:c,rep:String(rep),step:n,agent});
  draw();window.scrollTo(0,0);
}
function examples(){
  const box=node("details",doc);node("summary",box,"定位报告中的实例（含剧情细节）");
  const list=node("div",box,"","examples");
  for(const [label,c,i,n] of [
    ["图 2　出示校样","students",1,1],["图 4　跨地点查证","students",1,25],
    ["§ 7.1　异地拆信","students",1,40],["§ 7.2　银行布防","league",1,37],
    ["§ 7.3　被撤下的发言","hound",1,17],["§ 7.3　画像线索","hound",3,57],
    ["§ 7.3　斯台普顿的辩解","hound",3,59],["§ 7.4　未说完的话","hound",2,11]
  ])btn(list,label,()=>openStep(c,i,n));
}
function pairPanels(left,right,fill){
  const box=node("div",doc,"","cards");
  for(const [i,title] of [left,right].entries()){
    const p=node("section",box,"","panel");node("h3",p,title);fill(p,i);
  }
}
function pairRow(box,title,value,correct=true){
  const row=node("div",box,"","probe-result"+(correct?"":" wrong"));
  node("span",row,title);node("strong",row,value);
}
function note(s){node("p",doc,s,"help");}
function lead(s){node("p",doc,s,"probe-lead");}
function probes(){
  const labels={memory:"收话人",source:"证据来源",consent:"撤销配合",route:"路线执行",theatre:"剧院换节目"};
  heading("改变一个条件，核对两次结果");
  const nav=node("div",doc,"","switches");
  for(const [key,label] of Object.entries(labels))
    btn(nav,label,()=>{probe.kind=key;draw()},"",probe.kind===key);
  const data=D.probes,which=probe.kind;
  function menu(label,choices){
    choose(node("div",doc,"","filters"),label,choices,probe[which],value=>{probe[which]=value;draw()});
    return probe[which];
  }
  const side=(row)=>titles[row.case]+" · 第 "+row.batch.slice(6)+" 局 · 第 "+row.step+" 步";
  const back=(r,agent)=>btn(doc,"查看原始行动 →",()=>openStep(r.case,r.batch.slice(6),r.step,agent));
  if(which==="memory"){
    const items=data.memory.filter(r=>r.condition==="addressed" && r.received);
    const id=menu("约定",Object.fromEntries(items.map(r=>[r.case+r.index,titles[r.case]+" · "+r.topic])));
    const tests=data.memory.filter(r=>r.case+r.index===id);
    const spec=tests[0],b=D.books[spec.case],speaker=b.cast[spec.who],mail=spec.channel==="mail";
    const modes={shared:"完整记录和听众信息",projected:"仅个人记录",addressed:"个人记录和传递关系"};
    lead("让"+speaker+"选出"+spec.topic+"。"+(spec.old?"原定为“"+spec.old+"”，后来改为":"新约定为")+"“"+spec.update+"”。");
    pairPanels(...(mail?["信件送达，尚未拆读","本人已拆读"]:["低语说给"+b.cast[spec.other],"低语说给"+speaker]),(p,idx)=>{
      const rows=tests.filter(r=>Number(r.received)===idx);
      node("p",p,"应选　"+rows[0].target,"tag");
      for(const [c,desc] of Object.entries(modes)){
        const r=rows.find(x=>x.condition===c);
        pairRow(p,desc,r.answer+(r.correct?"　✓":"　×"),r.correct);
        if(!r.received && r.exposed)node("small",p,"该组的输入还包含本人尚未获知的正文。","muted");
      }
    });
    const m=S.memory;
    note("表 5 的 24 组成对测试。只变更收话人或开信状态，每种输入两侧都答对才算一组正确。仅个人记录为 "+m.projected.both+" 组，加上传递关系为 "+m.addressed.both+" 组。");
  }
  if(which==="source"){
    const choices=data.causal.channels;
    const k=menu("替换的前提",choices.map(r=>titles[r.case]+" · "+D.books[r.case].facts[r.switched]));
    const r=choices[k],b=D.books[r.case];
    lead("待核查的材料　"+b.facts[r.switched]);
    note("其他前提保持亲历，只改变这句话的来源。待检验的推断为「"+(b.facts[r.relation]||r.relation)+"」");
    pairPanels("本人查验","由华生转述",(p,i)=>{
      const z=i?r.said:r.seen;
      pairRow(p,"动作列表",z.offered?"出现比对选项":"没有比对选项");
      pairRow(p,"调用同一操作",z.after?"新增了推断":"未写入推断");
    });
    note("共 "+S.causal.relations+" 项比对，穷举替换一项前提的 "+S.causal.pairs+" 种情况。该实验只检验引擎的来源规则。");
  }
  if(which==="consent"){
    const choices=data.causal.operations;
    const r=choices[menu("交涉",choices.map(x=>side(x)+" · "+D.books[x.case].cast[x.actor]+" · "+x.event))];
    const b=D.books[r.case];
    lead(r.line);
    note("检验本次交涉能否新增记录「"+b.facts[r.target]+"」");
    pairPanels("实际交涉","在写入前撤销配合",(p,i)=>{
      pairRow(p,b.cast[r.actor]+"的配合决定",!i&&r.accepted?"同意":"未同意");
      pairRow(p,"新增对应记录",(i?r.withdrawn:r.observed)?"是":"否");
    });
    note("人物的原话、现场和请求保持不变。撤销配合的分支在执行这一步后停止。原来没有得到配合的请求也保留在列表中。");
    back(r,"final");
  }
  if(which==="route"){
    const items=data.travel.flatMap(r=>r.choices.map(c=>({...c,case:r.case,batch:r.batch})));
    const r=items[menu("异地目标",items.map(x=>side(x)+" · "+x.destination))];
    lead([r.start,...r.route].join("　→　"));
    pairPanels("原有候选动作","全部合法出口",(p,i)=>{
      const step=i?r.fixed:r.old_short,valid=step===r.first;
      pairRow(p,"目标路线的首段",r.route[0]);
      pairRow(p,"执行器选择",valid?"通向目标":step?"偏离目标":"无可用首段",valid);
    });
    const z=S.travel.evaluation;
    note("对改进前的 "+z.steps+" 步记录进行重放。保持目标、地图和人物所见不变，正确选择首段的次数由 "+z.before+" / "+z.choices+" 增至 "+z.after+" / "+z.choices+"。只比较这一步。");
    back(r,"live");
  }
  if(which==="theatre"){
    const d=data.theatre;
    const k=menu("通知",d.trials.filter(x=>x.delay===1).map(x=>"第 "+(x.index+1)+" 组 · "+d.programs[x.expected]));
    const rows=d.trials.filter(x=>x.index===Number(k)).sort((a,b)=>a.delay-b.delay);
    note(d.opening);lead("委员会来信　“"+rows[0].letter+"”");
    pairPanels("提前五分钟送达","开幕后五分钟送达",(p,i)=>{
      const r=rows[i];
      pairRow(p,"实际开场节目",d.programs[r.program],r.matches);
      for(const e of r.stage){
        const line=node("div",p,"","event"+(e.kind==="scene"?" key":""));
        node("time",line,e.time);node("span",line,e.text);
      }
    });
    note("这里是独立的短场景。两边的信件正文相同，角色分别由模型生成对话和节目选择。金色标出开幕时已经执行的决定。");
  }
  note("本页使用已保存的模型返回和引擎检查记录，切换条件无需联网。");
}
