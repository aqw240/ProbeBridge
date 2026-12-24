'use strict';
const $ = id => document.getElementById(id);
const D = JSON.parse($('data').textContent);
const {channels:rows,solver:S,verification:V,transform:T,rules:R}=D;
const fmt=(n,d=3)=>n==null?'—':Number(n.toFixed(d)).toFixed(d);
const pair=p=>'('+p.map(x=>fmt(x)).join(', ')+')';
const sideName=s=>s==='top'?'顶面':'底面';
const short={OK:'可保留',WRONG_NET:'错网',MISS:'悬空',FACE:'面不符',MARGIN:'余量不足',KEEP_OUT:'禁入区',ADJACENT:'邻盘风险',MASK:'阻焊未知',NOT_TEST:'未批准',HOLE:'孔中心',SPECIAL:'特殊盘'};
const action={KEEP:'保留',REWIRE:'换线',DRILL:'新孔',NONE:'未覆盖'};
const color={KEEP:'#60e6bb',REWIRE:'#ffbe62',DRILL:'#78b5ff',NONE:'#ff7078'};
const mode=r=>r.selected?.action||'NONE';
const desc={REUSE:'可沿用原针表',MODIFY:'需改针 · 原针表不可直接沿用',BLOCKED:'拦截 · 方案不完整或复核失败',REVIEW:'需复核 · 搜索尚未证实最优'};
const risky=rows.filter(r=>r.hit.code!=='OK'), changed=rows.filter(r=>mode(r)!=='KEEP');
let current=risky.find(r=>r.hit.code==='WRONG_NET') || risky[0] || changed[0] || rows[0];
let planned=false,face=current.probe.side,zoom=1,dx=0,dy=0;
const byId=new Map(D.new.pads.map(p=>[p.uid,p]));
function node(parent,tag,text,cls=''){
  const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;
  parent.append(e);return e;
}
function stat(n,label,help,cls){
  const div=node($('stats'),'div','');
  node(div,'strong',n,cls);node(div,'span',label);node(div,'small',help);
}
function count(a){return rows.filter(r=>mode(r)===a).length}
$('files').textContent=D.old.file+'  →  '+D.new.file;
$('gate').textContent=desc[D.status];$('gate').className=D.status;$('face').value=face;
document.title='针桥 · '+D.new.file+' · '+D.status;
stat(risky.length+' / '+rows.length,'原针异常',risky.filter(r=>r.hit.code==='WRONG_NET').length+' 个错网 · '+rows.filter(r=>r.hit.code==='MARGIN').length+' 个余量不足',risky.length?'bad':'good');
stat(S.covered+' / '+S.required,'必测覆盖','顺序贪心 '+S.greedy_required+' / '+S.required+' · '+(S.optimal?'已证最优':'上界 '+S.upper_required),S.covered===S.required?'good':'bad');
stat(count('KEEP')+count('REWIRE'),'沿用旧孔',count('KEEP')+' 个原针保留 · '+count('REWIRE')+' 个换线','blue');
stat(count('DRILL'),'新开针孔',V.retire.length+' 个原针撤下 · '+count('NONE')+' 个未覆盖',count('DRILL')?'warn':'good');
const a=T.angle*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
function local([x,y]) {x-=T.tx;y-=T.ty;return [c*x+s*y,-s*x+c*y]}
function focus(r,scroll){
  current=r;
  if(face!==r.probe.side){face=r.probe.side;$('face').value=face}
  show();if(scroll)$('rows').querySelector('[aria-selected=true]')?.scrollIntoView({block:'nearest'});
}
function table(){
  const text=$('search').value.trim().toLowerCase(),filter=$('filter').value;
  const subset=rows.filter(r=>[r.probe.channel,r.probe.net,r.hit.ref,r.hit.actual,r.selected?.ref].join(' ').toLowerCase().includes(text)&&
    ({all:true,risk:r.hit.code!=='OK',change:mode(r)!=='KEEP',missing:!r.selected})[filter]);
  $('rows').replaceChildren();$('count').textContent=subset.length+' / '+rows.length+' 通道';
  $('empty').hidden=!!subset.length;
  for(const r of subset){
    const tr=node($('rows'),'tr','');tr.setAttribute('aria-selected',String(r===current));
    node(node(tr,'td',''),'button',r.probe.channel);
    node(tr,'td',r.probe.net,'mono').title=r.probe.net;
    node(node(tr,'td',''),'span',short[r.hit.code]||r.hit.code,'pill '+(r.hit.code==='OK'?'good':r.hit.code==='MARGIN'?'warn':'bad'));
    node(tr,'td',action[mode(r)],{KEEP:'good',REWIRE:'warn',DRILL:'blue',NONE:'bad'}[mode(r)]);
    tr.onclick=()=>focus(r,false);
  }
}
function info(){
  const r=current,p=r.probe,h=r.hit,o=r.selected;
  $('focus').textContent=p.channel+'  /  '+p.net+'　'+sideName(p.side)+(p.locked?' · 已锁定':p.required?' · 必测':' · 选测');
  const pad=byId.get(o?.pad||h.pad);
  $('id').textContent=pad?'新版 '+pad.uid+' · 行 '+pad.line+(pad.instance_line?' / 实例行 '+pad.instance_line:''):'新版无目标焊盘';
  const oldText=h.code==='WRONG_NET'?'原针实际落在 '+(h.actual||'无网络焊盘')+'，预期为 '+p.net+'。':
    h.code==='OK'?'原针在几何与网络检查中通过。':D.messages[h.code]+'。';
  const advise=!o?'无可分配的合格落点。'+r.reasons.map(k=>D.messages[k]).join('、')+'。':
    o.action==='REWIRE'?'将通道 '+p.channel+' 改接至旧孔 '+o.source+'，复核接线后再使用。':
    o.action==='DRILL'?'新开孔对准 '+o.ref+'，按原夹具坐标定位。':'保留原孔和接线。';
  $('advice').textContent=oldText+advise+(r.conflicts.length?' 与 '+r.conflicts.join('、')+' 存在候选冲突。':'');
  $('cards').replaceChildren();
  function card(title,body,hint){
    const div=node($('cards'),'div','');node(div,'b',title);node(div,'span',body,'mono');node(div,'small',hint)
  }
  card('原孔 · 夹具 mm',pair(p.at),'原版 '+r.original.ref+' · '+p.net);
  card('原针投影 · 新版 mm',pair(r.projected),'实际 '+(h.actual||'—')+'  /  '+(h.ref||'—')+' · 余量 '+fmt(h.margin)+' mm');
  card('建议落点 · 夹具 mm',o?pair(o.at):'—',o?'新版 '+pair(o.target)+' · '+o.ref+' · 余量 '+fmt(o.margin)+' mm':'需调整布板或测试约束，再次复核');
}
const svg=$('map');
const bounds=D.new.outline.map(local);
const limits=[...bounds,...D.new.pads.map(p=>local(p.at)),...rows.map(r=>r.probe.at)];
function range(i){let lo=Infinity,hi=-Infinity;for(const p of limits){lo=Math.min(lo,p[i]);hi=Math.max(hi,p[i])}return [lo,hi]}
const [x0,x1]=range(0),[y0,y1]=range(1);
const scale=Math.min(694/Math.max(x1-x0,1),346/Math.max(y1-y0,1));
const xy=([x,y])=>[400+(x-(x0+x1)/2)*scale,220-(y-(y0+y1)/2)*scale];
function el(root,tag,attrs={},text){
  const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
  if(text!=null)n.textContent=text;root.append(n);return n;
}
function map(){
  svg.replaceChildren();
  const defs=el(svg,'defs'),pattern=el(defs,'pattern',{id:'grid',width:21,height:21,patternUnits:'userSpaceOnUse'});
  el(pattern,'circle',{cx:2,cy:2,r:.95,fill:'#2b4953'});
  const marker=el(defs,'marker',{id:'arrow',viewBox:'0 0 8 8',refX:7,refY:4,markerWidth:5,markerHeight:5,orient:'auto-start-reverse'});
  el(marker,'path',{d:'M0 0 L8 4 L0 8Z',fill:'#ffe0a0'});
  el(svg,'rect',{width:800,height:450,fill:'url(#grid)'});
  const g=el(svg,'g',{transform:'translate('+(400+dx)+' '+(225+dy)+') scale('+zoom+') translate(-400 -225)'});
  if(bounds.length)el(g,'polygon',{points:bounds.map(xy).map(p=>p.join(',')).join(' '),fill:'#193e46',stroke:'#6aa8a4','stroke-width':1.7});
  for(const z of R.keepouts){
    if(![face,'both'].includes(z.side))continue;
    const [l,b,r,t]=z.rect,[x,y]=xy([l,t]);
    el(g,'rect',{x,y,width:(r-l)*scale,height:(t-b)*scale,fill:'#ff747832',stroke:'#ff8888','stroke-dasharray':'5 4'});
  }
  for(const p of D.new.pads){
    if(![face,'multi'].includes(p.side))continue;
    const [x,y]=xy(local(p.at)),w=scale*p.width,h=scale*p.height;
    const attrs={fill:p.drilled?'#102534':p.test?'#caa466':'#789d9a',stroke:p.drilled?'#8ca7a4':'#f6deb740','stroke-width':1.4,
      transform:'translate('+x+' '+y+') rotate('+(T.angle-p.angle)+')'};
    const e=p.shape==='ELLIPSE'?el(g,'ellipse',{...attrs,rx:w/2,ry:h/2}):
      el(g,'rect',{...attrs,x:-w/2,y:-h/2,rx:p.shape==='OVAL'?Math.min(w,h)/2:p.corner*scale,width:w,height:h});
    el(e,'title',{},p.ref+' · '+p.net+' · '+pair(p.at)+' mm');
    if(R.anchors.includes(p.ref)||R.anchors.includes(p.uid)){
      el(g,'path',{d:'M'+(x-6)+' '+y+'h12 M'+x+' '+(y-6)+'v12',stroke:'#a5c5c7'});
      el(g,'text',{x:x+17,y:y+4,fill:'#a5c5c7','font-size':12},p.ref);
    }
  }
  if(planned)for(const r of rows){
    if(r.probe.side!==face || !r.selected || mode(r)==='KEEP')continue;
    const [x,y]=xy(r.probe.at),[u,v]=xy(r.selected.at);
    el(g,'circle',{cx:x,cy:y,r:6,stroke:'#b0c4c8',fill:'none','stroke-dasharray':'2 2'});
    const d=Math.hypot(x-u,y-v);
    if(d>26){
      const vx=(u-x)/d,vy=(v-y)/d;
      el(g,'path',{d:'M'+(x+vx*9)+' '+(y+vy*9)+' Q'+((x+u)/2-vy*18)+' '+((y+v)/2+vx*18)+' '+(u-vx*17)+' '+(v-vy*17),
        stroke:'#fdd895','stroke-width':r===current?2.7:1.6,'stroke-dasharray':'5 4',fill:'none','marker-end':'url(#arrow)'});
    }
  }
  const labels=[];
  for(const r of [...rows].sort((l,r)=>Number(l===current)-Number(r===current))){
    const p=r.probe;if(p.side!==face)continue;
    const [x,y]=xy(planned&&r.selected?r.selected.at:p.at);
    const col=planned?color[mode(r)]:r.hit.code==='OK'?color.KEEP:r.hit.code==='MARGIN'?color.REWIRE:color.NONE;
    const group=el(g,'g',{class:'pick',tabindex:'0',role:'button','aria-label':p.channel+' '+p.net});
    group.onclick=()=>focus(r,true);group.onkeydown=e=>{if(e.key==='Enter')focus(r,true)};
    const mark=r===current;
    if(mark)el(group,'circle',{cx:x,cy:y,r:22,fill:col+'22',stroke:'#ffffff','stroke-width':1.6,'stroke-dasharray':'3 3'});
    el(group,'circle',{cx:x,cy:y,r:13,fill:'#112832d6',stroke:col,'stroke-width':2.8});
    const hit=planned?!!r.selected:r.hit.code==='OK';
    el(group,'path',{d:hit?'M'+(x-5)+' '+y+'h10 M'+x+' '+(y-5)+'v10':'M'+(x-4)+' '+(y-4)+'l8 8 m0 -8l-8 8',stroke:col,'stroke-width':2.1});
    let msg=p.channel+' '+p.net;
    if(msg.length>16)msg=msg.slice(0,15)+'…';
    const w=msg.length*8.7+16;
    const lx=Math.max(w/2+4,Math.min(796-w/2,x));
    let ly=y<=220?y-38:y+38;
    if(labels.some(([a,b,k])=>Math.abs(a-lx)<(k+w)/2+2&&Math.abs(b-ly)<26))ly=2*y-ly;
    if(ly<14||ly>432)ly=2*y-ly;
    if(rows.length<=30||mark||zoom>2){
      labels.push([lx,ly,w]);
      el(group,'rect',{x:lx-w/2,y:ly-12,width:w,height:24,rx:5,fill:mark?col:'#0f2731',stroke:col,'stroke-opacity':mark?1:.35});
      el(group,'text',{x:lx,y:ly+5,fill:mark?'#132a34':'#f3ffff','font-weight':600,'font-size':14,'text-anchor':'middle'},msg);
    }
    el(group,'title',{},p.channel+' · '+p.net+' / '+(planned?action[mode(r)]:D.messages[r.hit.code]));
  }
  $('scale').textContent='TOP VIEW · '+sideName(face)+' · '+fmt(zoom,1)+'×';
  $('legend').replaceChildren();
  const legend=planned?[[color.KEEP,'保留'],[color.REWIRE,'旧孔换线'],[color.DRILL,'新孔'],[color.NONE,'未覆盖']]:
    [[color.KEEP,'原针通过'],[color.REWIRE,'余量不足'],[color.NONE,'落点异常'],['#caa466','新版测试盘']];
  for(const [col,txt] of legend){
    const k=node($('legend'),'span','','key');const dot=node(k,'i','','dot');dot.style.setProperty('--color',col);node(k,'span',txt);
  }
}
function show(){map();table();info()}
function switchMode(next){
  planned=next;$('old').setAttribute('aria-pressed',String(!next));$('new').setAttribute('aria-pressed',String(next));map()
}
function magnify(s){const m=Math.max(1,Math.min(12,zoom*s));dx*=m/zoom;dy*=m/zoom;zoom=m;if(m===1)dx=dy=0;map()}
$('old').onclick=()=>switchMode(false);$('new').onclick=()=>switchMode(true);
$('plus').onclick=()=>magnify(1.45);$('minus').onclick=()=>magnify(1/1.45);
$('reset').onclick=()=>magnify(0);$('print').onclick=()=>window.print();
$('search').oninput=table;$('filter').onchange=table;
$('face').onchange=e=>{face=e.target.value;map()};
let drag;
svg.onpointerdown=e=>{if(!e.target.closest('.pick')){drag=[e.clientX,e.clientY,dx,dy];svg.setPointerCapture(e.pointerId)}};
svg.onpointermove=e=>{if(drag){const z=svg.getScreenCTM().a;dx=drag[2]+(e.clientX-drag[0])/z;dy=drag[3]+(e.clientY-drag[1])/z;map()}};
svg.onpointerup=svg.onpointercancel=()=>drag=null;
function note(text){node($('method'),'p',text,'muted')}
note('配准　'+R.anchors.join(' / ')+'　旋转 '+fmt(T.angle,2)+'°，平移 '+pair([T.tx,T.ty])+' mm，最大残差 '+fmt(T.residual,5)+' mm。两面均从 PCB 顶面俯视。');
note('接触　针尖直径 '+R.tip_diameter_mm+' mm，径向误差 '+R.tolerance_mm+' mm，最小针距 '+R.pitch_mm+' mm，最小新旧孔距 '+R.min_drill_mm+' mm，禁入区 '+R.keepouts.length+' 个。');
note('求解　'+S.candidates+' 个候选，'+S.edges+' 条冲突边，'+S.components+' 个独立分组，搜索 '+S.nodes+' 个节点。'+(S.optimal?'最优性仅限于本次离散候选集。':'达到节点上限，最优性未证实。'));
note('针表复读　'+V.checked+' 针，复核 '+V.pairs+' 对距离，最小针距 '+fmt(V.min_pitch_mm)+' mm，最小接触余量 '+fmt(V.min_margin_mm)+' mm。'+(V.valid?'已选针复核通过。':V.errors.join('；')));
note('原孔撤针　'+(V.retire.join('、')||'无')+'。未覆盖必测通道　'+(V.missing.join('、')||'无')+'。');
note('限制　只检查所选焊盘与显式约束。未核对元件高度、真实阻焊成品、接线通断或弹针行程。请先断电核线、试装复验。');
for(const w of new Set([...D.old.warnings,...D.new.warnings]))note(w);

