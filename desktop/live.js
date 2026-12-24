'use strict'

// Read-only view. Incoming pictures never enter an editor's layers, history or undo cursor.
globalThis.photoMindLive=(()=>{
 let state={enabled:true,selected:0,rows:[]},liveTab=null,epoch=0,tick=0,pending=false,rendered=''
 let queued=false,views=null
 const visiblePage=()=>!document.hidden||!!window.__liveCheck
 const client=r=>r?.agent&&r.agent!=='其他 Agent'?r.agent:r?.source
 const savedAt=r=>r?.savedAt?new Date(r.savedAt).toLocaleTimeString(uiLanguage.locale,{hour12:false}):''
 function syncLock(p){
  if(!p?.native||!p.path||p.running)return
  const old=p.writer
  const writer=state.rows.find(r=>r.connected&&!r.stopped&&r.path?.toLowerCase()===p.path.toLowerCase())?.id||0
  if(writer||!old)p.writer=writer
  if(current!==p||!$('#viewport'))return
  // Only a fresh status check can release the last observed writer.
  // A request already in flight may predate the final save.
  if(old&&!writer)desktop.poll(true,old)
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
 const phase=row=>row.failed?tr('画面暂不可用'):({
  preview:tr('绘制中'),committed:tr('未保存'),saved:tr('已保存'),trial:tr('试画'),rollback:tr('已回退'),failed:tr('未写入'),unsaved:tr('保存失败')
 })[row.status]||tr('预览')
 const age=seconds=>seconds<4?tr('刚刚'):seconds<60?tr('{0} 秒前',Math.floor(seconds)):tr('{0} 分钟前',Math.floor(seconds/60))
 const title=row=>row.status==='pending'?tr('工作文件夹'):!row.path&&row.id>0?tr('未命名画布')+' '+row.id:row.name

 function button(){
  const n=activeCount()
  const fresh=tabs.findLast(t=>t.live&&t.unseen&&t!==current)
  const label=fresh&&tr('新画 · {0}',state.rows.find(r=>r.id===fresh.target)?.name||fresh.name)
  const jump=fresh?`<button class="newWatch" data-act="follow:${fresh.target}" title="${esc(label)}" aria-label="${esc(label)}">${icon('radio',16)}<span class="cut">${esc(label)}</span></button>`:''
  return jump+`<button data-act="liveMenu" class="liveButton" title="${tr('观看本机其他会话的绘画')}" aria-label="${tr('实时绘画')}" aria-haspopup="true">
   ${icon('radio',17)}<span>${tr('实时绘画')}</span><b ${n?'':'hidden'}>${n}</b></button>`
 }
 function rowDetail(r){
  if(r.status==='pending')return tr('等待其他会话绘画')
  const detail=r.connected?(idle(r)?tr('已连接 · 等待下一笔'):phase(r)):r.saved?tr('已断开 · 有保存版'):tr('连接已结束')
  return [client(r),r.source!==client(r)?r.source:'',r.size.join(' × '),r.stopped?tr('已停止'):detail].filter(Boolean).join(' · ')
 }
 function listMarkup(){
  const rows=state.rows.filter(r=>r.connected||r.saved||r.id===state.selected||r.id===paired)
  const intro=state.error||(!state.enabled?tr('本机实时预览已关闭。'):!rows.length?tr('暂未检测到可观看的画布'):'')
  const entries=rows.map(r=>`<button class="watchEntry" data-act="${r.connected||r.id===state.selected||r.id===paired?'follow':'liveOpen'}:${r.id}" title="${esc(r.path||title(r))}">
    ${icon(r.connected?'radio':'file',16)}
    <span class="watchTitle"><span class="cut">${esc(title(r))}</span><small>${esc(rowDetail(r))}</small></span>
    ${r.id===state.selected?icon('check',15):icon('right',13)}</button>`)
  return `<div class="liveMenuBody">
    <div class="sectionTitle">${tr('本机画布')}</div>
    ${intro?' <p>'+esc(intro)+'</p>':''}
    ${entries.length?'<div class="liveRows">'+entries.join('')+'</div><hr>':''}
    ${state.enabled&&!state.error?item('liveNext','radio',state.selected===-1?tr('返回等待画面'):tr('等待下一幅画')):''}
    ${item('liveHow','link',tr('如何让其他会话画画'))}
    ${state.enabled?item('livePair','folder',state.pair?tr('查看工作文件夹连接'):tr('通过工作文件夹连接')):''}
    <hr>${item('liveToggle',state.enabled?'check':'radio',state.enabled?tr('接收本机绘画'):tr('开启本机实时预览'),`<small>${state.enabled?tr('已开启'):tr('已关闭')}</small>`)}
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
  const intro=path?agentText(`请在「${folder}」用 PhotoMind 画画。在本次 Python 绘画脚本开头加入以下内容以共享预览`,`Draw with PhotoMind in ${folder}. Start your Python script with the following lines to share a preview:`):
   agentText('请用本机的 PhotoMind 绘画，保留默认实时连接，勿设置 IMPASTO_LIVE=0。可调用已连接的 Impasto MCP，或用以下 PowerShell 命令运行脚本。','Keep live discovery enabled (do not set IMPASTO_LIVE=0). Use the local PhotoMind installation via Impasto MCP or run a script with the PowerShell command below.')
  const command=`& ${quote(desktop.enginePath())} -I -B -X utf8 .\\draw.py`
  const prompt=[intro,path&&`import os\nos.environ["IMPASTO_LIVE_FILE"] = ${JSON.stringify(path)}`,
    path&&liveMode()!=='natural'&&`os.environ["IMPASTO_LIVE_MODE"] = "${liveMode()}"`,
    path&&agentText('用下面的 PowerShell 命令运行脚本。','Run your script with this PowerShell command.'),command,
    agentText('脚本用 from impasto import Canvas。按需分层，分阶段保存 .photomind 工程。无需逐笔保存。','Use from impasto import Canvas. Work in layers and save the .photomind project at milestones, not after every stroke.'),
    path?agentText('把工程保存在上面配对的工作文件夹内。','Save the project in the paired working folder above.'):
    agentText('未指定路径时，首次用 project = doc.save(name="作品名", agent="实际客户端名")，替换两个名称，之后 doc.save()。CLI new 或 MCP create 可直接给作品名和 agent，沿用返回的 project。','Without a specified path, first use project = doc.save(name="Title", agent="Client") with the actual names. After that use doc.save(). With CLI new or MCP create, specify the name and agent and reuse the returned project.')].filter(Boolean).join('\n')
  modal(path?tr('工作文件夹连接'):tr('让其他会话画画'),`
    <p class="liveLead">${tr('把说明和绘画要求发给另一个会话，回到这里就能看它画画。')}</p>
    ${path?`<div class="pairFolder" title="${esc(folder)}">${icon('folder',16)}<span class="cut" dir="auto">${esc(folder)}</span></div>`:''}
    <details class="liveCopy"><summary>${tr('查看将复制的说明')}</summary>
      <textarea class="field liveInstructions" id="copyText" aria-label="${tr('给其他 Agent 的说明')}" readonly>${esc(prompt)}</textarea>
    </details>
    <p>${path?tr('这个文件夹里只保留最新的临时预览，能读取它的人也能看到画面。关闭观看标签后，预览自动删除，工程会保留。'):tr('同一 Windows 账户下可自动发现。若未找到画布，请检查绘画进程是否设置了 IMPASTO_LIVE=0。取消后重新运行脚本。独立沙箱可通过工作文件夹连接。')}</p>`,
    (!path&&state.enabled?`<button data-act="livePair">${tr('通过工作文件夹连接')}</button>`:'')+(wait?ok('liveCopy:wait',tr('复制并等待绘画')):ok('liveCopy',tr('复制说明'))))
  $('.actions [data-act=dismiss]').textContent=tr('关闭')
 }
 function copyInstructions(wait){
  $('.liveCopy').open=true
  const field=$('#copyText')
  field.focus();field.select()
  function copied(){
   if(!dialog.open||!field.isConnected)return
   dialog.close()
   if(wait&&(state.selected===0||state.selected===-1))follow(-1)
   toast(tr('已复制，粘贴到绘画会话即可'))
  }
  if(document.execCommand('copy'))copied()
  else{
   $('.actions .primary').textContent=tr('请按 Ctrl C')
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
  if(current?.native)syncLock(current)
  header()
  let added=false
  for(const id of data.incoming||[]){
   if(tabs.some(t=>t.live&&t.target===id)||!state.rows.some(r=>r.id===id))continue
   const previous=selectedRow()
   // Only advance a finished, unpinned viewer. Preserve manual navigation,
   // paused previews, active writers, and dialogs even across a slow IPC reply.
   if(id===data.suggested&&current===liveTab&&current?.target===previous?.id&&
     previous&&(!previous.connected||previous.stopped)&&!current.paused&&!current.holdWatch&&
     !data.behind&&!data.more&&visiblePage()&&
     !dialog.open&&!pop.matches(':popover-open')&&!$('#liveStage')?.classList.contains('panning')&&
     !state.rows.some(r=>r.id!==id&&r.connected&&!r.stopped)){
    follow(id)
    return
   }
   addWatch(id).unseen=true;added=true
  }
  if(added)renderHead()
  for(const tab of tabs){
   if(!tab.live||tab.target===-1)continue
   const source=state.rows.find(r=>r.id===tab.target)
   if(!source)continue
   const name=tr('观看 ·')+' '+title(source)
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
  const name=row&&tr('观看 ·')+' '+title(row)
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
 function changed(writerDetected=false){
  if(!writerDetected&&(!liveTab||liveTab!==current||liveTab.paused||!visiblePage()))return
  if(pending)queued=true
  else return refresh()
 }
 async function refresh(cmd='liveState',params={}){
  if(cmd==='liveState'&&pending)return
  const ticket=++epoch
  clearTimeout(tick)
  const p=liveTab
  pending=true
  const visible=visiblePage()
  try{
   const pixels=!!(p&&visible&&p===current&&!p.paused)
   const mode=liveMode()
   const result=await desktop.send(cmd,null,{
    ...params,watching:tabs.filter(t=>t.live).map(t=>t.target),since:p?.version||0,pixels,inspect:pixels&&!!views?.inspectGrant,
    inspectGrant:pixels?views?.inspectGrant:undefined,step:visible&&(pixels||params.select>0||params.select===-1)&&mode!=='fast',natural:mode==='natural'
   },null,data=>{
    if(ticket!==epoch||p!==liveTab||!p||p.paused||current!==p)return false
    return p.target===data.shot?.id?p.image:null
   })
   if(ticket===epoch)accept(result)
  }catch(err){
   if(ticket===epoch){
    if(cmd!=='liveState')toast(err.message)
    const label=$('#liveMode')
    if(label)label.textContent=tr('连接中断，正在重试')
   }
  }finally{
   if(ticket===epoch){
    pending=false
    const row=selectedRow()
    // The pipe wakes us on delivery. Keep a slower timer for age, disconnects,
    // lost wake-ups and paired folders (which have no pipe).
    const watching=liveTab&&liveTab===current&&!liveTab.paused
    // A background response has no pixels. If the viewer has since
    // returned, request a frame without waiting for the background timer.
    const delay=!visiblePage()?2200:!visible?0:watching&&state.more?40:queued?0:!watching?1200:
     state.selected===paired?(row?.connected?75:180):state.selected===-1?100:600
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
  const name=target===-1?tr('等待绘画'):target===paired?tr('工作文件夹'):tr('观看 ·')+' '+(state.rows.find(r=>r.id===target)?.name||tr('画布'))
  const p={id:++seq,kind:'live',target,live:true,name,returnTo:current.id}
  reset(p);tabs.push(p)
  return p
 }
 function follow(target,resume=false){
  if(!state.enabled){toast(tr('请先开启本机实时预览'));return}
  let p=tabs.find(t=>t.live&&t.target===target)
  if(!p&&target!==-1&&current.live&&current.target===-1&&!current.shot){
   p=current;p.target=target;p.name=target===paired?tr('工作文件夹'):tr('正在连接')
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
  if(current===p)disposeViews()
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
  if(!reuse||!stage.bounds)stage.layoutSize=stage.bounds=stage.getBoundingClientRect()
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
  sampleView(canvas,w,h,p.zoom)
  textAt('#liveScale',Math.round(p.zoom*100)+'%')
 }
 function scale(p,k,x=0,y=0){
  if(!p.image)return
  const old=p.zoom
  p.fit=false;p.zoom=clamp(k,.01,Math.max(32,old))
  p.dx=x-(x-p.dx)*p.zoom/old;p.dy=y-(y-p.dy)*p.zoom/old
  layout(p,true)
 }
 function mount(p){
  p.unseen=false
  const select=p!==liveTab||p.target!==state.selected||p.resume
  liveTab=p;state.selected=p.target
  disposeViews()
  page.className='livePage'
  page.innerHTML=`<div class="liveTop bar">
    <button data-act="liveMenu" title="${tr('切换观看的画布')}"><strong class="cut" id="liveName"></strong>${icon('down',13)}</button>
    <button class="square" id="livePin" data-act="livePin" hidden>${icon('pin',15)}</button>
    <i class="line"></i><button class="cut" data-act="liveInfo" id="liveInfo" title="${tr('查看会话与保存位置')}"></button><i class="spacer"></i>
    <span class="liveReadonly">${icon('eye',15)}${tr('只读')}</span>
    <button id="liveSaved" data-act="liveOpen">${icon('folder',15)}<span>${tr('打开保存版')}</span></button>
    <i class="line"></i><button data-act="close:${p.id}" title="${tr('退出观看，不影响绘画')}">${tr('退出观看')}</button></div>
   <section id="liveStage" tabindex="0" aria-label="${tr('实时预览画布')}">
    <canvas id="liveImage" class="checker" hidden></canvas>
    <div id="liveEmpty"><div>${icon('radio',26)}<h2></h2><p></p>
      <button class="chip" data-act="liveHow">${tr('如何让其他会话画画')}</button>
      <button data-act="livePair">${tr('通过工作文件夹连接')}</button></div></div>
   </section>
   <div class="bar liveBottom"><div class="row liveZoom">
    ${btn('liveOut','minus',keymap.title('out',tr('缩小')),'square',15)}
    <button id="liveScale" data-act="liveOne" title="${esc(keymap.title('scale:100',tr('原始大小')))}">100%</button>
    ${btn('zoomMenu','down',tr('缩放比例'),'square',13)}
    ${btn('liveIn','plus',keymap.title('in',tr('放大')),'square',15)}${btn('liveFit','fit',keymap.title('fit',tr('适应窗口')),'square',15)}
   </div>
   <div class="row liveTransport">
    <span id="liveMode" role="status"></span>
    <button id="livePause" data-act="livePause" title="${tr('仅暂停观看，Agent 会继续画  空格')}"></button>
   </div>
   <div class="liveMeta cut" id="liveDetail"></div></div>`
  const stage=$('#liveStage')
  watchStage(stage)
  extensionsChanged()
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
  textAt('#liveName',r?title(r):tr('实时绘画'))
  const pin=$('#livePin')
  pin.hidden=!r||folder
  if(pin.getAttribute('aria-pressed')!==String(!!p.holdWatch)){
   pin.setAttribute('aria-pressed',String(!!p.holdWatch))
   pin.title=p.holdWatch?tr('取消固定'):tr('固定当前画布')
   pin.setAttribute('aria-label',pin.title)
  }
  textAt('#liveInfo',folder&&waiting?tr('等待连接'):r?[client(r),r.size.join(' × ')+' px',savedAt(r)&&tr('保存于 {0}',savedAt(r))].filter(Boolean).join(' · '):tr('本机'))
  $('#liveInfo').disabled=!r
  const existing=r?.saved&&tabs.find(q=>q.path===r.path)
  textAt('#liveSaved span',existing?tr('返回编辑器'):tr('打开保存版'))
  $('#liveSaved').hidden=!r?.saved
  $('#liveSaved').title=r?.path||''
  $('#liveEmpty').hidden=!!p.image
  $('.liveZoom').hidden=!p.image
  $('#livePause').hidden=views?.transport===false||!p.image||(!p.paused&&offline)
  if(!p.image){
   textAt('#liveEmpty h2',waiting?tr('正在等待下一幅画'):r?.failed?tr('本次预览失败'):offline?tr('绘画连接已结束'):tr('正在接收画面'))
   textAt('#liveEmpty p',waiting?(folder?tr('把连接说明发到另一个会话，第一笔会显示在这里。'):tr('还没收到第一笔。请在另一个会话里让 Agent 使用 PhotoMind 绘画，画面会自动出现。')):offline?(r.saved?tr('可以打开保存版，查看笔触回放。'):tr('没有收到可预览的画面。')):tr('工程不会被修改。'))
   $('#liveEmpty button').hidden=!waiting
   $('#liveEmpty [data-act=livePair]').hidden=!waiting||folder
   textAt('#liveEmpty button',folder?tr('查看连接说明'):tr('如何让其他会话画画'))
  }
  const mode=$('#liveMode')
  const live=!!r&&!waiting&&!offline&&!p.paused&&!r.failed&&!r.stopped
  mode.classList.toggle('on',live)
  mode.title=live?liveModes[liveMode()]:''
  const resting=live&&p.image&&idle(r)
  const ended=saved?tr('已保存 · 等待续画'):r?.status==='preview'?tr('预览已中断'):tr('连接已结束')
  textAt('#liveMode',r?.stopping?tr('正在停止…'):r?.stopped&&!behind?tr('已停止'):p.paused?tr('已暂停观看'):r?.failed?tr('画面暂不可用'):behind?(offline&&!state.more?tr('最后画面未送达'):tr('正在同步')):offline?ended:waiting?tr('等待中'):resting?tr('已连接 · 等待下一笔'):p.image?tr('实时'):tr('连接中'))
  const toggle=$('#livePause')
  if(toggle.dataset.paused!==String(p.paused)){
   toggle.dataset.paused=String(p.paused)
   toggle.innerHTML=p.paused?icon('play',15)+tr('回到实时'):icon('pause',15)+tr('暂停观看')
  }
  const note=p.paused?'':behind?(offline&&!state.more&&r?.saved?tr('打开保存版查看最新内容'):''):resting?tr('{0}更新',age(r.age)):''
  const stage=behind||saved||offline&&shown?.status==='preview'?'':phase(shown||{})
  textAt('#liveDetail',shown&&!waiting?[note,shown.layer,tr('{0} 个绘制动作',shown.count.toLocaleString(uiLanguage.locale)),stage].filter(Boolean).join(' · '):'')
  views?.update(r,behind,state.more)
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
  modal(tr('绘画会话'),`<p>${esc([title(row),client(row),row.source!==client(row)?row.source:''].filter(Boolean).join(' · '))}</p>
    <p>${esc([phase(row),row.savedAt&&tr('最近保存')+' '+new Date(row.savedAt).toLocaleString(uiLanguage.locale)].filter(Boolean).join(' · '))}</p>
    ${row.path?`<textarea class="field pathText" readonly aria-label="${tr('保存位置')}">`+esc(row.path)+'</textarea>':''}`,
    row.path?ok('livePath',tr('复制路径')):'')
 }
 function disposeViews(){
  views?.dispose()
  views=null
 }
 function extensionsChanged(packId){
  const p=current,stage=$('#liveStage')
  if(!p?.live||!stage)return
  if(views){
   views.sync(desktop.plugins.views,packId)
   if(!desktop.plugins.views.length)disposeViews()
   status(p)
  }else if(desktop.plugins.views.length){
   import('./live-views.js').then(module=>{
    if(views||current!==p||!stage.isConnected||!desktop.plugins.views.length)return
    views=module.mountViews(p,stage,{latest:()=>({row:selectedRow(),behind:state.behind}),refresh:changed})
    status(p)
   }).catch(()=>{if(stage.isConnected)toast(tr('插件视图未能加载'))})
  }
 }
 function leaving(p){
  disposeViews()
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
    if(document.execCommand('copy')){dialog.close();toast(tr('已复制路径'))}
    break
   }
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
   case 'livePause':if(views?.transport!==false)pause(p);break
   case 'livePin':p.holdWatch=!p.holdWatch;status(p);break
   case 'liveIn':scale(p,p.zoom*1.25);break
   case 'liveOut':scale(p,p.zoom/1.25);break
   case 'liveOne':scale(p,1);break
   case 'liveScale':scale(p,+arg/100);break
   case 'liveFit':p.fit=true;layout(p);break
   default:return false
  }
  return true
 }
 function key(e,k,action){
  if(action==='fit'){current.fit=true;layout(current)}
  else if(action==='scale:100')scale(current,1)
  else if(action==='in'||action==='out')handle(action==='in'?'liveIn':'liveOut',null,null,current)
  else if(e.ctrlKey||e.metaKey||e.altKey||e.shiftKey)return false
  else if(k==='escape')closeTab(current.id)
  else if(k===' '){if(!e.repeat&&views?.transport!==false)pause(current)}
  else return false
  e.preventDefault();return true
 }
 window.addEventListener('DOMContentLoaded',async()=>{
  await refresh()
  // --watch selects the next update even while WebView2 is still starting.
  if(state.selected&&!state.error&&!liveTab&&current&&isSession(current)&&!current.draft)follow(state.selected)
  document.addEventListener('visibilitychange',()=>{
   if(!document.hidden&&current?.writer)syncLock(current)
   if(!pending&&state.enabled)refresh()
  })
 })
 return {button,mount,handle,key,layout,stop,changed,leaving,syncLock,extensionsChanged}
})()
