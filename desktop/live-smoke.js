// Runs only in a hidden --self-test WebView. Python and MCP use the real installed SDK.
(async()=>{
 window.__liveCheck=true
 const preferences=['liveMode','followDetail','followPosition','followWidth','followZoom','sideWidth','sampling'].map(key=>[key,localStorage.getItem('photomind.ui.'+key)])
 for(const [key] of preferences)localStorage.removeItem('photomind.ui.'+key)
 const log={ok:false,steps:[],errors:[]}
 const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms))
 const verify=(ok,msg)=>{if(!ok)throw Error(msg)}
 const until=async(fn,msg,ms=23000)=>{
  const end=performance.now()+ms
  while(!await fn()){
   if(performance.now()>end)throw Error(msg)
   await pause(10)
  }
 }
 const state=()=>desktop.send('liveState',null,{pixels:false})
 const click=(name,root=document)=>{
  const b=root.querySelector('[data-act="'+name+'"]')
  verify(b&&!b.disabled&&!b.hidden,'cannot click '+name)
  b.click()
 }
 const signal=async phase=>{
  log.steps.push(phase)
  await desktop.send('signal',null,{phase:'live-'+phase})
 }
 const capture=async name=>{await pause(160);await desktop.send('capture',null,{name:'live-'+name})}
 const rgb=()=>Array.from($('#liveImage').getContext('2d').getImageData(160,190,1,1).data).join(',')
 const shot=()=>current.shot
 const showList=()=>click('liveMenu',head)
 const key=(key,shiftKey=false)=>document.dispatchEvent(new KeyboardEvent('keydown',
  {key,ctrlKey:true,shiftKey,cancelable:true,bubbles:true}))
 // Feed the editor real pointer events in canvas coordinates. Synthetic
 // pointers have no Windows pointer capture, just like the editor smoke test.
 function stroke(p,x,y){
  const view=$('#viewport'),r=view.getBoundingClientRect(),grab=view.setPointerCapture
  const send=(type,dx)=>view.dispatchEvent(new PointerEvent(type,{pointerId:1,pointerType:'mouse',
   button:0,bubbles:true,clientX:r.left+p.left+(x+dx)*p.zoom,clientY:r.top+p.top+(y+dx/4)*p.zoom}))
  view.setPointerCapture=()=>{}
  try{send('pointerdown',0);send('pointermove',30);send('pointerup',60)}
  finally{view.setPointerCapture=grab}
 }
 async function discovery(){
  showList()
  verify(pop.textContent.includes('暂未检测到可观看的画布'),'empty list claims no one is painting')
  click('liveHow',pop)
  verify(dialog.textContent.includes('IMPASTO_LIVE=0')&&$('#copyText').value.includes('IMPASTO_LIVE=0'),'missing offline help')
  click('dismiss',dialog)
  const prior=current
  await signal('ready')
  await until(async()=> (await state()).rows.some(r=>r.name==='中途加入'&&r.saved),'default SDK not discovered')
  verify(current===prior,'ordinary SDK took focus')
  showList()
  await until(()=>pop.querySelector('.watchEntry')?.textContent.includes('中途加入'),'canvas not in list')
  verify((await state()).rows.length===1,'offline canvas advertised')
  pop.querySelector('.watchEntry').click()
  await until(()=>shot()?.name==='中途加入'&&rgb()==='234,113,71,255','join saved drawing')
  await signal('joined')
  await until(()=>shot()?.status==='preview'&&rgb()==='35,94,162,255','next unsaved mark')
  await signal('later')
  await until(()=>shot()?.status==='saved'&&rgb()==='35,94,162,255','saved mark')
  verify(!log.errors.length,'runtime errors')
  log.ok=true
 }
 async function pixelViews(){
  log.dpr=devicePixelRatio;log.samples={}
  photoMindTracker.toggle(false)
  showList();click('liveNext',pop)
  await until(async()=>current.live&&(await state()).selected===-1,'waiting for pixel art')
  await signal('ready')
  await until(()=>shot()?.name==='像素鲸'&&shot().status==='saved','saved whale')
  async function inspect(label,root,selector,at16){
   const choose=act=>{click('zoomMenu',root);click(act,pop)}
   const check=async(mode,crisp)=>{
    const name='pixels-'+label+'-'+mode
    await capture(name)
    const canvas=$(selector),r=canvas.getBoundingClientRect()
    verify(crisp===(getComputedStyle(canvas).imageRendering==='pixelated'),name+' display mode')
    verify(mode==='fit'||r.width===512,name+' width '+r.width)
    log.samples[name]=[r.left,r.top,r.right,r.bottom].map(x=>Math.round(x*devicePixelRatio))
   }
   await check('fit',true)
   choose(at16)
   choose('sampling:smooth');await check('smooth',false)
   choose('sampling:pixel');await check('16',true)
   choose('sampling:auto')
  }
  await inspect('live',$('.liveBottom'),'#liveImage','liveScale:1600')
  click('liveOpen',$('.liveTop'))
  await until(()=>current.native&&current.layers,'edit 32px document')
  const version=current.revision
  await inspect('editor',$('.status'),'#art','scale:1600')
  await desktop.play(current)
  await until(()=>$('#replay output')?.dataset.step===$('#seek')?.max&&+$('#seek')?.max>0,'last recorded mark')
  await inspect('replay',$('#replay'),'#replay .screen>canvas','replayScale:1600')
  $('#endReplay').click()
  await until(()=>!$('#replay'),'exit pixel replay')
  verify(current.revision===version&&!dirty(current)&&!log.errors.length,'view changed document')
  log.ok=true
 }
 async function targets(){
  showList();click('liveNext',pop)
  await until(async()=>current.live&&(await state()).selected===-1,'standby')
  await signal('ready')
  await until(async()=>{const s=await state();return s.rows.some(r=>r.name==='else'&&!r.connected)},'unrelated save')
  verify((await state()).selected===-1&&!shot(),'wrong drawing claimed a reserved tab')
  await signal('reserved')
  const color=()=>$('#liveImage').getContext('2d').getImageData(1,1,1,1).data[0]
  const drawing=(name,value)=>shot()?.name===name&&$('#liveName')?.textContent===name&&
   document.title.includes(name)&&color()===value
  const finished=async(name,value)=>drawing(name,value)&&shot().status==='saved'&&
    (await state()).rows.some(r=>r.name===name&&!r.connected)
  await until(()=>finished('第一幅',16),'first writer exit')
  const first=current
  await signal('finished')
  await until(async()=> (await state()).pendingTargets===1,'second target registration')
  verify(current===first&&drawing('第一幅',16),'blank creation displaced finished drawing')
  await signal('registered')
  await until(()=>drawing('第二幅',50)&&shot().status==='preview'&&$('.followLocation')?.textContent.includes('20,'),'unsaved second mark and loupe')
  const second=current
  verify(second!==first&&tabs.includes(first),'old tab was replaced')
  await signal('preview')
  await until(()=>finished('第二幅',50),'second writer exit')
  await signal('reopen')
  await until(()=>finished('第二幅',66),'first revision')
  await signal('again')
  await until(()=>finished('第二幅',82),'second revision')
  verify(current===second&&tabs.filter(t=>t.live).length===2,'reopened duplicated watcher')
  head.querySelector('[data-tab="'+first.id+'"]').click()
  await until(()=>drawing('第一幅',16),'restore first drawing')
  click('livePin')
  await signal('pinned')
  const notice=name=>$('.newWatch')?.textContent.includes(name)
  await until(()=>notice('第三幅'),'missing pinned notice')
  verify(current===first&&drawing('第一幅',16),'overrode pin')
  $('.newWatch').click()
  await until(()=>drawing('第三幅',99)&&shot().status==='saved','switch from notice')
  await signal('other')
  await until(()=>notice('第四幅'),'parallel request not announced')
  verify(drawing('第三幅',99),'parallel writer stole focus')
  $('.newWatch').click()
  await until(()=>drawing('第四幅',116),'parallel switch')
  await signal('parallel')
  verify(!$('.newWatch')&&!log.errors.length,'stale incoming notice or error')
  log.ok=true
 }
 async function updateChoices(){
  const fake={installed:true,version:'0.16.3',automatic:true,mode:'notify',source:'local',offerPublisher:true}
  const clicks=cmd=>$('#updatePane [data-update="'+cmd+'"]:not(:disabled)')
  let fail=true,cancel,checks=0,holdCheck=false
  const ui=createUpdateUI(async (cmd,doc,body)=>{
   verify(cmd==='updates','unrelated update command')
   switch(body.action){
    case 'startup':case 'check':
     checks++
     if(holdCheck){await new Promise(resolve=>{cancel=resolve});break}
     Object.assign(fake,{checkedFeed:true,latest:'0.17.0',size:2048})
     break
    case 'mode':fake.mode=body.mode;fake.automatic=body.mode!=='manual';break
    case 'official':Object.assign(fake,{source:'https://github.com/',official:true,offerPublisher:false});break
    case 'download':
     if(fail){fail=false;throw Error('校验失败')}
     ui.progress(40)
     ui.retry(1)
     verify(clicks('cancel')&&$('#updateProgress').textContent.includes('1/2'),'retry status and cancel')
     ui.progress(42)
     await new Promise(resolve=>{cancel=resolve})
     break
    case 'cancel':cancel();break
    case 'status':break
    default:throw Error('unexpected restart')
   }
   return {...fake}
  })
  ui.open()
  await until(()=>clicks('official'),'portable channel option')
  clicks('official').click()
  await until(()=>$('#updatePane').innerText.includes('GitHub Releases')&&clicks('download'),'publisher feed')
  verify(document.documentElement.classList.contains('hasUpdate'),'missing update indicator')
  for(const option of ['manual','notify','download']){
   verify(fail,'unexpected download before opt-in')
   const select=$('#updateMode')
   select.value=option;select.dispatchEvent(new Event('change'))
   await until(()=>$('#updateMode:not(:disabled)')?.value===option,'mode '+option)
  }
  await until(()=>$('#updatePane [role=alert]')&&clicks('check')&&clicks('download'),'retry after verification failure')
  clicks('check').click()
  await until(()=>checks===2&&clicks('download')&&!$('#updatePane [role=alert]'),'refresh failed release')
  clicks('download').click()
  await until(()=>clicks('cancel')&&$('#updateProgress').textContent.includes('42%'),'cancellable update')
  ui.open()
  clicks('cancel').click()
  await until(()=>clicks('download'),'cancel lost available update')
  verify(checks===2&&!$('#updatePane [role=alert]'),'reopening duplicated check')
  holdCheck=true
  clicks('check').click()
  await until(()=>checks===3&&clicks('cancel'),'cancellable feed check')
  ui.open()
  clicks('cancel').click()
  await until(()=>clicks('check')&&clicks('download'),'check cancellation lost existing offer')
  verify(checks===3&&!$('#updatePane [role=alert]'),'cancelled check restarted')
  desktop.updates.open()
 }
 async function coEdit(){
  verify(!desktop.plugins.views.some(p=>p.view==='live.workspace')&&!document.querySelector('.extensionView'),'plugin enabled by default')
  connection('plugins')
  for(const op of ['official','install','enable']){
   const button=()=>$('#pluginPane [data-plugin="'+op+'"]:not([disabled])')
   await until(button,'plugin '+op);button().click()
  }
  await until(()=>desktop.plugins.views.some(p=>p.view==='live.workspace'),'enabled')
  closeTab(current.id)
  showList();click('liveNext',pop)
  await until(()=>$('#liveStage')&&page.classList.contains('extensionView'),'live workspace')
  await signal('ready')
  await until(()=>shot()?.status==='saved'&&shot().saved&&shot().count===1,'first saved revision')
  await until(async()=>{
   const file=(await desktop.send('recent',null,{})).items.find(row=>row.path===shot().path)
   return file&&file.fileStamp===shot().fileStamp&&desktop.library.preview(file.path,file.fileStamp)?.size.join('x')==='640x400'
  },'nested watch with no exported PNG')
  const viewer=current,original=shot().id
  const originalProject=await desktop.open('liveOpen',{session:original},{path:shot().path})
  await until(()=>current===originalProject&&originalProject.writer,'existing editor was not locked')
  const initialRevision=originalProject.revision
  activate(viewer)
  await signal('older')
  await until(()=>shot()?.status==='preview'&&shot().saved&&shot().count===3&&shot().layers?.length===2,'awaiting real layer list')
  const action=cmd=>document.querySelector('[data-view-action="'+cmd+'"]')
  await until(()=>action('live.stop')&&$('.layer.selected')?.innerText.includes('近景'),'foreground view')
  verify($('.rail').inert&&$('#colors').inert&&!action('project.open'),'writable before handover')
  verify($('.layer.selected').innerText.includes('近景'),'wrong active layer')
  verify(!desktop.updates.canRestart(),'restart allowed while watching')
  const visible=showSide
  click('side',$('.liveTop'))
  verify(showSide!==visible,'cannot collapse locked layers')
  click('side',$('.liveTop'))
  verify(showSide===visible,'cannot restore locked layers')
  const previousStop=action('live.stop')
  async function plugin(enabled){
   connection('plugins')
   const op=enabled?'enable':'disable'
   const button=()=>$('[data-pack="photomind.collaboration"] [data-plugin="'+op+'"]:not([disabled])')
   await until(button,'missing '+op);button().click()
   await until(()=>desktop.plugins.views.some(p=>p.view==='live.workspace')===enabled,'failed to '+op)
   closeTab(current.id)
   await until(()=>current===viewer&&$('#liveImage')&&page.classList.contains('extensionView')===enabled,'watch lost on '+op)
  }
  await plugin(false)
  previousStop.click()
  verify(!dialog.open&&!action('live.stop')&&!$('#layers')&&shot().id===original,'stale plugin could still act')
  await plugin(true)
  await until(()=>action('live.stop')&&$('.layer.selected')?.innerText.includes('近景'),'lost layer inspection after re-enable')
  // A hot-loaded workspace owns a real inspector even though the underlying
  // live tab has no writable layers. Its viewport must still follow the HWND.
  const fitted=$('#liveImage')
  click('liveFit')
  for(let n=0;n<2;n++){
   const width=innerWidth,height=innerHeight
   $('[data-frame="maximize"]').click()
   await until(()=>innerWidth!==width||innerHeight!==height,'live window did not resize')
   await until(()=>{
    const stage=$('#liveStage').getBoundingClientRect(),art=fitted.getBoundingClientRect()
    return art.width>0&&Math.abs(art.x+art.width/2-stage.x-stage.width/2)<1&&
     Math.abs(art.y+art.height/2-stage.y-stage.height/2)<1
   },'live image moved on resize',3000)
   verify(+$('#sideGrip').ariaValueMax===Math.max(228,Math.min(520,Math.floor(innerWidth*.42))),'stale inspector width')
   verify($('.rail').inert&&action('live.stop')&&shot().id===original,'resize changed edit lock or session')
  }
  verify($$('.viewActions').length===1&&$('#livePause').hidden,'duplicate transport on re-enable')
  await capture('collaboration')
  await signal('guest')
  await until(()=>tabs.some(t=>t.live&&t.target!==original&&t.name.includes('另一幅')),'no background watcher for concurrent request')
  const guest=tabs.find(t=>t.live&&t.target!==original)
  verify(current===viewer&&shot().id===original,'second Agent stole live focus')
  activate(guest)
  await until(()=>shot()?.name==='另一幅'&&shot().status==='saved','switch to second watcher')
  verify(shot().id!==original,'mixed streams')
  activate(viewer)
  await until(()=>shot()?.id===original&&action('live.stop'),'resume first view')
  closeTab(guest.id)
  verify(current===viewer&&shot().id===original,'closing other watcher interrupted first')
  activate(originalProject)
  await until(()=>current===originalProject&&originalProject.writer,'locked editor reopened too early')
  verify(initialRevision===current.revision,'advanced under a writer')
  verify((await desktop.send('reload',originalProject,{backgroundOpen:true})).writing,'stale editor reloaded under a writer')
  key('z');key('Z',true);key('N',true);key('s')
  stroke(current,120,50)
  await current.queue
  verify(!gesture&&!current.ink.length&&!dirty(current)&&current.revision===initialRevision,'locked editor accepted input')
  let rejected=false
  try{await desktop.send('edit',current,{kind:'stroke',layer:selected().ref,args:{path:[[6,6]],size:6,color:'red'}})}catch(e){rejected=e.message.includes('Agent')}
  verify(rejected&&$('.rail').inert,'background edited a reserved file')
  activate(viewer)
  await until(()=>current===viewer&&action('live.stop'),'resume after locked editor')
  click('liveInfo');verify(dialog.querySelector('textarea').value.endsWith('潮汐.photomind'),'copyable path')
  click('dismiss',dialog)
  action('project.copy').click()
  action('project.copy')?.click()
  await until(()=>current.native,'opened a draft')
  verify(!current.path&&current.layers.length===2&&dirty(current),'fork must be detached')
  const fork=current
  key('N',true);await fork.queue
  verify(fork.layers.length===3,'new layer in detached copy')
  stroke(fork,45,85);await fork.queue
  verify(selected().count===1,'stroke in detached copy')
  verify(await desktop.saveProject(fork)&&fork.path!==viewer.shot.path,'fork overwrote the source')
  verify(tabs.filter(t=>t.native&&t!==originalProject).length===1,'double click created two forks')
  await signal('forked')
  closeTab(current.id,true)
  await until(()=>current===viewer&&action('live.stop'),'return to locked view')
  action('live.stop').click()
  click('dismiss',dialog)
  verify(!shot().stopped,'cancel did not restore viewer')
  action('live.stop').click()
  click('liveStopConfirm',dialog)
  await until(()=>shot()?.stopped&&action('project.open'),'stop acknowledged')
  verify(shot().status==='saved'&&shot().count===2&&shot().layers[0].count===1,'stale preview or partial edit survived stop')
  await signal('stopped')
  const expected=shot().revision
  action('project.open').click()
  await until(()=>current===originalProject&&$('[data-act=cancelReload]'),'show background sync')
  verify($('.rail').inert&&current.revision===initialRevision,'released old canvas before refresh')
  click('cancelReload')
  await until(()=>!current.checking&&current.external,'cancel sync')
  verify(current.revision===initialRevision&&tabs.includes(viewer),'cancel lost editor or viewer')
  activate(viewer)
  await until(()=>shot()?.stopped&&action('project.open')&&!viewer.taking,'resume handover')
  action('project.open').click()
  await until(()=>current.native&&current.layers&&!tabs.includes(viewer),'take over in editor')
  verify(current.revision===expected&&current.revision!==initialRevision,'stale revision after handover')
  verify(current===originalProject&&!current.checking&&!current.writer&&!$('.rail').inert&&current.layers.length===2,'editor remained locked or duplicate')
  const art=current
  stroke(art,15,30);await art.queue
  verify(dirty(art)&&selected().count===2,'manual stroke')
  const strokeRev=art.revision
  await desktop.edit(art,selected(),'move','移动图层',{translate:[10,15]})
  verify(art.revision!==strokeRev&&selected().count===2,'layer transform after handover')
  const moved=art.revision
  key('z');key('z')
  activate(tabs.find(isSession))
  await art.queue
  verify(art.revision===expected&&!dirty(art),'undo while switching tabs lost saved revision')
  activate(art)
  key('Z',true);key('Z',true);await art.queue
  verify(art.revision===moved&&dirty(art),'redo after tab switch lost human work')
  verify(await desktop.saveProject(art),'save after handover')
  await signal('taken')
  await until(async()=> (await state()).rows.some(r=>r.name==='第九幅'&&r.connected),'ninth canvas')
  verify((await state()).rows.some(r=>r.name==='另一幅'&&!r.connected),'evicted preview still locked')
  await capture('taken')
  const rest=(await state()).rows
  const openWatch=async (n,count)=>{
   const name='other'+n,id=rest.find(r=>r.name===name&&r.connected)?.id
   verify(id,'no watch '+name)
   liveUI.handle('follow',id)
   await until(()=>shot()?.id===id&&shot().count===count&&shot().layers?.length,'watch '+name)
  }
  for(let i=0;i<4;i++)await openWatch(i,1)
  await signal('four-tabs')
  await until(async()=> (await state()).rows.some(r=>r.name==='other1'&&r.count===2&&r.status==='saved'),'hidden save')
  verify(shot()?.name==='other3','background saved frame stole focus')
  await openWatch(0,1)
  await openWatch(1,2)
  verify($('#liveImage').getContext('2d').getImageData(1,1,1,1).data.join()==='128,0,128,255','stale parked frame')
  await signal('caught-up')
  // Start loading while unlocked, then let the Agent return before the
  // background loader can commit. Do not rely on a timer to hit this race.
  verify((await desktop.send('reload',art,{backgroundOpen:true})).opening,'expected a pending editor refresh')
  await signal('return-ready')
  await until(async()=> (await state()).rows.some(r=>r.connected&&!r.stopped&&r.path===art.path),'missing returning writer')
  verify((await desktop.send('reloadPoll',art)).writing,'pending reload replaced the active writer')
  activate(art)
  await until(()=>art.writer&&$('.rail').inert,'Agent could not reclaim saved file')
  verify(art.revision===moved&&!dirty(art),'unexpected mutation during second handover')
  liveUI.handle('follow',art.writer)
  // A parked frame can show its active layer before the plugin receives
  // permission to request the complete inventory on the next heartbeat.
  await until(()=>shot()?.status==='saved'&&action('live.stop')&&shot().layers?.length===3&&
   $$('.layer').length===3&&$('.layer.selected')?.innerText.includes('续画'),'missing returned layers')
  const before=shot().revision
  verify(shot().layers.length===3&&before!==moved,'missing Agent changes')
  action('live.stop').click()
  await signal('confirming')
  await until(()=>shot()?.status==='saved'&&shot().revision!==before,'save while confirming stop')
  const latest=shot().revision
  click('liveStopConfirm',dialog)
  await until(()=>shot()?.stopped&&action('project.open'),'second stop failed')
  action('project.open').click()
  await until(()=>current===art&&!current.writer&&!current.checking&&art.revision===latest,'failed to return editor')
  verify(art.layers.length===3&&art.layers.some(l=>l.name==='近景'&&l.count===2)&&
   art.layers.some(l=>l.name==='续画'&&l.count===2)&&!dirty(art),'lost manual work or a late save after round trip')
  await signal('returned')
  desktop.handoff(art)
  click('reviewDraft',dialog)
  await until(()=>$('#reviewTask'),'missing review editor')
  $('#reviewTask').value='局部补色'
  $('#reviewLayer').value=art.layers.find(l=>l.name==='续画').ref
  const mark=(kind,box,note='')=>{
   $('#reviewKind').value=kind
   $('#reviewKind').onchange()
   $('#reviewNote').value=note
   $('#reviewBox').value=box
   $('#reviewBox').oninput()
   $('#reviewAdd').click()
  }
  mark('within','0,0,200,200')
  mark('protect','150,140,185,185')
  mark('note','25,30,100,100','加一笔暖色')
  await capture('review-brief')
  $('#reviewCreate').click()
  await until(()=>$('#copyText')?.value.includes('review-'),'working copy not issued')
  verify(!$('#copyText').value.includes('潮汐.photomind'),'brief targeted the master')
  click('dismiss',dialog)
  await signal('review-issued')
  await until(async()=> (await state()).rows.some(r=>r.name==='交回标记'),'work copy not ready')
  desktop.handoff(art)
  click('reviewReturn',dialog)
  await until(()=>dialog.querySelector('[data-receive]'),'cannot accept reviewed work')
  verify(art.revision===latest&&dialog.textContent.includes('加一笔暖色'),'review changed base or lost note')
  await capture('review-compare')
  dialog.querySelector('[data-receive]').click()
  await until(()=>art.revision!==latest&&!art.pending,'adoption failed')
  verify(dirty(art)&&art.layers.find(l=>l.name==='续画').count===4,'missing multi-save changes')
  key('z');await art.queue
  verify(art.revision===latest&&!dirty(art),'review should undo in one step')
  key('Z',true);await art.queue
  verify(await desktop.saveProject(art),'save reviewed work')
  await signal('review-saved')
  log.ok=!log.errors.length
 }
 async function pairing(){
  await until(()=>current.live&&current.target===-1,'--watch should arm before the first drawing')
  showList()
  click('livePair',pop)
  await until(()=>current.live&&dialog.open&&$('#copyText')?.value.includes('IMPASTO_LIVE_FILE'),'workspace instructions')
  const path=(await state()).pair
  verify(path&&$('#copyText').value.includes(JSON.stringify(path)),'pairing target')
  await capture('instructions')
  // Check the copy action and manual fallback without changing the OS clipboard.
  const execute=document.execCommand
  try{
   document.execCommand=()=>false
   click('liveCopy',dialog)
   verify(dialog.open&&$('.liveCopy').open&&$('#copyText').selectionEnd===$('#copyText').value.length,'manual copy fallback')
   document.execCommand=command=>command==='copy'
   click('liveCopy',dialog)
   verify(!dialog.open,'successful copy should return to the waiting tab')
  }finally{document.execCommand=execute}
  await until(async()=> (await state()).selected===-2,'waiting for paired producer')
  await signal('paired')
  await until(()=>shot()?.status==='preview'&&rgb()==='234,113,71,255','unsaved sandbox strokes',75000)
  log.early=shot()
  const folderCanvas=$('#liveImage')
  verify(shot().name==='沙洲'&&shot().source==='Python','sandbox stream name')
  await signal('orange')
  const seen=new Set()
  await until(()=>{
   seen.add(shot().count)
   return shot().status==='saved'&&rgb()==='35,94,162,255'
  },'saved sandbox strokes')
  log.updates=seen.size
  log.saved=shot()
  verify(folderCanvas===$('#liveImage'),'folder frame not reused')
  verify(seen.size>=4&&shot().count===27,'incremental sandbox frames')
  await signal('blue')
  await until(()=>$('#liveMode').textContent==='已保存 · 等待续画','producer still connected')
  verify(!$('#liveSaved').hidden,'open paired local project')
  click('liveOpen',$('.liveTop'))
  await until(()=>current.native&&current.revision===log.saved.revision,'paired editor')
  verify(!dirty(current),'paired editor dirty')
  closeTab(tabs.find(t=>t.live).id)
  await until(async()=>!(await state()).pair,'unpair')
  await signal('unpaired')
  verify(!log.errors.length,'runtime errors')
  log.ok=true
 }
 async function checkProject(){
  const digest=async canvas=>{
   const rgba=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
   const bytes=await crypto.subtle.digest('SHA-256',rgba)
   return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('')
  }
  await until(()=>current.live&&current.target===-1,'watch startup')
  await signal('ready')
  await until(()=>shot()?.status==='saved','previous saved version',55000)
  log.prior=shot()
  await signal('prior')
  await until(()=>shot()?.status==='saved'&&shot().generation>log.prior.generation,'last save',55000)
  log.final=shot()
  verify(log.prior.id===log.final.id,'lost project identity')
  const preview=$('#liveImage')
  log.watchSize=[preview.width,preview.height]
  log.watchHash=await digest(preview)
  await capture('final')
  const start=performance.now()
  click('liveOpen',$('.liveTop'))
  await until(()=>current.native&&current.layers&&$('#art'),'saved native canvas',55000)
  log.openMs=Math.round(performance.now()-start)
  verify(current.revision===log.final.revision&&!dirty(current),'wrong native version')
  const startSettings=performance.now()
  click('settings',head)
  verify($('#prefFollow')?.offsetWidth,'appearance settings')
  log.settingsMs=+(performance.now()-startSettings).toFixed(1)
  closeTab(current.id)
  await until(()=>current.native&&current.frame&&current.layers,'full native frame',55000)
  log.completeMs=Math.round(performance.now()-start)
  log.editorSize=[current.frame.width,current.frame.height]
  log.editorHash=await digest(current.frame)
  // The driver checks each surface against the native file at its own resolution.
  if(log.watchSize.join()===log.editorSize.join())
   verify(log.editorHash===log.watchHash,'live pixels differ from the opened canvas')
  await capture('editor-final')
  await signal('delivered')
  verify(!log.errors.length,'runtime errors')
  log.ok=true
 }
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 try{
  await until(()=>desktop.enginePath()&&(window.__pairOnly||window.__perf||$('.allProjects')),'startup')
  if(window.__collaboration){await coEdit();return}
  if(window.__scene==='discovery'){await discovery();return}
  if(window.__scene==='pixels'){await pixelViews();return}
  if(window.__scene==='targets'){await targets();return}
  if(window.__perf){await checkProject();return}
  verify((await state()).enabled,'live must be on')
  if(window.__pairOnly){await pairing();return}
  const frame=$('.frameButtons')
  verify(frame?.children.length===3&&frame.offsetHeight&&$('.tab.here')?.offsetWidth,'caption buttons')
  log.frame=(await desktop.send('measure')).frame
  verify(log.frame.top<=log.frame.left+2,'native caption should be hidden')
  const maximize=frame.querySelector('[data-frame=maximize]')
  for(const restore of [!log.frame.maximized,log.frame.maximized]){
   maximize.click()
   await until(()=>maximize.title===(restore?'还原':'最大化'),'toggle window size')
   const currentFrame=(await desktop.send('measure')).frame
   verify(currentFrame.maximized===restore&&currentFrame.top<=currentFrame.left+2,'restored window caption')
  }
  click('settings',head)
  verify(frame.offsetHeight&&frame.offsetHeight<=$('.prefBody').offsetTop,'settings caption')
  click('theme:dark')
  $('#uiPreset').value='github'
  $('#uiPreset').dispatchEvent(new Event('change'))
  const token=name=>getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  verify(token('--accent')==='#1F6FEB'&&token('--stage')==='#151515','dark GitHub palette')
  await capture('appearance')
  click('section:updates')
  await until(()=>$('#updatePane')?.textContent.includes('PhotoMind'),'version in settings')
  log.updatesPage=$('#updatePane').textContent
  verify(desktop.updates.canRestart(),'clean session blocks updates')
  const guide=current.guide
  current.guide+='未保存'
  verify(!desktop.updates.canRestart(),'unsaved settings lost on restart')
  current.guide=guide
  await capture('updates')
  await updateChoices()
  click('section:appearance')
  const hex=$('.uiColor input[type=text]')
  hex.value='34abcd'
  hex.dispatchEvent(new Event('change'))
  click('theme:light')
  verify(token('--accent')==='#198BF5','light palette isolation')
  await capture('light-settings')
  click('theme:dark')
  verify(token('--accent')==='#34ABCD','custom accent persists')
  $('#uiReset').click()
  click('theme:light')
  closeTab(current.id)
  showList()
  click('liveHow',pop)
  verify($('#copyText').value.includes(desktop.enginePath()),'missing installed interpreter path')
  const oldCopy=document.execCommand
  try{
   document.execCommand=command=>command==='copy'
   click('liveCopy:wait',dialog)
  }finally{document.execCommand=oldCopy}
  await until(async()=>current.live&&(await state()).selected===-1,'copy should arm the waiting tab')
  const watch=current
  verify(!current.layers&&!dirty(current),'watching must not create a writable project')
  await capture('waiting')
  await signal('ready')
  await until(()=>shot()?.status==='preview'&&shot().layer==='灯火'&&rgb()==='234,113,71,255','unsaved orange paint')
  log.early=shot()
  verify(getComputedStyle($('#liveMode'),'::before').backgroundColor==='rgb(25, 139, 245)','blue live indicator')
  verify(!desktop.updates.canRestart(),'update interrupted live viewing')
  const liveCanvas=$('#liveImage')
  const detail=$('#liveStage .followPanel')
  verify(shot().focus?.length===4&&detail?.offsetWidth>160,'loupe geometry')
  const right=detail.offsetLeft,originalWidth=detail.offsetWidth
  detail.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}))
  verify(detail.offsetLeft<right&&read('followPosition'),'move loupe')
  detail.dispatchEvent(new KeyboardEvent('keydown',{key:'+',bubbles:true}))
  verify(detail.offsetWidth>originalWidth&&read('followWidth'),'resize loupe')
  detail.dispatchEvent(new WheelEvent('wheel',{deltaY:-100,bubbles:true}))
  verify(+read('followZoom')>1,'zoom loupe')
  detail.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))
  verify(detail.offsetLeft===right&&detail.offsetWidth===originalWidth&&!read('followZoom'),'reset loupe')
  await capture('follow')
  verify(shot().name==='码头'&&shot().source==='Python','SDK stream name')
  showList();click('liveHow',pop)
  verify(dialog.querySelector('[data-act="liveCopy"]'),'copy while watching should keep the selected canvas')
  click('dismiss',dialog)
  verify(!$('#liveSaved').hidden&&$('#liveMode').classList.contains('on'),'read-only preview and open saved')
  click('liveOne')
  click('livePause')
  verify(current.paused&&current.zoom===1,'freeze at 100%')
  await signal('first')
  await until(async()=> (await state()).rows[0]?.count>log.early.count,'second edit')
  await pause(350)
  verify(rgb()==='234,113,71,255'&&shot().count===log.early.count,'paused frame changed')
  click('livePause')
  await until(()=>rgb()==='35,94,162,255','resume after stroke')
  verify(current.zoom===1,'zoom reset')
  verify(liveMode()==='natural','default natural playback')
  await pause(750)
  const initial=shot().count,counts=new Set()
  await signal('second')
  await until(()=>{
   if(shot()?.label==='逐笔验证')counts.add(shot().count-initial)
   return counts.has(8)
  },'paced batch')
  log.strokes=[...counts]
  verify(log.strokes.join()==='1,2,3,4,5,6,7,8','missed an intermediate stroke '+log.strokes)
  await signal('strokes')
  const burst=[],startBurst=performance.now()
  await until(()=>{
   const n=shot().count-initial-8
   if(n>0&&burst.at(-1)!==n)burst.push(n)
   return n===542
  },'burst did not reach last stroke',30000)
  log.burst=burst
  log.burstMs=Math.round(performance.now()-startBurst)
  verify(burst[0]<=3&&burst.length>=150&&burst.some(x=>x>150&&x<350)&&burst.every((x,i)=>!i||x>burst[i-1]),'bursty strokes '+burst)
  await signal('burst')
  await until(()=>shot().status==='preview'&&shot().label==='试一笔'&&rgb()==='30,41,59,255','batch preview')
  await signal('batch')
  await until(()=>shot().status==='rollback'&&rgb()==='35,94,162,255','rollback after failed batch')
  await signal('rollback')
  await until(()=>shot().status==='saved'&&shot().count===log.early.count+1,'saved frame')
  verify(liveCanvas===$('#liveImage'),'live canvas not reused')
  log.after=await desktop.send('measure')
  verify(!log.after.worker,'watch-only started a desktop engine')
  const startOpen=performance.now()
  click('liveOpen',$('.liveTop'))
  await until(()=>current.native&&current.layers,'open actual saved project')
  const editor=current
  log.openMs=Math.round(performance.now()-startOpen)
  const startSettings=performance.now()
  click('settings',head)
  verify($('#prefFollow'),'open appearance from canvas')
  log.settingsMs=+(performance.now()-startSettings).toFixed(1)
  closeTab(current.id)
  verify(current===editor,'return from settings to saved canvas')
  const grip=$('#sideGrip'),side=$('#side'),art=$('#art'),width=side.offsetWidth
  const boundary=side.getBoundingClientRect().left
  verify(document.elementFromPoint(boundary,grip.getBoundingClientRect().top+12)===grip,'unreachable sidebar divider')
  function adjust(key){grip.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}))}
  adjust('ArrowLeft')
  verify(side.offsetWidth===width+8&&+read('sideWidth')===width+8,'sidebar width')
  adjust('Home')
  verify(side.offsetWidth===228&&$('.layerHead').scrollWidth<=side.offsetWidth,'minimum sidebar width')
  zoom(1.5)
  const manual=editor.zoom
  adjust('End')
  verify(editor.zoom===manual&&art===$('#art')&&side.offsetWidth<=innerWidth*.42,'sidebar reset zoom or canvas')
  grip.dispatchEvent(new MouseEvent('dblclick',{bubbles:true}))
  verify(side.offsetWidth===width&&!read('sideWidth'),'reset sidebar')
  click('fit')
  verify(!dirty(editor)&&editor.name==='码头'&&editor.revision===watch.shot.revision,'saved editor state')
  await desktop.play(editor)
  await until(()=>$('#replay[open]')&&$('#seek').max>0,'open native replay')
  $('#seek').value=1
  $('#seek').dispatchEvent(new Event('input'))
  const switchTo=tab=>{
   const node=head.querySelector('[data-tab="'+tab.id+'"]')
   const rect=node.getBoundingClientRect()
   const hit=document.elementFromPoint(rect.x+rect.width/2,rect.y+rect.height/2)
   verify(node.contains(hit),'tab blocked by replay')
   hit.click()
   verify(current===tab,'tab did not switch')
  }
  switchTo(watch)
  verify(!$('#replay')&&!page.inert,'background replay still active')
  switchTo(editor)
  await until(()=>$('#replay output')?.dataset.step==='1','restore replay position')
  verify($('#toggleReplay').title.includes('播放'),'returned replay must be paused')
  const choose=(selector,value)=>{
   $(selector).value=value;$(selector).dispatchEvent(new Event('change'))
  }
  choose('#rate','30')
  switchTo(watch);switchTo(editor)
  verify($('#replay output')?.dataset.step==='1'&&$('#rate').value==='30','restore rendered frame and rate synchronously')
  switchTo(editor)
  verify($('#replay[open]'),'clicking own tab must not dismiss player')
  if(!$('#track').disabled){
   choose('#track','edits')
   $('#seek').value=1;$('#seek').dispatchEvent(new Event('input'))
   choose('#rate','2')
   switchTo(watch);switchTo(editor)
   await until(()=>$('#replay output')?.dataset.track==='edits','restore project history mode')
   verify(+$('#seek').value===1&&$('#rate').value==='2','restore history speed and step')
   choose('#track','original')
   await until(()=>$('#replay output')?.dataset.track==='original','restore independent stroke position')
   verify(+$('#seek').value===1&&$('#rate').value==='30','switching tracks reset the stroke position')
  }
  $('#prevMark').click()
  await until(()=>$('#replay output')?.dataset.step==='0','move after resuming renderer')
  $('#endReplay').click()
  await until(()=>!$('#replay')&&!page.inert,'release editor after replay')
  switchTo(tabs.find(isSession))
  const rows=()=>$$('.projectScroll .sample')
  await until(()=>rows().length===4&&rows()[1].querySelector('img'),'four recent projects with previews')
  verify(rows()[0].textContent.includes('码头')&&rows()[1].textContent.includes('岸线47'),'merge opened and saved projects')
  const directory=tabs.find(t=>t.kind==='directory')
  switchTo(directory)
  await until(()=>$('.shelf .bar b')?.textContent.includes('49 个工程')&&
   desktop.recents().length===49,'all projects including older Agent saves')
  for(const mode of ['list','grid']){
   click(mode)
   const region=$('.projectScroll')
   region.scrollTop=region.scrollHeight
   await until(()=>region.scrollTop>0&&region.querySelector('[data-row="48"] .sample')?.textContent.includes('岸线0'),
    'scroll directory to oldest project '+mode)
  }
  const search=$('#projectQuery')
  search.value='岸线0';search.dispatchEvent(new Event('input'))
  verify(rows().length===1,'search beyond forty projects')
  rows()[0].click()
  await until(()=>current.native&&current.name==='岸线0','open an old project')
  closeTab(current.id)
  await until(()=>current===directory,'return to directory')
  switchTo(tabs.find(isSession))
  await until(()=>rows().length===4&&rows()[0].textContent.includes('岸线0'),'keep closed project in history')
  rows()[0].click()
  await until(()=>current.native&&current.name==='岸线0','reopen project from history')
  closeTab(current.id)
  await until(()=>isSession(current),'close reopened tab')
  switchTo(editor)
  await until(()=>editor.writer&&page.classList.contains('externalLock')&&$('.rail').inert,'core writer lock')
  const held=editor.revision
  await desktop.edit(editor,selected(),'stroke','写入保护',{path:[[80,94]],color:'teal',size:14})
  verify(!dirty(editor)&&editor.revision===held,'edited leased original without plugin')
  await signal('editor-held')
  await until(()=>!editor.writer&&!editor.checking&&!$('.rail').inert,'release core lock')
  await desktop.edit(editor,selected(),'stroke','本地修改',{path:[[80,94]],color:'teal',size:14})
  const revision=editor.revision
  verify(dirty(editor),'dirty editor')
  await signal('editor')
  await until(async()=> (await state()).rows.some(r=>r.source==='MCP'&&r.status==='trial'),'new MCP stream',39000)
  await until(()=>Number($('.liveButton b').textContent)>=1&&!$('.liveButton b').hidden,'activity count')
  verify(current===editor&&current.revision===revision,'external activity stole focus')
  showList()
  await until(()=>$$('#pop .watchEntry').some(b=>b.innerText.includes('MCP')),'list MCP')
  await capture('list')
  const choice=$$('#pop .watchEntry').find(b=>b.innerText.includes('MCP'))
  verify(choice.innerText.includes('海岬灯塔'),'stream names')
  choice.click()
  await until(()=>current.live&&current!==watch&&shot()?.source==='MCP'&&shot().status==='trial','MCP trial canvas')
  verify(tabs.includes(watch)&&watch.shot?.source==='Python','second Agent overwrote first watcher')
  verify(shot().size[0]===1800&&current.image.width===1440&&current.image.height===960,'large preview scale')
  verify(shot().layer==='海鸥'&&!current.paused,'MCP layer')
  log.trial=shot()
  click('liveFit')
  applyTheme()
  await capture('trial')
  await signal('trial')
  await until(()=>shot().status==='saved'&&shot().source==='MCP','MCP save')
  log.saved=shot()
  await capture('view')
  click('toggleTheme',head)
  await capture('dark')
  click('toggleTheme',head)
  await signal('accepted')
  await until(()=>$('#liveMode').textContent==='已保存 · 等待续画','source closed')
  verify(current.image&&shot().status==='saved','final frame lost')
  document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}))
  verify(current===editor&&dirty(editor)&&editor.revision===revision,'lost local changes')
  await until(async()=> (await state()).selected===0,'release watch')
  showList();click('liveToggle',pop)
  await until(async()=>!(await state()).enabled,'disabled')
  verify(!(await state()).rows.length,'cleared sessions')
  await signal('disabled')
  showList()
  await until(()=>$('#pop').innerText.includes('开启本机实时预览'),'disabled menu')
  click('liveToggle',pop)
  await until(async()=> (await state()).enabled,'restart live feed')
  await signal('restart')
  await until(async()=> (await state()).rows.some(r=>r.source==='Python'),'reconnect after opt-out')
  verify(current===editor&&current.revision===revision,'reconnection stole focus')
  showList();click('liveNext',pop)
  await until(async()=> (await state()).selected===-1,'wait for CLI activity')
  const cliViewer=current
  connection('appearance')
  verify($('#prefFollow').checked,'follow default')
  $('#prefFollow').click()
  const mode=$('#prefLiveMode')
  verify(mode?.value==='natural'&&mode.options.length===3,'natural preference')
  mode.value='follow'
  mode.dispatchEvent(new Event('change'))
  verify(liveMode()==='follow'&&$('#liveHint').textContent.includes('紧跟'),'follow preference')
  mode.value='fast'
  mode.dispatchEvent(new Event('change'))
  verify(read('liveMode')==='fast','save fast mode')
  closeTab(current.id)
  verify(current===cliViewer&&current.live,'return to live drawing')
  await signal('cli')
  await until(()=>shot()?.source==='CLI'&&shot().status==='saved'&&rgb()==='234,113,71,255','short CLI process')
  verify(!$('.followPanel')&&read('followDetail')==='0','disabled loupe should allocate nothing')
  const stream=shot().id
  await signal('cli-first')
  await until(()=>shot()?.source==='CLI'&&shot().status==='saved'&&rgb()==='35,94,162,255','CLI reconnect')
  verify(shot().id===stream&&shot().count===2,'CLI project should resume one stream')
  log.cli=shot()
  await until(()=>$('#liveMode').textContent==='已保存 · 等待续画','CLI disconnect')
  await signal('cli-last')
  await until(()=>shot()?.source==='Python'&&shot().status==='saved'&&rgb()==='212,80,34,255','previous writer')
  await signal('overlap')
  await until(()=>shot()?.source==='CLI'&&shot().status==='saved'&&rgb()==='20,40,60,255','follow a save from an overlapping process',6000)
  await pause(1100)
  verify(shot().id===stream&&rgb()==='20,40,60,255','old producer took over the saved painting')
  log.handover=shot()
  await signal('handover')
  await until(()=>shot()?.status==='saved'&&shot().generation>log.handover.generation&&rgb()==='212,80,34,255','newer save after undo')
  log.undo=shot()
  verify(shot().count<log.handover.count&&shot().id===stream,'must follow undo even with fewer marks')
  await signal('undo')
  await until(async()=> (await state()).rows.some(r=>r.name==='副本'&&r.status==='saved'),'independent copy')
  verify(shot().id===stream&&shot().name==='航标'&&rgb()==='212,80,34,255','Save As hijacked watch')
  verify((await state()).rows.some(r=>r.id===stream&&!r.connected),'old path still held after Save As')
  await signal('copy')
  await until(()=>$('#liveMode').textContent==='最后画面未送达','missing final frame must not say saved')
  verify(!$('#liveDetail').textContent.includes('已保存')&&rgb()==='212,80,34,255','misleading stale artwork')
  click('liveOpen',$('.liveTop'))
  await until(()=>current.native&&current.name==='航标'&&current.layers,'open after interrupted transfer')
  log.recovered=current.revision
  verify(current.revision!==log.undo.revision&&current.frame.getContext('2d').getImageData(30,30,1,1).data[2]===153,'recover disk pixels')
  closeTab(current.id)
  await signal('interrupted')
  // Forward --watch while a dialog blocks tab activation. Let a short CLI
  // drawing finish before the viewer can request any pixels.
  verify(current.live,'return to watcher')
  closeTab(current.id)
  await until(async()=> (await state()).selected===0,'close before activation')
  showList();click('liveHow',pop)
  await signal('cold')
  await until(async()=>{
   const s=await state(),r=s.rows.find(row=>row.id===s.selected)
   return r?.source==='CLI'&&r.status==='saved'&&!r.connected&&!s.behind
  },'pending --watch missed a short-lived writer')
  verify(dialog.open&&current===editor&&dirty(editor),'activation discarded local work')
  click('dismiss',dialog)
  await until(()=>tabs.some(t=>t.live&&t.name.includes('海岬灯塔')),'background launch missing')
  verify(current===editor&&dirty(editor),'watch activation stole focus')
  activate(tabs.find(t=>t.live&&t.name.includes('海岬灯塔')))
  await until(()=>shot()?.source==='CLI'&&shot().name==='海岬灯塔'&&shot().status==='saved','final frame of short script on large project')
  verify(shot().count===log.saved.count+1&&current.image.width===1440,'cold CLI final image')
  log.cold=shot()
  connection('appearance')
  verify(!$('#prefFollow').checked,'restore disabled loupe')
  $('#prefFollow').click()
  verify($('#prefLiveMode').value==='fast','restore fast mode')
  $('#prefLiveMode').value='follow'
  $('#prefLiveMode').dispatchEvent(new Event('change'))
  await signal('cold-final')
  verify(!log.errors.length,'runtime errors')
  log.ok=true
 }catch(e){
  log.tabs=tabs.map(t=>[t.id,t.name,t.target,t.writer]);log.failure=String(e);log.stack=e.stack;log.message=$('#toast')?.textContent
  log.mode=$('#liveMode')?.textContent
  log.detail=$('#liveDetail')?.textContent
  try{log.state=await state();await capture('failed')}catch{}
 }finally{
  for(const [key,value] of preferences){
   if(value===null)localStorage.removeItem('photomind.ui.'+key)
   else save(key,value)
  }
  window.__report=log
 }
})()