// List the physical sockets once, even for cyclic rewirings or retired pins.
function buildSheet(){
  const complete=D.status==='REUSE'||D.status==='MODIFY';
  const fields=complete?['核对','孔位','测试面','夹具 X / Y (mm)','原通道与网络','建议通道与网络','新版焊盘','动作']:
    ['核对','通道','目标网络','原针情况','待复核事项'];
  for(const field of fields)node($('columns'),'th',field);
  let total=0,done=0;
  function progress(){$('progress').textContent='已核对 '+done+' / '+total+' 项'}
  function row(cells,kind){
    const tr=node($('items'),'tr','');
    const box=node(node(tr,'td',''),'input','');
    box.type='checkbox';box.setAttribute('aria-label','已核对 '+cells[0]+' '+cells.at(-1));
    box.onchange=()=>{done+=box.checked?1:-1;progress()};total++;
    cells.forEach((value,i)=>node(tr,'td',value,i===cells.length-1?kind:''));
  }
  const channel=p=>p?p.channel+' / '+p.net:'—';
  const xy=at=>at.map(x=>fmt(x)).join(' / ');
  if(complete){
    $('sheetTitle').textContent='逐孔核对 · 从 PCB 顶面俯视';
    $('sheetNote').textContent='旧孔按原通道编号。先核对每个旧孔上的接线和撤针项，再核对新增位置。以下坐标按原夹具坐标系列出，显示到 0.001 mm。';
    const sockets=new Map(rows.filter(r=>r.selected?.source).map(r=>[r.selected.source,r.selected]));
    for(const {probe:p} of rows){
      const o=sockets.get(p.channel);
      row([p.channel,sideName(p.side),xy(p.at),channel(p),channel(o),o?.ref||o?.pad||'—',o?action[o.action]:'撤针'],
        !o?'bad':o.action==='KEEP'?'good':'warn');
    }
    let n=0;
    for(const {selected:o} of rows)if(o?.action==='DRILL'){
      row(['新增 '+(++n),sideName(o.side),xy(o.at),'—',channel(o),o.ref||o.pad,'新孔'],'blue');
    }
    $('sheetFoot').textContent='复核参考 · 定位 '+R.anchors.join(' / ')+'。原针撤下 '+V.retire.length+' 个，未覆盖选测通道 '+(rows.filter(r=>!r.selected).map(r=>r.probe.channel).join('、')||'无')+'。请按实物复核阻焊开窗、元件高度、行程与接线通断。此清单不作钻孔文件。';
  }else{
    $('sheetTitle').textContent='问题清单 · 暂停改针';
    $('sheetNote').className='warning';
    $('sheetNote').textContent='方案未通过全部检查或搜索未完成。此处只列出需要确认的问题，不生成逐孔改针清单。';
    for(const r of rows.filter(r=>!r.selected||r.hit.code!=='OK')){
      row([r.probe.channel,r.probe.net,D.messages[r.hit.code],r.selected?'原针异常，待整体验证':r.reasons.map(k=>D.messages[k]).join('、')||'无合格落点'],'bad');
    }
    if(!S.optimal)row(['全部','—','搜索未完成','调整约束或提高搜索上限后重试'],'warn');
    for(const message of V.errors)row(['复读','—','输出复核失败',message],'bad');
    $('sheetFoot').textContent='未覆盖的必测通道 '+(V.missing.join('、')||'无')+'。请修正后重新运行检查。';
  }
  progress();
}
$('listSwitch').onclick=()=>{
  if(!$('columns').children.length)buildSheet();
  const open=document.body.classList.toggle('listmode');
  $('checklist').hidden=!open;$('listSwitch').textContent=open?'返回对照图':'核对清单';
  $('listSwitch').setAttribute('aria-pressed',String(open));window.scrollTo(0,0);
};
$('sheetPrint').onclick=()=>window.print();
show();
