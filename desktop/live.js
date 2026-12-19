'use strict'

// Read-only view. Incoming pictures never enter an editor's layers, history or undo cursor.
globalThis.photoMindLive=(()=>{
 let state={enabled:true,selected:0,rows:[]},liveTab=null,epoch=0,tick=0,pending=false,rendered=''
 let queued=false,collaboration
 const client=r=>r?.agent&&r.agent!=='其他 Agent'?r.agent:r?.source
 const savedAt=r=>r?.savedAt?new Date(r.savedAt).toLocaleTimeString('zh-CN',{hour12:false}):''
 function syncLock(p){
  if(!p?.native||!p.path||p.running)return
  const old=p.writer
  p.writer=desktop.plugins.collaboration&&state.rows.find(r=>r.connected&&!r.stopped&&r.path?.toLowerCase()===p.path.toLowerCase())?.id||0
  if(current!==p||!$('#viewport'))return
  if(old&&!p.writer)desktop.poll(true)
  const locked=!!(p.writer||p.checking)
  if(locked&&gesture)$('#viewport').cancelGesture?.()
  if(!old&&!locked&&!page.classList.contains('externalLock'))return
  const changed=page.classList.contains('externalLock')!==locked
  page.classList.toggle('externalLock',locked)
  for(const node of $$('.rail,.options,#side,.agentbox'))node.inert=locked
  if(changed||p.writer!==old)renderStatus()
 }
 const paired=-2
 const idle=row=>row.age>=12
 const activeCount=()=>state.rows.filter(row=>row.connected&&!row.stopped&&row.status!=='pending'&&!idle(row)).length
 const selectedRow=()=>state.rows.find(r=>r.id===state.selected)
 const phase=row=>row.failed?'画面暂不可用':({
  preview:'绘制中',committed:'未保存',saved:'已保存',trial:'试画',rollback:'已回退',failed:'未写入',unsaved:'保存失败'
 })[row.status]||'预览'
 const age=seconds=>seconds<4?'刚刚':seconds<60?Math.floor(seconds)+' 秒前':Math.floor(seconds/60)+' 分钟前'
 const title=row=>row.status==='pending'?'工作文件夹':row.name==='未命名画布'&&row.id>0?row.name+' '+row.id:row.name

 function button(){
  const n=activeCount()
  return `<button data-act="liveMenu" class="liveButton" title="观看本机其他会话的绘画" aria-label="实时绘画" aria-haspopup="true">
   ${icon('radio',17)}<span>实时绘画</span><b ${n?'':'hidden'}>${n}</b></button>`
 }
 function rowDetail(r){
  if(r.status==='pending')return '等待其他会话绘画'
  const detail=r.connected?(idle(r)?'已连接 · 等待下一笔':phase(r)):r.saved?'已断开 · 有保存版':'连接已结束'
  return [client(r),r.source!==client(r)?r.source:'',r.size.join(' × '),r.stopped?'已停止':detail].filter(Boolean).join(' · ')
 }
 function listMarkup(){
  const rows=state.rows.filter(r=>r.connected||r.saved||r.id===state.selected||r.id===paired)
  const intro=state.error||(!state.enabled?'本机实时预览已关闭。':!rows.length?'还没有其他会话在画画。可以先等待，再去另一个会话发出指令。':'')
  const entries=rows.map(r=>`<button class="watchEntry" data-act="${r.connected||r.id===state.selected||r.id===paired?'follow':'liveOpen'}:${r.id}" title="${esc(r.path||title(r))}">
    ${icon(r.connected?'radio':'file',16)}
    <span class="watchTitle"><span class="cut">${esc(title(r))}</span><small>${esc(rowDetail(r))}</small></span>
    ${r.id===state.selected?icon('check',15):icon('right',13)}</button>`)
  return `<div class="liveMenuBody">
    <div class="sectionTitle">本机画布</div>
    ${intro?' <p>'+esc(intro)+'</p>':''}
    ${entries.length?'<div class="liveRows">'+entries.join('')+'</div><hr>':''}
    ${state.enabled&&!state.error?item('liveNext','radio',state.selected===-1?'返回等待画面':'等待下一幅画'):''}
    ${item('liveHow','link','如何让其他会话画画')}
    ${state.enabled?item('livePair','folder',state.pair?'查看工作文件夹连接':'通过工作文件夹连接'):''}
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
   if(body.querySelector('button:hover'))return
   const markup=listMarkup()
   if(rendered!==markup)pop.innerHTML=rendered=markup
  }
 }
 function instructions(path=null){
  const quote=s=>"'"+s.replaceAll("'","''")+"'"
  const wait=!path&&state.enabled&&!state.error&&
   (state.selected===0||state.selected===-1&&current!==liveTab)
  const folder=path?.slice(0,path.lastIndexOf('\\'))
  const intro=path?`请在「${folder}」用 PhotoMind 画画。在本次 Python 绘画脚本开头加入以下内容以共享预览`:
   '请用本机的 PhotoMind 绘画。可调用已连接的 Impasto MCP，或用以下 PowerShell 命令运行脚本。'
  const command=`& ${quote(desktop.enginePath())} -I -B -X utf8 .\\draw.py`
  const prompt=[intro,path&&`import os\nos.environ["IMPASTO_LIVE_FILE"] = ${JSON.stringify(path)}`,
    path&&liveMode()!=='natural'&&`os.environ["IMPASTO_LIVE_MODE"] = "${liveMode()}"`,
    path&&'用下面的 PowerShell 命令运行脚本。',command,
    '脚本用 from impasto import Canvas。按需分层，分阶段保存 .photomind 工程。无需逐笔保存。',
    path?'把工程保存在上面配对的工作文件夹内。':
    '未指定路径时，首次用 project = doc.save(name="作品名", agent="实际客户端名")，替换两个名称，之后 doc.save()。CLI new 或 MCP create 可直接给作品名和 agent，沿用返回的 project。'].filter(Boolean).join('\n')
  modal(path?'工作文件夹连接':'让其他会话画画',`
    <p class="liveLead">把说明和绘画要求发给另一个会话，回到这里就能看它画画。</p>
    ${path?`<div class="pairFolder" title="${esc(folder)}">${icon('folder',16)}<span class="cut" dir="auto">${esc(folder)}</span></div>`:''}
    <details class="liveCopy"><summary>查看将复制的说明</summary>
      <textarea class="field liveInstructions" id="copyText" aria-label="给其他 Agent 的说明" readonly>${esc(prompt)}</textarea>
    </details>
    <p>${path?'这个文件夹里只保留最新的临时预览，能读取它的人也能看到画面。关闭观看标签后，预览自动删除，工程会保留。':'本机同一账户可自动发现。若 Codex 等会话在独立沙箱中，请选它能读写的工作文件夹连接。'}</p>`,
    (!path&&state.enabled?'<button data-act="livePair">通过工作文件夹连接</button>':'')+(wait?ok('liveCopy:wait','复制并等待绘画'):ok('liveCopy','复制说明')))
  $('.actions [data-act=dismiss]').textContent='关闭'
 }
 function copyInstructions(wait){
  $('.liveCopy').open=true
  const field=$('#copyText')
  field.focus();field.select()
  function copied(){
   if(!dialog.open||!field.isConnected)return
   dialog.close()
   if(wait&&(state.selected===0||state.selected===-1))follow(-1)
   toast('已复制，粘贴到绘画会话即可')
  }
  if(document.execCommand('copy'))copied()
  else{
   $('.actions .primary').textContent='请按 Ctrl C'
   field.oncopy=()=>setTimeout(copied,0)
  }
 }
 async function pair(){
  dialog.close()
  try{
   const path=state.pair||await desktop.send('livePair')
   if(!path)return
   state.pair=path
   follow(paired)
   instructions(path)
  }catch(e){toast(e.message)}
 }
 function accept(data){
  const {image,shot,version,...info}=data
  state=info
  if(desktop.plugins.collaboration||current?.writer)syncLock(current)
  header()
  for(const id of data.incoming||[]){
   if(!tabs.some(t=>t.live&&t.target===id)&&state.rows.some(r=>r.id===id)){
    addWatch(id);renderHead()
   }
  }
  for(const tab of tabs){
   if(!tab.live||tab.target===-1)continue
   const source=state.rows.find(r=>r.id===tab.target)
   if(!source)continue
   const name='观看 · '+title(source)
   if(tab.name===name)continue
   tab.name=name
   const button=$('[data-tab="'+tab.id+'"]')
   if(button){button.title=name;button.querySelector('span').textContent=name}
   if(current===tab)document.title=name+' · PhotoMind'
  }
  const p=liveTab
  if(!p)return
  const row=selectedRow()
  if(row&&p.target!==row.id&&p.target!==-1)return
  const name=row&&'观看 · '+title(row)
  if(row&&p.target!==row.id){
   p.target=row.id
   p.name=name
   renderHead()
   if(current===p)document.title=p.name+' · PhotoMind'
  }
  if(image&&shot&&version&&shot.id===p.target&&!p.paused&&current===p){
   p.image=image;p.shot=shot;p.version=version
   if(!info.behind)desktop.library.rememberShot(p)
   const view=$('#liveImage')
   if(view)display(p,view)
  }
  if(p===current)status(p)
 }
 function changed(){
  if(!liveTab||liveTab!==current||liveTab.paused||document.hidden&&!window.__liveCheck)return
  if(pending)queued=true
  else refresh()
 }
 async function refresh(cmd='liveState',params={}){
  if(cmd==='liveState'&&pending)return
  const ticket=++epoch
  clearTimeout(tick)
  const p=liveTab
  pending=true
  const visible=!document.hidden||window.__liveCheck
  try{
   const pixels=!!(p&&visible&&p===current&&!p.paused)
   const mode=liveMode()
   const result=await desktop.send(cmd,null,{
    ...params,watching:tabs.filter(t=>t.live).map(t=>t.target),since:p?.version||0,pixels,inspect:pixels&&desktop.plugins.collaboration,step:visible&&(pixels||params.select>0||params.select===-1)&&mode!=='fast',natural:mode==='natural'
   },null,data=>{
    if(ticket!==epoch||p!==liveTab||!p||p.paused||current!==p)return false
    return p.target===data.shot?.id?p.image:null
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
    const row=selectedRow()
    // The pipe wakes us on delivery. Keep a slower timer for age, disconnects,
    // lost wake-ups and paired folders (which have no pipe).
    const delay=!visible?2200:liveTab&&liveTab===current&&!liveTab.paused?
     (state.more?40:queued?0:state.selected===paired?(row?.connected?75:180):state.selected===-1?100:600):1200
    queued=false
    if(state.enabled||cmd!=='liveState')tick=setTimeout(()=>refresh(),delay)
   }
  }
 }
 function reset(p){
  if(p===current)photoMindTracker.clear()
  if(p.image){p.image.width=1;p.image.height=1}
  p.image=null;p.shot=null;p.version=0;p.paused=false;p.fit=true;p.dx=p.dy=0
 }
 function addWatch(target){
  const name=target===-1?'等待绘画':target===paired?'工作文件夹':'观看 · '+(state.rows.find(r=>r.id===target)?.name||'画布')
  const p={id:++seq,kind:'live',target,live:true,name,returnTo:current.id}
  reset(p);tabs.push(p)
  return p
 }
 function follow(target,resume=false){
  if(!state.enabled){toast('请先开启本机实时预览');return}
  let p=tabs.find(t=>t.live&&t.target===target)
  if(!p&&target!==-1&&current.live&&current.target===-1&&!current.shot){
   p=current;p.target=target;p.name=target===paired?'工作文件夹':'正在连接'
  }
  p??=addWatch(target)
  if(current!==p)p.returnTo=current.id
  p.resume=resume
  if(resume&&(current.layers||current.draft||current.live&&current!==p)){
   liveTab=p;state.selected=target
   refresh('liveSelect',{select:target,resume,armed:true})
   renderHead()
  }else activate(p)
 }
 function stop(p){
  reset(p)
  if(p===liveTab){
   liveTab=null;state.selected=0
   refresh('liveSelect',{select:0,unpair:p.target===paired})
  }else if(p.target===paired)refresh('liveSelect',{select:state.selected,unpair:true})
  if(p.target===paired)state.pair=null
 }
 function display(p,view){
  const image=p.image
  if(!image)return
  if(view!==image){
   // The bridge has already copied the read-only buffer into a canvas.
   image.id='liveImage';image.className='checker'
   view.replaceWith(image)
  }
  layout(p,true)
  photoMindTracker.show($('#liveStage'),image,p.shot.focus,p.shot.size,!p.shot.focus)
 }
 function layout(p,reuse=false){
  const canvas=$('#liveImage'),stage=$('#liveStage')
  if(!p.image||!canvas||!stage)return
  if(!reuse||!stage.bounds)stage.bounds=stage.getBoundingClientRect()
  const {width,height}=stage.bounds
  const [w,h]=p.shot.size
  if(p.fit){
   p.zoom=Math.max(.01,Math.min((width-64)/w,(height-52)/h))
   p.dx=p.dy=0
  }
  const x=w*p.zoom,y=h*p.zoom
  p.dx=clamp(p.dx,-(width+x)*.5+32,(width+x)*.5-32)
  p.dy=clamp(p.dy,-(height+y)*.5+32,(height+y)*.5-32)
  place(canvas,(width-x)/2+p.dx,(height-y)/2+p.dy,x,y)
  textAt('#liveScale',Math.round(p.zoom*100)+'%')
 }
 function scale(p,k,x=0,y=0){
  if(!p.image)return
  const old=p.zoom
  p.fit=false;p.zoom=clamp(k,.01,Math.max(12,old))
  p.dx=x-(x-p.dx)*p.zoom/old;p.dy=y-(y-p.dy)*p.zoom/old
  layout(p,true)
 }
 function mount(p){
  const select=p!==liveTab||p.target!==state.selected||p.resume
  liveTab=p;state.selected=p.target
  if(desktop.plugins.collaboration)p.paused=false
  page.className='livePage'
  page.innerHTML=`<div class="liveTop bar">
    <button data-act="liveMenu" title="切换观看的画布"><strong class="cut" id="liveName"></strong>${icon('down',13)}</button>
    <i class="line"></i><button class="cut" data-act="liveInfo" id="liveInfo" title="查看会话与保存位置"></button><i class="spacer"></i>
    <span class="liveReadonly">${icon('eye',15)}只读</span>
    <button id="liveSaved" data-act="liveOpen">${icon('folder',15)}<span>打开保存版</span></button>
    <i class="line"></i><button data-act="close:${p.id}" title="退出观看，不影响绘画">退出观看</button></div>
   <section id="liveStage" tabindex="0" aria-label="实时预览画布">
    <canvas id="liveImage" class="checker" hidden></canvas>
    <div id="liveEmpty"><div>${icon('radio',26)}<h2></h2><p></p>
      <button class="chip" data-act="liveHow">如何让其他会话画画</button>
      <button data-act="livePair">通过工作文件夹连接</button></div></div>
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
  collaboration=null
  if(desktop.plugins.collaboration){
   import('./collaboration.js').then(module=>{
    if(current!==p||!stage.isConnected||!desktop.plugins.collaboration)return
    collaboration=module.attach(stage)
    status(p);layout(p);changed()
   }).catch(error=>{console.error(error);toast('人机协作未能加载')})
  }
  let drag=null
  stage.onwheel=e=>{
   e.preventDefault()
   const r=stage.bounds||stage.getBoundingClientRect()
   const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?r.height:1)
   scale(p,p.zoom*Math.exp(-delta*.0015),e.clientX-r.x-r.width/2,e.clientY-r.y-r.height/2)
  }
  stage.onpointerdown=e=>{
   if(!p.image||e.button>1)return
   drag={x:e.clientX-p.dx,y:e.clientY-p.dy}
   stage.setPointerCapture(e.pointerId);stage.classList.add('panning')
  }
  stage.onpointermove=e=>{
   if(!drag)return
   p.fit=false;p.dx=e.clientX-drag.x;p.dy=e.clientY-drag.y;layout(p,true)
  }
  stage.onpointerup=stage.onpointercancel=stage.onlostpointercapture=()=>{drag=null;stage.classList.remove('panning')}
  stage.ondblclick=()=>{p.fit=true;layout(p)}
  if(p.image)display(p,$('#liveImage'))
  status(p)
  if(select){
   refresh('liveSelect',{select:p.target,resume:!!p.resume})
   p.resume=false
  }else changed()
 }
 function textAt(selector,value){
  const el=$(selector)
  if(el&&el.textContent!==value)el.textContent=value
 }
 function status(p){
  if(!$('#liveStage'))return
  const r=selectedRow(), folder=state.selected===paired, waiting=state.selected===-1||folder&&(!r||r.status==='pending')&&!r?.failed
  const shown=p.shot||r
  const offline=r&&!r.connected
  const behind=state.behind&&!p.paused
  const saved=offline&&shown?.status==='saved'&&!behind
  textAt('#liveName',r?title(r):'实时绘画')
  textAt('#liveInfo',folder&&waiting?'等待连接':r?[client(r),r.size.join(' × ')+' px',savedAt(r)&&'保存于 '+savedAt(r)].filter(Boolean).join(' · '):'本机')
  $('#liveInfo').disabled=!r
  const existing=r?.saved&&tabs.find(q=>q.path===r.path)
  textAt('#liveSaved span',existing?'返回编辑器':'打开保存版')
  $('#liveSaved').hidden=!r?.saved||desktop.plugins.collaboration&&!collaboration
  $('#liveSaved').title=r?.path||''
  $('#liveEmpty').hidden=!!p.image
  $('.liveZoom').hidden=!p.image
  $('#livePause').hidden=desktop.plugins.collaboration||!p.image||(!p.paused&&offline)
  if(!p.image){
   textAt('#liveEmpty h2',waiting?'正在等待下一幅画':r?.failed?'本次预览失败':offline?'绘画连接已结束':'正在接收画面')
   textAt('#liveEmpty p',waiting?(folder?'把连接说明发到另一个会话，第一笔会显示在这里。':'还没收到第一笔。请在另一个会话里让 Agent 使用 PhotoMind 绘画，画面会自动出现。'):offline?(r.saved?'可以打开保存版，查看笔触回放。':'没有收到可预览的画面。'):'工程不会被修改。')
   $('#liveEmpty button').hidden=!waiting
   $('#liveEmpty [data-act=livePair]').hidden=!waiting||folder
   textAt('#liveEmpty button',folder?'查看连接说明':'如何让其他会话画画')
  }
  const mode=$('#liveMode')
  const live=!!r&&!waiting&&!offline&&!p.paused&&!r.failed&&!r.stopped
  mode.classList.toggle('on',live)
  mode.title=live?liveModes[liveMode()]:''
  const resting=live&&p.image&&idle(r)
  const ended=saved?'已保存 · 等待续画':r?.status==='preview'?'预览已中断':'连接已结束'
  textAt('#liveMode',r?.stopping?'正在停止…':r?.stopped&&!behind?'已停止':p.paused?'已暂停观看':r?.failed?'画面暂不可用':behind?(offline&&!state.more?'最后画面未送达':'正在同步'):offline?ended:waiting?'等待中':resting?'已连接 · 等待下一笔':p.image?'实时':'连接中')
  const toggle=$('#livePause')
  if(toggle.dataset.paused!==String(p.paused)){
   toggle.dataset.paused=String(p.paused)
   toggle.innerHTML=p.paused?icon('play',15)+'回到实时':icon('pause',15)+'暂停观看'
  }
  const note=p.paused?'':behind?(offline&&!state.more&&r?.saved?'打开保存版查看最新内容':''):resting?age(r.age)+'更新':''
  const stage=behind||saved||offline&&shown?.status==='preview'?'':phase(shown||{})
  textAt('#liveDetail',shown&&!waiting?[note,shown.layer,shown.count.toLocaleString()+' 个绘制动作',stage].filter(Boolean).join(' · '):'')
  collaboration?.(p,r,shown,behind,state.more)
  $('#liveDetail').title=shown?[shown.label,phase(shown),age(r?.age||0)].filter(Boolean).join(' · '):''
 }
 function pause(p){
  if(!p.image)return
  p.paused=!p.paused
  status(p)
  if(pending)queued=true
  else refresh()
 }
 function details(){
  const row=selectedRow()
  if(!row)return
  modal('绘画会话',`<p>${esc([title(row),client(row),row.source!==client(row)?row.source:''].filter(Boolean).join(' · '))}</p>
    <p>${esc([phase(row),row.savedAt&&'最近保存 '+new Date(row.savedAt).toLocaleString('zh-CN')].filter(Boolean).join(' · '))}</p>
    ${row.path?'<textarea class="field pathText" readonly aria-label="保存位置">'+esc(row.path)+'</textarea>':''}`,
    row.path?ok('livePath','复制路径'):'')
 }
 function confirmStop(){
  const r=selectedRow()
  if(!r?.writer||r.stopped||!r.connected||!desktop.plugins.collaboration)return
  modal('停止「'+title(r)+'」本轮绘画？',
   '<p>将回到'+esc(savedAt(r)||'最近一次')+'保存的版本。尚未保存的笔触不会写入原稿。</p><p>只停止当前画布的写入，其他会话和程序会继续运行。</p>',ok('liveStopConfirm','停止绘画'))
  const button=dialog.querySelector('[data-act=liveStopConfirm]')
  button.onclick=async event=>{
   event.stopPropagation();button.disabled=true
   try{await desktop.send('liveStop',null,{session:r.id,writer:r.writer});dialog.close();changed()}
   catch(e){button.disabled=false;toast(e.message)}
  }
 }
 async function take(p,fork){
  const row=selectedRow()
  if(!desktop.plugins.collaboration||!p.live||!row?.saved||p.taking)return
  if(!fork&&(row.connected&&!row.stopped||p.paused||state.behind||row.failed||p.shot?.id!==row.id||
   p.shot.revision!==row.revision||p.shot.generation!==row.generation||p.shot.status!=='saved'))return
  p.taking=true
  try{
   const options=fork?{}:{path:row.path,preview:p.image}
   const opened=await desktop.open(fork?'liveFork':'liveOpen',{session:row.id},options)
   if(!opened?.native||fork)return
   await opened.queue
   if(opened.closed||!tabs.includes(p)||!tabs.includes(opened)||opened.revision!==row.revision||dirty(opened)||opened.writer||opened.checking||opened.external)return
   tabs.splice(tabs.indexOf(opened),1)
   tabs.splice(tabs.indexOf(p),0,opened)
   if(p.returnTo!==opened.id)opened.returnTo=p.returnTo
   closeTab(p.id)
   renderHead()
  }finally{p.taking=false}
 }
 function leaving(p){
  if(p===liveTab)collaboration=null
  p.seen=Date.now()
  for(const old of tabs.filter(t=>t.live&&t.image&&!t.paused).sort((a,b)=>(b.seen||0)-(a.seen||0)).slice(3)){
   old.image.width=old.image.height=1;old.image=null;old.version=0;old.shot=null
  }
 }
 function handle(a,arg,el,p){
  switch(a){
   case 'liveInfo':details();break
   case 'livePath':{
    const text=dialog.querySelector('textarea');text.select()
    if(document.execCommand('copy')){dialog.close();toast('已复制路径')}
    break
   }
   case 'liveStop':confirmStop();break
   case 'liveTake':take(p,false);break
   case 'liveFork':take(p,true);break
   case 'liveMenu':menu(el,rendered=listMarkup(),el.classList.contains('liveButton'));break
   case 'liveNext':follow(-1,arg==='resume');break
   case 'follow':follow(+arg);break
   case 'liveHow':instructions(state.selected===paired?state.pair:null);break
   case 'liveCopy':copyInstructions(arg==='wait');break
   case 'livePair':pair();break
   case 'liveToggle':
    if(state.enabled)for(const watch of tabs.filter(t=>t.live))closeTab(watch.id)
    refresh('liveEnable',{enabled:!state.enabled});break
   case 'liveOpen':{
    const r=arg?state.rows.find(row=>row.id===+arg):selectedRow()
    if(!r?.saved)break
    const shot=liveTab?.shot
    const preview=shot?.id===r.id&&shot.status==='saved'&&shot.revision===r.revision&&
     !state.behind&&liveTab.image
    desktop.open('liveOpen',{session:r.id},{path:r.path,preview})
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
  else if(k===' '){if(!e.repeat&&!desktop.plugins.collaboration)pause(current)}
  else if(k==='0'){current.fit=true;layout(current)}
  else if(k==='1')scale(current,1)
  else return false
  e.preventDefault();return true
 }
 window.addEventListener('DOMContentLoaded',async()=>{
  await refresh()
  // --watch selects the next update even while WebView2 is still starting.
  if(state.selected&&!state.error&&!liveTab&&current?.main&&!current.draft)follow(state.selected)
  document.addEventListener('visibilitychange',()=>{if(!pending&&state.enabled)refresh()})
 })
 return {button,mount,handle,key,layout,stop,changed,leaving,syncLock}
})()
