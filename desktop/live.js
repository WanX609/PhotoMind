'use strict'

// Read-only view. Incoming pictures never enter an editor's layers, history or undo cursor.
paths.radio='M10 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M7.8 7.8a6 6 0 0 0 0 8.4M16.2 7.8a6 6 0 0 1 0 8.4M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14'
globalThis.photoMindLive=(()=>{
 let state={enabled:true,selected:0,rows:[]},liveTab=null,epoch=0,tick=0,pending=false,rendered=''
 const activeCount=()=>state.rows.filter(row=>row.connected&&row.age<=12).length
 const selectedRow=()=>state.rows.find(r=>r.id===state.selected)
 const phase=row=>row.failed?'画面暂不可用':({
  preview:'绘制中',committed:'未保存',saved:'已保存',trial:'试画',rollback:'已回退',failed:'未写入',unsaved:'保存失败'
 })[row.status]||'预览'
 const age=seconds=>seconds<4?'刚刚':seconds<60?Math.floor(seconds)+' 秒前':Math.floor(seconds/60)+' 分钟前'
 const title=row=>row.name==='未命名画布'?row.name+' '+row.id:row.name

 function button(){
  const n=activeCount()
  return `<button data-act="liveMenu" class="liveButton" title="观看本机其他会话的绘画" aria-label="实时绘画" aria-haspopup="true">
   ${icon('radio',17)}<span>实时绘画</span><b ${n?'':'hidden'}>${n}</b></button>`
 }
 function rowDetail(r){
  const detail=r.connected?(r.age<12?phase(r):'等待更新'):r.saved?'已结束 · 有保存版':'连接已结束'
  return [r.source,r.size.join(' × '),detail].join(' · ')
 }
 function listMarkup(){
  const rows=state.rows.filter(r=>r.connected||r.saved||r.id===state.selected)
  const intro=state.error||(!state.enabled?'本机实时预览已关闭。':!rows.length?'还没有其他会话在画画。可以先等待，再去另一个会话发出指令。':'')
  const entries=rows.map(r=>`<button class="watchEntry" data-act="${r.connected||r.id===state.selected?'follow':'liveOpen'}:${r.id}" title="${esc(r.path||title(r))}">
    ${icon(r.connected?'radio':'file',16)}
    <span class="watchTitle"><span class="cut">${esc(title(r))}</span><small>${esc(rowDetail(r))}</small></span>
    ${r.id===state.selected?icon('check',15):icon('right',13)}</button>`)
  return `<div class="liveMenuBody">
    <div class="sectionTitle">本机画布</div>
    ${intro?' <p>'+esc(intro)+'</p>':''}
    ${entries.length?'<div class="liveRows">'+entries.join('')+'</div><hr>':''}
    ${state.enabled&&!state.error?item('liveNext','radio',state.selected===-1?'返回等待画面':'等待下一幅画'):''}
    ${item('liveHow','link','如何让其他会话画画')}
    <hr>${item('liveToggle',state.enabled?'check':'radio',state.enabled?'接收本机绘画':'开启本机实时预览',`<small>${state.enabled?'已开启':'已关闭'}</small>`)}
    </div>`
 }
 function header(){
  const mark=$('.liveButton b'),n=activeCount()
  if(mark){
   if(mark.textContent!==String(n))mark.textContent=n
   mark.hidden=!n
  }
  // Do not reorder entries underneath a pointer or steal keyboard focus.
  const body=$('#pop .liveMenuBody')
  if(body&&pop.matches(':popover-open')&&!body.contains(document.activeElement)){
   if(body.querySelector('.watchEntry:hover'))return
   const markup=listMarkup()
   if(rendered!==markup)pop.innerHTML=rendered=markup
  }
 }
 function instructions(){
  const python=desktop.enginePath()
  const prompt=`请用这台电脑的 PhotoMind 绘画，在当前工作目录保留 .impasto 原生工程。使用 Impasto MCP 或用这个解释器执行 Python 脚本：
"${python}" -I -B -X utf8 draw.py
脚本用 from impasto import Canvas。按创作需要分图层、分笔绘制。画布就绪后可先保存命名，结束时保存同一工程。实时画面由引擎传输，无需截图、等待或逐笔保存。`
  modal('让其他会话画画',`<p>把下面的说明和绘画要求一起发给同一台电脑上的 Agent。已接入新版 PhotoMind 工具的会话可以直接画。</p>
    <textarea class="field liveInstructions" id="copyText" aria-label="给其他 Agent 的说明" readonly>${esc(prompt)}</textarea>
    <p>仅限当前 Windows 用户。旧版客户端需要重新连接新版引擎。远端环境和普通图片没有实时笔迹。</p>`,
    '<button data-act="agents">连接设置</button>'+ok('copyText','复制说明'))
 }
 function accept(data){
  const {image,shot,version,...info}=data
  state=info
  header()
  const p=liveTab
  if(!p)return
  const row=selectedRow()
  if(row&&p.target!==row.id){
   p.target=row.id
   p.name='实时 · '+title(row)
   renderHead()
   if(current===p)document.title=p.name+' · PhotoMind'
  }else if(row&&p.name!=='实时 · '+title(row)){
   p.name='实时 · '+title(row)
   const tab=$('[data-tab="'+p.id+'"]')
   if(tab){tab.title=p.name;tab.querySelector('span').textContent=p.name}
   if(current===p)document.title=p.name+' · PhotoMind'
  }
  if(image&&shot&&version&&shot.id===p.target&&!p.paused&&current===p){
   p.image=image;p.shot=shot;p.version=version
   const view=$('#liveImage')
   if(view)display(p,view)
  }
  if(p===current)status(p)
 }
 async function refresh(cmd='liveState',params={}){
  if(cmd==='liveState'&&pending)return
  const ticket=++epoch
  clearTimeout(tick)
  const p=liveTab
  pending=true
  const visible=!document.hidden||window.__liveCheck
  try{
   const result=await desktop.send(cmd,null,{
    ...params,since:p?.version||0,pixels:!!(p&&visible&&p===current&&!p.paused)
   })
   if(ticket===epoch)accept(result)
  }catch(err){
   if(ticket===epoch){
    if(cmd!=='liveState')toast(err.message)
    const label=$('#liveMode')
    if(label)label.textContent='连接中断，正在重试'
   }
  }finally{
   if(ticket===epoch){
    pending=false
    const delay=!visible?2200:liveTab&&liveTab===current&&!liveTab.paused?
     (state.selected===-1?180:selectedRow()?.connected?75:700):1200
    if(state.enabled||cmd!=='liveState')tick=setTimeout(()=>refresh(),delay)
   }
  }
 }
 function reset(p){
  p.image=null;p.shot=null;p.version=0;p.paused=false;p.fit=true;p.dx=p.dy=0
 }
 function follow(target){
  if(!state.enabled){toast('请先开启本机实时预览');return}
  if(!liveTab){
   liveTab={id:++seq,kind:'live',live:true,name:'实时绘画',returnTo:current.id}
   tabs.push(liveTab)
  }
  const p=liveTab
  if(p.target!==target){
   reset(p);p.target=target
   p.name=target===-1?'等待绘画':'实时 · '+(state.rows.find(r=>r.id===target)?.name||'画布')
   state.selected=target
   refresh('liveSelect',{select:target})
  }
  if(current!==p)p.returnTo=current.id
  activate(p)
 }
 function stop(p){
  if(p!==liveTab)return
  reset(p);liveTab=null
  state.selected=0
  refresh('liveSelect',{select:0})
 }
 function display(p,view){
  const image=p.image
  if(!image)return
  if(view.width!==image.width||view.height!==image.height){
   view.width=image.width;view.height=image.height
  }
  const ctx=view.getContext('2d')
  ctx.clearRect(0,0,view.width,view.height)
  ctx.drawImage(image,0,0)
  view.hidden=false
  layout(p)
 }
 function layout(p){
  const canvas=$('#liveImage'),stage=$('#liveStage')
  if(!p.image||!canvas||!stage)return
  const [w,h]=p.shot.size
  if(p.fit){
   p.zoom=Math.min((stage.clientWidth-64)/w,(stage.clientHeight-52)/h)
   p.dx=p.dy=0
  }
  const x=w*p.zoom,y=h*p.zoom
  p.dx=clamp(p.dx,-(stage.clientWidth+x)*.5+32,(stage.clientWidth+x)*.5-32)
  p.dy=clamp(p.dy,-(stage.clientHeight+y)*.5+32,(stage.clientHeight+y)*.5-32)
  place(canvas,(stage.clientWidth-x)/2+p.dx,(stage.clientHeight-y)/2+p.dy,x,y)
  $('#liveScale').textContent=Math.round(p.zoom*100)+'%'
 }
 function scale(p,k,x=0,y=0){
  if(!p.image)return
  const old=p.zoom
  p.fit=false;p.zoom=clamp(k,.01,Math.max(12,old))
  p.dx=x-(x-p.dx)*p.zoom/old;p.dy=y-(y-p.dy)*p.zoom/old
  layout(p)
 }
 function mount(p){
  page.className='livePage'
  page.innerHTML=`<div class="liveTop bar">
    <button data-act="liveMenu" title="切换观看的画布"><strong class="cut" id="liveName"></strong>${icon('down',13)}</button>
    <i class="line"></i><span class="cut" id="liveInfo"></span><i class="spacer"></i>
    <span class="liveReadonly">${icon('eye',15)}只读</span>
    <button id="liveSaved" data-act="liveOpen">${icon('folder',15)}打开保存版</button>
    <i class="line"></i><button data-act="close:${p.id}" title="退出观看，不影响绘画">退出观看</button></div>
   <section id="liveStage" tabindex="0" aria-label="实时预览画布">
    <canvas id="liveImage" class="checker" hidden></canvas>
    <div id="liveEmpty"><div>${icon('radio',26)}<h2></h2><p></p>
      <button class="chip" data-act="liveHow">如何让其他会话画画</button></div></div>
   </section>
   <div class="bar liveBottom"><div class="row liveZoom">
    ${btn('liveOut','minus','缩小','square',15)}
    <button id="liveScale" data-act="liveOne" title="原始大小  1">100%</button>
    ${btn('liveIn','plus','放大','square',15)}${btn('liveFit','fit','适应窗口  0','square',15)}
   </div>
   <div class="row liveTransport">
    <span id="liveMode" role="status"></span>
    <button id="livePause" data-act="livePause" title="仅暂停观看，Agent 会继续画  空格"></button>
   </div>
   <div class="liveMeta cut" id="liveDetail"></div></div>`
  const stage=$('#liveStage')
  let drag=null
  stage.onwheel=e=>{
   e.preventDefault()
   const r=stage.getBoundingClientRect()
   scale(p,p.zoom*Math.exp(-e.deltaY*.0015),e.clientX-r.x-r.width/2,e.clientY-r.y-r.height/2)
  }
  stage.onpointerdown=e=>{
   if(!p.image||e.button>1)return
   drag={x:e.clientX-p.dx,y:e.clientY-p.dy}
   stage.setPointerCapture(e.pointerId);stage.classList.add('panning')
  }
  stage.onpointermove=e=>{
   if(!drag)return
   p.fit=false;p.dx=e.clientX-drag.x;p.dy=e.clientY-drag.y;layout(p)
  }
  stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=()=>{drag=null;stage.classList.remove('panning')}
  stage.ondblclick=()=>{p.fit=true;layout(p)}
  if(p.image)display(p,$('#liveImage'))
  status(p)
  if(!pending)refresh()
 }
 function textAt(selector,value){
  const el=$(selector)
  if(el&&el.textContent!==value)el.textContent=value
 }
 function status(p){
  if(!$('#liveStage'))return
  const r=selectedRow(), waiting=state.selected===-1
  const shown=p.shot||r
  const offline=r&&!r.connected
  textAt('#liveName',r?title(r):'实时绘画')
  textAt('#liveInfo',r?r.source+' · '+r.size.join(' × ')+' px':'本机')
  $('#liveSaved').hidden=!r?.saved
  $('#liveSaved').title=r?.path||''
  $('#liveEmpty').hidden=!!p.image
  $('.liveZoom').hidden=!p.image
  $('#livePause').hidden=!p.image||(!p.paused&&offline)
  if(!p.image){
   textAt('#liveEmpty h2',waiting?'正在等待下一幅画':r?.failed?'本次预览失败':offline?'绘画连接已结束':'正在接收画面')
   textAt('#liveEmpty p',waiting?'去另一个会话下达绘画指令。画布更新后会在这里显示。':offline?(r.saved?'可以打开保存版，查看笔触回放。':'没有收到可预览的画面。'):'工程不会被修改。')
   $('#liveEmpty button').hidden=!waiting
  }
  const mode=$('#liveMode')
  const live=!waiting&&!offline&&!p.paused&&!!p.image&&!r?.failed
  mode.classList.toggle('on',live)
  textAt('#liveMode',p.paused?'已暂停观看':offline?'连接已结束':waiting?'等待中':r?.failed?'画面暂不可用':p.image?'实时':'连接中')
  const toggle=$('#livePause')
  if(toggle.dataset.paused!==String(p.paused)){
   toggle.dataset.paused=String(p.paused)
   toggle.innerHTML=p.paused?icon('play',15)+'回到实时':icon('pause',15)+'暂停'
  }
  textAt('#liveDetail',shown?[shown.layer,shown.count.toLocaleString()+' 个绘制动作',phase(shown)].filter(Boolean).join(' · '):'')
  $('#liveDetail').title=shown?[shown.label,phase(shown),age(r?.age||0)].filter(Boolean).join(' · '):''
 }
 function pause(p){
  if(!p.image)return
  p.paused=!p.paused
  status(p)
  if(!p.paused&&!pending)refresh()
 }
 function handle(a,arg,el,p){
  switch(a){
   case 'liveMenu':menu(el,rendered=listMarkup(),el.classList.contains('liveButton'));break
   case 'liveNext':follow(-1);break
   case 'follow':follow(+arg);break
   case 'liveHow':instructions();break
   case 'liveToggle':
    if(liveTab&&state.enabled)closeTab(liveTab.id)
    refresh('liveEnable',{enabled:!state.enabled});break
   case 'liveOpen':{
    const r=arg?state.rows.find(row=>row.id===+arg):selectedRow()
    if(r?.saved)desktop.open('liveOpen',{session:r.id},{path:r.path})
    break
   }
   case 'livePause':pause(p);break
   case 'liveIn':scale(p,p.zoom*1.25);break
   case 'liveOut':scale(p,p.zoom/1.25);break
   case 'liveOne':scale(p,1);break
   case 'liveFit':p.fit=true;layout(p);break
   default:return false
  }
  return true
 }
 function key(e,k){
  if(e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return false
  if(k==='escape')closeTab(current.id)
  else if(k===' '){if(!e.repeat)pause(current)}
  else if(k==='0'){current.fit=true;layout(current)}
  else if(k==='1')scale(current,1)
  else return false
  e.preventDefault();return true
 }
 window.addEventListener('DOMContentLoaded',()=>{
  refresh()
  document.addEventListener('visibilitychange',()=>{if(!pending&&state.enabled)refresh()})
 })
 return {button,mount,handle,key,layout,stop}
})()
