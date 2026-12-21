// This file is embedded into the Windows host and runs only in --self-test.
(async()=>{
 const log={ok:false,errors:[],samples:[],steps:[]}
 // A previous live smoke test can exit while tracking is disabled.
 const previousFollow=localStorage.getItem('photomind.ui.followDetail')
 localStorage.removeItem('photomind.ui.followDetail')
 const step=name=>log.steps.push(name)
 const assert=(ok,msg)=>{if(!ok)throw new Error(msg)}
 const fits=(selector,context='')=>{
  const node=$(selector)
  assert(node&&node.clientWidth>0&&node.scrollWidth<=node.clientWidth+1,
   context+' horizontal overflow '+selector+' '+node?.scrollWidth+'/'+node?.clientWidth)
 }
 const visible=selector=>{
  const node=$(selector),r=node?.getBoundingClientRect()
  assert(r&&r.width>0&&r.height>0&&node.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),'unreachable '+selector)
 }
 const delay=ms=>new Promise(r=>setTimeout(r,ms))
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 const wait=async(fn,msg,ms=16000)=>{
  const until=performance.now()+ms
  while(!fn()){
   if(performance.now()>until)throw Error(msg+' '+($('#toolError')?.textContent||$('#techMessage')?.textContent||$('#toast')?.textContent||''))
   await delay(40)
  }
 }
 const act=name=>{
  const b=$('[data-act="'+name+'"]')
  assert(b&&!b.disabled&&!b.closest('[inert]'),'missing or disabled: '+name)
  b.click()
 }
 const capture=async name=>{await delay(180);await desktop.send('capture',null,{name})}
 const measure=async name=>{log[name]=await desktop.send('measure')}
 const inspect=()=>Array.from($('#art').getContext('2d').getImageData(90,125,1,1).data)
 const shelfClick=op=>{
  const b=$('#dialog [data-tool="'+op+'"]')
  assert(b&&!b.disabled,'tool button '+op)
  b.click()
 }
 const chooseTool=async op=>{
  const row=$('#toolList [data-op="'+op+'"]')
  assert(row,'catalog '+op)
  row.click()
  await wait(()=>$('#toolDetail .toolTitle'),'tool detail '+op)
 }
 try{
  step("home")
  await wait(()=>$('.tabs .tab')&&$('.emptyProjects')&&!$('.sample'),'clean recent projects')
  if(window.__canvasBench){
   const small=await desktop.create('小画布',640,480,'白色')
   const large=await desktop.create('4K',3840,2160,'白色')
   const digest=()=>Array.from(sampleArt($('#art'),90,125)).join()
   assert(digest()==='255,255,255,255','invalid initial frame')
   log.switchMs=[];log.activateMs=[];log.readbackMs=[];log.zoomMs=[]
   const source=CanvasRenderingContext2D.prototype.drawImage
   let copies=0
   CanvasRenderingContext2D.prototype.drawImage=function(im,...args){
    if(this.canvas.id==='art'&&im.width===3840)copies++
    return source.call(this,im,...args)
   }
   for(let i=0;i<7;i++){
    activate(small)
    const start=performance.now()
    activate(large)
    const mounted=performance.now()
    log.activateMs.push(+(mounted-start).toFixed(2))
    assert(digest()==='255,255,255,255','lost large frame')
    const checked=performance.now()
    log.readbackMs.push(+(checked-mounted).toFixed(2))
    log.switchMs.push(+(checked-start).toFixed(2))
    const view=$('#viewport'),r=view.getBoundingClientRect(),before=large.zoom
    const t=performance.now()
    for(let j=0;j<120;j++)view.dispatchEvent(new WheelEvent('wheel',{
     clientX:r.left+r.width*.4,clientY:r.top+r.height*.6,deltaY:j%2?10:-10,cancelable:true}))
    view.getBoundingClientRect()
    log.zoomMs.push(+(performance.now()-t).toFixed(2))
    assert(Math.abs(large.zoom-before)<1e-6,'unbalanced zoom')
    await delay(50)
   }
   const test=surface(3,3),ctx=test.getContext('2d')
   ctx.fillStyle='#123456';ctx.fillRect(1,1,1,1)
   assert(sampleArt(test,1.9,1.1).join()==='18,52,86,255','eyedropper should floor coordinates')
   assert(sampleArt(test,1,0)[3]===0,'eyedropper leaked previous color')
   log.copies=copies
   CanvasRenderingContext2D.prototype.drawImage=source
   log.ok=!log.errors.length
   return
  }
  await measure('home')
  log.viewport=[innerWidth,innerHeight,devicePixelRatio]
  log.initialAssets=performance.getEntriesByType('resource').map(r=>r.name.split('/').slice(-2).join('/'))
  assert(!log.initialAssets.some(s=>/replay|art\.webp|tools\.js|plugin-manager|live-views|view-worker|\.pmpack/.test(s))&&!log.home.worker,'non-lazy home')
  await capture('home')
  assert($('[data-act=toolShelf]'),'tool shelf visible on home')
  act('settings')
  assert(!head.offsetHeight&&getComputedStyle($('.prefTitle h2')).userSelect==='text','selectable settings')
  await capture('settings-appearance')
  const groups=()=>$$('.settingGroup:not([hidden])').map(g=>g.querySelector('h3').textContent).join('/')
  const find=word=>{const input=$('#findSetting');input.value=word;input.dispatchEvent(new Event('input'))}
  assert(groups()==='应用/Agent/扩展与更新'&&$('.settingGroup [aria-current]').dataset.act==='section:appearance','settings groups')
  find('扩展 人机协作')
  assert(groups()==='扩展与更新'&&$$('.settingGroup button:not([hidden])').length===1,'unrelated groups in search')
  find('no-such-option')
  assert(!groups()&&!$('#noSetting').hidden,'empty setting search')
  find('');assert(groups()==='应用/Agent/扩展与更新'&&$('#noSetting').hidden,'restore categories')
  act('section:agents')
  const change=(id,value)=>{const node=$(id);node.value=value;node.dispatchEvent(new Event('change'))}
  for(const name of ['Cursor','DeepSeek Harness']){
   change('#prefAgent',name)
   assert(!$('.modelPick')&&$('.prefBody').innerText.includes('在 '+name+' 中选择模型'),'manual client settings')
  }
  await capture('settings-external')
  change('#prefAgent','Google Antigravity')
  assert(provider==='Google Antigravity','preferred client')
  log.agy=desktop.canLaunch(provider)
  assert($('#config').value.startsWith('# ')&&$('#config').value.includes('-m impasto --help'),'copyable PowerShell')
  await capture('settings-agent')
  change('#prefMethod','mcp')
  assert(!$('.modelPick'),'manual MCP should not offer a model')
  assert($('#config').value.includes('mcpServers'),'MCP optional')
  change('#prefAgent','')
  change('#prefMethod','cli')
  step('API profiles')
  act('section:api')
  await wait(()=>$('.apiEmpty'),'empty settings')
  $('#addApi').click()
  $('#apiName').value='本地工作室'
  $('#apiUrl').value='http://127.0.0.1:'+(window.__modelsPort||1234)+'/v1'
  $('#apiKey').value='fixture-only-key'
  $('#apiModel').value='studio-model'
  if(window.__modelsPort){
   $('#getModels').click()
   await wait(()=>!$('#modelChoices').hidden,'model discovery')
   assert($('#modelChoices').value==='studio-model','model selection')
  }
  act('storeApi')
  await wait(()=>$('.apiItem'),'API saved')
  const [record]=await apiRequest('list')
  assert(record.hasKey&&!JSON.stringify(record).includes('fixture-only-key'),'redacted key')
  $('[data-edit]').click()
  assert(!$('#apiKey').value,'never echo keys')
  $('#apiName').value='插画工作室'
  await capture('api-editor')
  act('storeApi')
  await wait(()=>$('.apiItem strong')?.textContent==='插画工作室','rename')
  const [renamed]=await apiRequest('list')
  assert(renamed.id===record.id&&renamed.hasKey,'rename preserves key')
  let rejected=false
  try{await apiRequest('save',{...renamed,keyMode:'keep',url:'https://example.com/v1'})}catch{rejected=true}
  assert(rejected,'prevent moving a stored key')
  if(window.__modelsPort)assert((await apiRequest('models',{...renamed,keyMode:'keep'}))[0]==='studio-model','stored authentication')
  await apiRequest('save',{name:'备用服务',url:'https://example.com/v1',model:'second'})
  await renderConnections()
  $('[data-use]').click()
  await wait(()=>$('.apiItem strong')?.textContent==='备用服务','default')
  await capture('api-list')
  $('[data-delete]').click()
  act('confirmApi')
  await wait(()=>$$('.apiItem').length===1,'delete')
  assert($('.apiItem strong').textContent==='插画工作室','default fallback')
  closeTab(current.id)
  step("new")
  act('new');act('blank')
  const paper=$('#canvasPreset')
  paper.selectedIndex=Array.from(paper.options).findIndex(o=>o.text.includes('4K'))
  paper.dispatchEvent(new Event('change'))
  assert(+$('#width').value===3840&&+$('#height').value===2160,'4k preset')
  await capture('canvas-preset')
  $('#rotateSize').click()
  assert(+$('#width').value===2160&&+$('#height').value===3840,'portrait preset')
  $('#width').value=8192;$('#width').dispatchEvent(new Event('input'))
  assert(dialog.querySelector('.primary').disabled,'over budget')
  $('#width').value=640;$('#width').dispatchEvent(new Event('input'))
  $('#title').value='舟与海';$('#width').value=640;$('#height').value=400
  $('#base').value='白色'
  const t0=performance.now()
  act('create')
  await wait(()=>current.native,'new project')
  const p=current
  log.new_ms=Math.round(performance.now()-t0)
  assert(!dirty(p)&&p.w===640&&p.layers.length===2,'fresh project')
  fits('#head');fits('.options');fits('.status')
  visible('.tab.here');visible('.options .brushSize');visible('.options [data-act=toolShelf]')
  assert($('.brushDot').offsetWidth===$('.brushDot').offsetHeight,'distorted brush dot')
  p.external=true;renderStatus();visible('#docStatus .external')
  p.external=false;renderStatus()
  if(!showSide){
   act('side');visible('#sv');visible('.tabs2 button');fits('#colors')
   assert($('#art').getBoundingClientRect().right<=$('#side').getBoundingClientRect().left,'sidebar covers canvas')
   await capture('compact-editor')
   act('side')
  }
  let v=$('#viewport')
  function event(kind,x,y,extra={}){
   const r=v.getBoundingClientRect()
   v.dispatchEvent(new PointerEvent(kind,{pointerId:1,pointerType:'mouse',bubbles:true,
    clientX:r.left+p.left+x*p.zoom,clientY:r.top+p.top+y*p.zoom,button:0,...extra}))
  }
  // Synthetic pointers cannot acquire OS capture. The browser handles real capture.
  const grab=v.setPointerCapture
  v.setPointerCapture=()=>{}
  step('canvas gestures')
  const key=(key,extra={})=>v.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...extra}))
  const baseColor=fg,baseRevision=p.revision
  const footer=$('.status').firstElementChild
  event('pointerdown',30,125);event('pointermove',210,125)
  assert(inspect()[1]<220,'temporary pen preview')
  event('pointerup',475,175,{pointerId:9})
  assert(gesture?.id===1,'second pointer ended the stroke')
  key('Escape')
  event('pointerup',210,125)
  assert(!gesture&&inspect()[1]===255&&!dirty(p),'escape cancels pen')
  for(const kind of ['pointercancel','lostpointercapture']){
   event('pointerdown',45,125);event('pointermove',250,125);event(kind,250,125)
   await p.queue
   assert(p.revision===baseRevision&&!gesture&&inspect()[1]===255,'interrupted pen '+kind)
  }
  event('pointerdown',90,125,{altKey:true})
  v.dispatchEvent(new KeyboardEvent('keyup',{key:'Alt',bubbles:true}))
  assert(tool==='pen'&&fg==='#ffffff'&&!dirty(p),'temporary colour sample')
  setFG(baseColor)
  event('contextmenu',260,115,{button:2})
  assert(pop.matches(':popover-open')&&document.activeElement.matches('.brushSearch input'),'canvas brush search')
  let dismissed
  const onDismiss=()=>{dismissed=new Error('brush menu closed before Escape').stack}
  pop.addEventListener('beforetoggle',onDismiss,{once:true})
  await capture('brushes-in-place')
  pop.removeEventListener('beforetoggle',onDismiss)
  assert(pop.matches(':popover-open'),dismissed||'brush menu disappeared')
  document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}))
  assert(!pop.matches(':popover-open')&&document.activeElement===v,'return from brush menu')
  event('pointerdown',100,125,{button:1})
  for(let i=0;i<12;i++)event('pointermove',101,126)
  event('pointerup',101,126)
  key('0',{ctrlKey:true})
  assert(p.fit&&footer===$('.status').firstElementChild&&p.revision===baseRevision,'pan home without rebuilding status')
  const timings=[]
  for(let i=0;i<6;i++){
   const start=performance.now()
   event('pointerdown',30,125+i*25);event('pointermove',230+i*32,125+i*25)
   event('pointerup',230+i*32,125+i*25)
   await p.queue
   timings.push(Math.round(performance.now()-start))
  }
  v.setPointerCapture=grab
  log.stroke_ms=timings
  assert(dirty(p)&&p.layers.at(-1).count===6&&inspect()[1]<220,'painted '+inspect())
  const original=inspect()
  act('undo');await p.queue;assert(p.layers.at(-1).count===5,'undo')
  act('redo');await p.queue;assert(p.layers.at(-1).count===6,'redo')
  step('queued pen shortcuts across tabs')
  v.setPointerCapture=()=>{}
  for(const y of [70,90]){
   event('pointerdown',30,y);event('pointerup',210,y)
  }
  v.setPointerCapture=grab
  const shortcut=shiftKey=>key(shiftKey?'Z':'z',{ctrlKey:true,shiftKey})
  shortcut(false);shortcut(false);shortcut(true)
  const homeTab=tabs.find(isSession)
  document.querySelector('[data-tab="'+homeTab.id+'"]').click()
  assert(current===homeTab,'switch before brush commits')
  await p.queue
  assert(current===homeTab&&!p.pending&&!p.ink.length&&p.layers.at(-1).count===7,'background undo and redo')
  document.querySelector('[data-tab="'+p.id+'"]').click()
  v=$('#viewport')
  shortcut(true);await p.queue
  assert(p.layers.at(-1).count===8,'keyboard redo after returning')
  shortcut(false);shortcut(false);await p.queue
  assert(p.layers.at(-1).count===6,'two keyboard undos')
  step("tool library")
  const prior=p.revision
  document.dispatchEvent(new KeyboardEvent('keydown',{key:'k',ctrlKey:true,bubbles:true}))
  await wait(()=>$('#toolDetail .toolTitle'),'open tool browser')
  assert($$('#toolList [data-op]').length>=47,'all native actions and observations')
  await chooseTool('impasto')
  fits('#toolShelf');fits('#toolShelf aside')
  visible('#toolDetail [data-tool=try]');visible('#toolDetail [data-tool=pin]')
  const pathSummary=$('#toolDetail .toolArray summary')
  pathSummary.scrollIntoView({block:'center'})
  visible('#toolDetail .toolArray summary')
  $('#toolDetail main').scrollTop=0
  await capture('tools')
  const pinned=()=>$('[data-tool=pin]').getAttribute('aria-pressed')
  const wasPinned=pinned()
  shelfClick('pin')
  assert(pinned()!==wasPinned,'toggle pin')
  shelfClick('pin')
  assert(pinned()===wasPinned,'restore pin')
  await chooseTool('find')
  shelfClick('inspect')
  await wait(()=>$('#toolOutput [data-mark]'),'find editable marks')
  assert($('#toolOutput canvas')&&$$('#toolOutput [data-mark]').length===6,'numbered marks')
  assert($('#toolDetail [data-tool=useMarks]').disabled&&!$('#toolOutput :checked'),'no implicit marks')
  $$('#toolOutput [data-mark]')[0].click()
  $$('#toolOutput [data-mark]')[1].click()
  assert($$('#toolOutput [data-mark]:checked').length===2,'multi pick')
  await capture('tools-find')
  shelfClick('useMarks')
  await wait(()=>$('#toolDetail [data-key=ids]'),'pass selected IDs')
  assert(JSON.parse($('#toolDetail [data-key=ids]').value).length===2,'narrow edit')
  $('#toolDetail [data-key=color]').value='#10708d'
  shelfClick('try')
  await wait(()=>p.trial,'preview selected marks')
  assert(p.revision===prior,'multi edit preview isolation')
  act('cancelTrial')
  act('toolShelf')
  await wait(()=>$('#toolDetail .toolTitle'),'reopen browser')
  const registry=await desktop.send('toolCatalog',p)
  const forms=$$('#toolList [data-op]').map(n=>n.dataset.op).filter(Boolean)
  const required=[...registry.actions,...registry.observe]
  assert(forms.length===required.length&&required.every(op=>forms.includes(op)),'all native tools')
  log.builtinTools=forms.length
  for(const op of forms){
   await chooseTool(op)
   fits('#toolDetail main',op);fits('#toolDetail footer',op)
   if(op==='resize'){
    assert($('#toolDetail [data-tool=imageSize]')&&$('#toolDetail [data-tool=paperSize]'),'shared canvas dialogs')
    continue
   }
   if(op==='tune'){
    assert(!$('#toolDetail [data-tool=try]'),'no adjustment available')
    continue
   }
   if(op==='restore_marks')change('#toolDetail [data-key=remove_new]','true')
   const params=photoMindTools.values($('#toolDetail .toolFields'))
   if(registry.observe.includes(op)){
    shelfClick('inspect')
    await wait(()=>$('#toolOutput').children.length,'inspect '+op)
    if(op==='try_brushes')await capture('tools-compare')
    continue
   }
   if(op==='recolor')continue // The initial drawing has no editable gradient on its active layer.
   const res=await desktop.send('preview',p,{action:{op,...params},label:op,layer:selected().ref})
   assert(res.image&&res.ticket&&p.revision===prior,'disposable preview '+op)
   await desktop.send('discard',p,{ticket:res.ticket})
  }
  await chooseTool('impasto')
  shelfClick('try')
  await wait(()=>p.trial,'tool preview')
  assert(p.revision===prior&&p.panel,'preview preserved original')
  act('tracePath')
  v.setPointerCapture=()=>{}
  event('pointerdown',36,48);event('pointermove',212,124);event('pointerup',212,124)
  v.setPointerCapture=grab
  await wait(()=>p.trial&&!p.calculating&&!p.collectPath,'redraw tool path')
  assert(JSON.parse($('.recipeFields [data-key=path]').value).length===2,'path capture')
  visible('#applyTrial');visible('#tryTrial');fits('#techBody')
  assert($('#viewport').getBoundingClientRect().right<=$('#side').getBoundingClientRect().left,'preview covered')
  await capture('tool-trial')
  key('Escape')
  assert(p.revision===prior&&!p.trial&&!p.panel,'tool cancel')
  step("extract a pen")
  act('toolShelf')
  await wait(()=>$('#toolDetail .toolTitle'),'catalog for brush')
  shelfClick('extract')
  await wait(()=>$('#toolName'),'capture ink')
  $('#toolName').value='朱砂';shelfClick('save')
  await wait(()=>$('#toolDetail [data-tool=pen]'),'saved brush')
  shelfClick('pen')
  assert(p.pen?.name==='朱砂'&&!p.panel,'pen was selected')
  v.setPointerCapture=()=>{}
  event('pointerdown',70,34);event('pointermove',320,70);event('pointerup',320,70)
  v.setPointerCapture=grab;await p.queue
  assert(p.layers.at(-1).count===7,'stroke from saved pen')
  act('undo');await p.queue
  act('tip')
  assert(desktopBrushes.length===registry.brushes.length&&registry.brushes.every(k=>Object.hasOwn(desktopTips,k)),'preset registry mismatch')
  log.brushes=desktopBrushes.length
  await wait(()=>$$('.brushMenu img').length===log.brushes&&$$('.brushMenu img').every(img=>img.naturalWidth===304),'native brush samples')
  assert($('.brushList').scrollWidth===$('.brushList').clientWidth,'brush menu overflow')
  assert($$('.brushMenu [aria-pressed="true"]').length===1&&$('.savedPen.active')?.textContent==='朱砂','current brush identity')
  await capture('brushes')
  const lookup=$('.brushSearch input')
  lookup.value='knife';lookup.dispatchEvent(new Event('input'))
  assert($$('.brushMenu section button:not([hidden])').length===2,'search knives')
  lookup.value='干刮刀';lookup.dispatchEvent(new Event('input'))
  await capture('brush-search')
  lookup.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true}))
  assert(!p.pen&&tip==='dry_knife','choose additional native preset')
  act('tip');act('brush:0')
  assert(!p.pen&&tip==='round','built-in brush')
  act('tip');act('pickSaved:0')
  assert(p.pen?.name==='朱砂','recent pen')
  act('tip');act('brush:0')
  step("native preview")
  act('paintPanel');$('#budget').value=240;act('tryTrial')
  await wait(()=>p.trial,'oil preview '+$('#techMessage').textContent)
  assert(p.layers.length===2,'preview committed unexpectedly')
  $('#techCompare input').click();assert(!p.showTrial&&inspect().join()==original.join(),'original')
  $('#techCompare input').click();assert(p.showTrial,'candidate')
  act('savePreset')
  await wait(()=>$('#toolName'),'save preset')
  $('#toolName').value='海风';shelfClick('save')
  await wait(()=>$('#toolDetail h2')?.textContent==='海风','save recipe')
  assert($$('#toolList [data-choice]').length===2,'saved tools')
  $('#toolSearch').value='海风';$('#toolSearch').dispatchEvent(new Event('input',{bubbles:true}))
  await wait(()=>$$('#toolList [data-choice]').length===1&&$('#toolDetail h2')?.textContent==='海风','find saved recipe')
  shelfClick('try')
  await wait(()=>p.recipe&&p.trial,'recipe preview')
  act('applyTrial')
  await wait(()=>!p.panel&&!p.pending,'adopt')
  assert(p.layers.length===3&&p.layers.at(-1).count>1,'editable output')
  log.autoMarks=p.layers.at(-1).count
  step("shared tools")
  act('toolShelf')
  await wait(()=>$('#toolDetail .toolTitle'),'browse saved tools')
  await chooseTool('ribbon')
  shelfClick('derive')
  $('#toolName').value='细纹排笔'
  shelfClick('save')
  await wait(()=>$('#toolDetail h2')?.textContent==='细纹排笔','publish portable tool')
  await capture('tools-saved')
  shelfClick('export')
  await wait(()=>$('#toolError')?.textContent.includes('已导出'),'export tool file')
  shelfClick('import')
  await wait(()=>$('#toolName')?.value==='工具样例','import tool file')
  $('#toolName').value='排笔副本'
  shelfClick('test')
  await wait(()=>p.trial&&p.recipe?.spec,'preview uninstalled tool')
  act('savePreset')
  await wait(()=>$('#toolName')?.value==='排笔副本','retain name from preview')
  shelfClick('save')
  await wait(()=>$('#toolDetail h2')?.textContent==='排笔副本','install tool')
  shelfClick('try')
  await wait(()=>p.trial&&!p.calculating,'try shared tool')
  act('cancelTrial')
  step("painted canvas size, print resolution and history")
  const resizeBase=p.revision
  const dimension=(selector,value)=>{const field=$(selector);field.value=value;field.dispatchEvent(new Event('input'))}
  act('toolShelf')
  await wait(()=>$('#toolDetail .toolTitle'),'canvas in tools')
  await chooseTool('resize')
  shelfClick('imageSize')
  await wait(()=>$('#resizeW'),'open image size from tools')
  dimension('#resizeW',800)
  assert(+$('#resizeH').value===500,'constrained image proportions')
  dimension('#resizePpi',300)
  fits('.resizeForm')
  await capture('image-size')
  act('applySize');await p.queue
  assert(p.w===800&&p.h===500&&p.ppi===300&&$('#art').width===800,'scaled preview')
  act('sizeMenu');act('resize:canvas')
  dimension('#resizeW',8192);dimension('#resizeH',8192)
  assert(dialog.querySelector('.primary').disabled,'reject oversized resize')
  dimension('#resizeW',940);dimension('#resizeH',600)
  $('[data-anchor="bottom-right"]').click()
  await capture('canvas-size')
  act('applySize');await p.queue
  assert(p.w===940&&p.h===600&&p.ppi===300&&!p.rect,'resized canvas')
  assert($('#art').getContext('2d').getImageData(14,14,1,1).data[3]===0,'extended border should be transparent')
  act('undo');await p.queue;act('undo');await p.queue
  assert(p.revision===resizeBase&&p.w===640&&p.h===400&&p.ppi===72,'restore previous extent')
  step("native save")
  act('save');await p.queue
  assert(p.path&&!dirty(p),'native save')
  log.path=p.path
  const revision=p.revision
  for (const fmt of ['psd','psd8','png','ora','webp','tiff','jpg']) {
   act('export');act('deliver:'+fmt);await p.queue;await p.exportTask
  }
  step('review a reference against a changed native painting')
  {
   await desktop.edit(p,selected(),'add','校色试画',{name:'校色试画'})
   await desktop.edit(p,selected(),'stroke','落笔',{path:[[40,190],[595,190]],size:330,color:'#985761'})
   const painted=p.revision
   act('menu');act('matchColors')
   await wait(()=>dialog.open&&$('[data-receive]'),'reference review')
   assert(p.revision===painted&&$('.layerReview strong').textContent.includes('ΔE76'),'reference preview is non-destructive')
   await capture('match-colors')
   $('[data-receive]').click();await p.queue
   assert(p.revision!==painted&&p.path===log.path,'adopt the reviewed color match')
   act('undo');await p.queue
   assert(p.revision===painted,'one undo restores all original colors')
   act('undo');await p.queue;act('undo');await p.queue
   assert(p.revision===revision&&!dirty(p),'return to saved painting')
  }
  step('review a returned PSD without replacing the master')
  {
   const sourceCount=p.layers.length
   act('add');await p.queue
   const local=p.revision
   assert(p.layers.length===sourceCount+1&&dirty(p),'local edit before reviewing the artist file')
   for(const apply of [false,true]){
    act('menu');act('receiveLayers')
    await wait(()=>dialog.open&&$('[data-receive]'),'PSD review')
    const divider=$('.layerReview input')
    divider.value='27';divider.dispatchEvent(new Event('input'))
    assert($('.layerReview .compareStage').style.getPropertyValue('--split')==='27%','PSD comparison')
    assert(p.revision===local&&$('.layerReview li'),'no changes before adoption')
    if(apply){
     await capture('return-layers')
     $('[data-receive]').click();await p.queue
     assert(p.revision!==local&&p.layers.length===sourceCount&&p.path===log.path,'adopt reviewed pixels')
    }else{
     dialog.close();await delay(120)
     assert(p.revision===local&&p.layers.length===sourceCount+1,'discard PSD review')
    }
   }
   act('undo');await p.queue
   assert(p.revision===local&&p.layers.length===sourceCount+1,'undo full PSD receipt')
   act('undo');await p.queue
   assert(p.revision===revision&&!dirty(p),'return to saved master')
   // Saving an undone edit persists the two future revisions without
   // moving the playhead. The Photoshop bundle must retain them too.
   act('save');await p.queue
   assert(p.revision===revision&&!dirty(p),'save the review branch at its original head')
  }
  if(window.__testVideo){
   localStorage.removeItem('photomind.ui.lastVideo')
   step('video export')
   const options=async(saved=false)=>{
    act('export')
    visible('[data-act=videoOptions]')
    visible('[data-act="deliver:tiff"]')
    await capture('export-options')
    act('videoOptions')
    await wait(()=>dialog.open&&$('#movieDuration'),'video options')
    fits('.movieOptions')
    visible('[data-act=videoStart]')
    const expected=(await desktop.send('videoInfo',p)).creationFrames?'auto':'30'
    assert($('#movieDuration').value===(saved?'2x':expected)&&$('#movieSize').value===(saved?'0':'1080'),'MP4 duration or resolution')
   }
   await options()
   await capture('export-video')
   $('#movieDuration').click()
   await wait(()=>$('#movieRate:popover-open [role=tab]'),'movie rate picker')
   $('#movieRateTab1').click()
   $('#movieRateList [data-rate="0"]').click()
   assert($('#movieNote').textContent.includes('一帧'),'full playback describes one frame per step')
   change('#movieSize','2160')
   change('#movieDuration','60')
   act('videoStart')
   await wait(()=>$('#movieProgress progress'),'start encode')
   assert(desktop.exportingVideo&&desktop.inFlight(),'close guard while exporting')
   $('#movieProgress button').click()
   await wait(()=>!$('#movieProgress'),'cancel video export')
   assert(p.revision===revision&&!dirty(p),'cancel changed the project')
   await options()
   change('#movieSize','0')
   $('#movieDuration').click()
   await wait(()=>$('#movieRate:popover-open [role=tab]'),'open multiplier')
   $('#movieRateTab0').click()
   const area=$('#movieRateList').getBoundingClientRect()
   for(const choice of ['auto','2x']){
    const rect=$('#movieRateList [data-rate="'+choice+'"]').getBoundingClientRect()
    assert(rect.top>=area.top-1&&rect.bottom<=area.bottom+1,'common multiplier is clipped: '+choice)
   }
   await capture('export-speeds')
   $('#movieRateList [data-rate="2x"]').click()
   assert($('#movieDuration').value==='2x'&&$('#movieNote').textContent.includes('成片'),'video multiplier')
   act('videoStart')
   await wait(()=>$('#movieProgress progress'),'restart encode')
   act('settings')
   assert($('#prefFollow'),'settings blocked by video')
   closeTab(current.id)
   assert(current===p,'resume project while encoding')
   await wait(()=>$('#movieProgress .movieFolder')||$('#movieProgress .movieError'),'encode',35000)
   assert(!$('#movieProgress .movieError'),$('#movieProgress').textContent)
   assert(!desktop.exportingVideo,'video close guard released')
   assert((await desktop.send('videoFolder'))===desktop.folder(p)+'导出','video export folder')
   await capture('video-complete')
   $('#movieProgress .square').click()
   assert(desktop.output.video().speed===2,'multiplier not saved')
   await options(true)
   dialog.close()
  }
  const savedPath=p.path
  act('export');act('deliver:bundle');await p.queue;await p.exportTask
  const destination=$('.deliveryPath')?.textContent
  assert(destination&&destination===await desktop.send('openBundle',p),'delivery location')
  if($('[data-act=openPSD]'))assert((await desktop.send('openPSD',p)).endsWith(p.name+'.psd'),'open in Photoshop')
  act('dismiss')
  assert(!dirty(p)&&p.revision===revision&&savedPath===p.path,'export modified canvas')
  const merge=await desktop.create('合并预检',72,60,'白色')
  await desktop.edit(merge,selected(),'configure','擦除层',{mode:'erase',name:'镂空'})
  const mergeHead=merge.revision
  for(const accept of [false,true]){
   act('export');act('deliver:bundle');await merge.queue
   assert($('.mergeList')?.textContent.includes('镂空')&&$('.mergeList').textContent.includes('背景'),'merge affected list')
   if(accept){
    act('confirmMerge:bundle');await merge.queue;await merge.exportTask
    assert($('.deliveryPath')?.textContent.endsWith('合并预检'),'cancel created no files')
   }
   act('dismiss')
  }
  assert(!merge.path&&merge.revision===mergeHead&&merge.layers.length===2,'merge modified native project')
  desktop.close(merge,true)
  assert(current===p,'return to original after merge test')
  v=$('#viewport')
  act('handoff')
  await wait(()=>dialog.open&&($('#taskText')||$('#copyText')),'choose manual handoff')
  if($('#taskText'))act('agentManual')
  const shortBrief=$('#copyText').value
  assert(shortBrief.includes('-m impasto info')&&shortBrief.includes(p.path)&&$('#shareMcp').hidden,'CLI project handoff')
  if(log.agy)await desktop.send('openClient',p,{client:'agy',mcp:false,brief:shortBrief})
  if(desktop.canLaunch('Codex'))await desktop.send('openClient',p,{client:'codex',mcp:false,brief:shortBrief})
  assert(shortBrief.includes(p.revision)&&shortBrief.includes(selected().ref)&&$('#config').value.includes('python.exe'),'handoff')
  assert(!shortBrief.includes('create')&&!shortBrief.includes('within'),'concise default')
  log.briefChars=shortBrief.length
  act('appendGuide')
  assert($('#copyText').value.startsWith(shortBrief)&&$('#copyText').value.includes(read('guide',baseGuide)),'optional conventions')
  act('appendGuide')
  assert($('#copyText').value===shortBrief,'remove conventions')
  act('dismiss')
  setTool('select')
  v.setPointerCapture=()=>{}
  event('pointerdown',186,82);event('pointermove',96,20);event('pointerup',96,20)
  v.setPointerCapture=grab
  $('#cmd').value='在框里补两只海鸥，保留水面的笔触。'
  $('#cmd').dispatchEvent(new Event('input'))
  submit()
  await wait(()=>dialog.open&&($('#taskText')||$('#copyText')),'choose handoff mode')
  if($('#taskText'))act('agentManual')
  const brief=$('#copyText').value
  log.view=JSON.parse(brief.split('\n')[1].slice('PhotoMind '.length))
  assert(brief.startsWith($('#cmd').value)&&brief.includes('within')&&log.view.box.join()==='96,20,186,82','region and instruction')
  assert(log.view.revision===revision&&log.view.project==='舟与海.photomind','saved version')
  change('#shareMethod','mcp')
  assert(!$('#shareMcp').hidden&&!$('#copyText').value.includes('-m impasto info'),'MCP handoff')
  $('#clientFormat').value='codex';$('#clientFormat').dispatchEvent(new Event('change'))
  assert($('#config').value.startsWith('[mcp_servers.photomind]'),'Codex format')
  const launch=$('button[data-act="openClient:codex"]')
  log.canLaunchCodex=!!launch
  await capture('handoff')
  const task=$('#briefTask')
  assert(!$('#shareOriginal').open&&task.value===$('#cmd').value,'task stays legible')
  task.value='SHOULD_NOT_APPEAR_IN_ARGV'
  task.dispatchEvent(new Event('input'))
  assert($('#copyText').value.startsWith(task.value),'changed task missing from brief')
  const systemCopy=document.execCommand
  let selectedText=''
  document.execCommand=command=>{
   const field=document.activeElement
   if(command!=='copy'||field.id!=='copyText')return false
   selectedText=field.value.slice(field.selectionStart,field.selectionEnd)
   return true
  }
  try{act('copyText')}finally{document.execCommand=systemCopy}
  assert(selectedText===$('#copyText').value&&!$('#shareOriginal').open,'copy complete brief')
  setTool('pen')
  if(launch){
   launch.click()
   await wait(()=>!dialog.open,'prepare local agent')
  }else act('dismiss')
  closeTab(p.id)
  await wait(()=>!current.native,'close')
  await desktop.open('open')
  assert(current.revision===revision,'native reopen')
  step("new project stroke replay")
  const revealLayers=!showSide
  if(revealLayers)act('side')
  await desktop.play(current)
  await wait(()=>$('#replay[open]')&&+$('#seek').value>0,'replay')
  if($('#toggleReplay').title.startsWith('暂停'))$('#toggleReplay').click()
  const defaultRate=$('#rate').value
  assert(['recorded','auto'].includes(defaultRate),'unexpected replay mode')
  assert(replayRates({count:3,clock:[[0,3,0]]},2000)[0][0][0]==='auto','missing timing shown as recorded')
  visible('#rate');$('#rate').click()
  await wait(()=>$('#ratePicker:popover-open [aria-checked=true]'),'speed picker')
  visible('#speedTab1');$('#speedTab1').click()
  assert(!$('#speedList [data-rate=auto]')&&$('#rate').value===defaultRate,'switching units changed speed')
  visible('#speedList [data-rate="30"]')
  $('#speedTab1').dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true}))
  visible('#speedList [data-rate="1.5x"]')
  $('#speedList [data-rate="1.5x"]').click()
  assert($('#rate').value==='1.5x'&&!$('#ratePicker:popover-open'),'multiplier selection')
  assert(replayInterval('1.5x',3000,201)===10&&replayInterval('30',3000,201)===1000/30,'rate units mixed')
  const timed=[[0,1,0],[1,2,5000000],[2,500,100000]]
  assert(strokeDuration({elapsedUs:5100000,count:500,clock:timed})===5100,'even mode trimmed original time')
  assert(strokeDuration({count:500,pace:[[0,200,40],[200,500,100]]})===8000,'estimate a single duration')
  assert(recordedMarks(timed,1,40).delay===5000,'preserve actual pause')
  assert(recordedMarks(timed,2,40).index===500,'simultaneous strokes')
  fits('#replay .transport')
  visible('#endReplay');visible('#seek');visible('#prevMark')
  assert($('#seek').clientWidth>120,'scrub range too short')
  log.stepsNative=+$('#seek').max
  assert(log.stepsNative>log.autoMarks,'native marks')
  const tick=performance.now()
  for(let i=1;i<=200;i++){
   $('#seek').value=i;$('#seek').dispatchEvent(new Event('input'))
  }
  await wait(()=>+$('#replay output').dataset.step===200,'scrub to last input')
  log.scrub_ms=Math.round(performance.now()-tick)
  $('#prevMark').click()
  await wait(()=>+$('#replay output').dataset.step===199,'single step back')
  await wait(()=>$('#replay .followLocation')?.textContent.includes(','),'track recorded strokes')
  await capture('follow-replay')
  step("title bar during replay")
  const replayProject=current
  const checkReturn=async(rate,step)=>{
   await wait(()=>current===replayProject&&+$('#replay output')?.dataset.step===step,'return to parked replay')
   assert($('#rate').value===rate&&$('#toggleReplay').title.startsWith('播放')&&page.inert,'wrong playback state')
   assert($('[data-act=export]').disabled&&$('[data-act=save]').disabled,'editing unlocked while playing')
   for(const name of ['new','plugins','settings','toggleTheme','liveMenu'])visible('#head [data-act='+name+']')
  }
  const usePlus=()=>{
   // .click() alone bypasses inert ancestors and title bar overlays.
   visible('#head [data-act=new]');act('new')
   for(const a of ['session','blank','open'])visible('#pop [data-act='+a+']')
  }
  $('#rate').click()
  await wait(()=>$('#ratePicker:popover-open'),'reopen speed picker')
  $('#speedTab1').click()
  $('#speedList [data-rate="1"]').click()
  $('#toggleReplay').click()
  assert($('#toggleReplay').title.startsWith('暂停'),'not playing during plus check')
  usePlus()
  const playingAt=+$('#seek').value
  act('session')
  assert(isSession(current)&&!page.inert&&!$('#replay'),'new tab blocked by replay')
  closeTab(current.id);await checkReturn('1',playingAt)
  usePlus()
  $('#pop [data-act=blank]').focus()
  act('blank')
  assert(dialog.open&&$('#title'),'new canvas dialog blocked by replay')
  act('dismiss');await checkReturn('1',playingAt)
  assert(document.activeElement===$('#toggleReplay'),'cancel lost keyboard focus')
  const space=()=>document.activeElement.dispatchEvent(new KeyboardEvent('keydown',{key:' ',bubbles:true,cancelable:true}))
  space()
  assert($('#toggleReplay').title.startsWith('暂停'),'space after cancelling new canvas')
  space();await checkReturn('1',playingAt)
  usePlus();act('blank')
  $('#title').value='回放中的新画布';$('#width').value=160;$('#height').value=120
  act('create')
  await wait(()=>current!==replayProject&&current.native&&$('#art'),'create during replay')
  assert(!$('#replay')&&!page.inert&&current.w===160,'replay leaked into new canvas')
  closeTab(current.id);await checkReturn('1',playingAt)
  act('plugins')
  await wait(()=>$('#pluginPane .packState'),'direct plugin manager')
  assert($('.settingGroup [aria-current]').dataset.act==='section:plugins'&&$('#pluginPane .packState').textContent==='未安装','plugin not discoverable')
  await capture('settings-plugins')
  $('.return').click();await checkReturn('1',playingAt)
  change('#track','edits');change('#rate','2')
  usePlus();act('session')
  closeTab(current.id)
  await wait(()=>$('#replay output')?.dataset.track==='edits'&&$('#rate').value==='2','history plus navigation')
  change('#track','original')
  await checkReturn('1',playingAt)
  $('#endReplay').click()
  await wait(()=>!$('#replay'),'close replay')
  assert(!page.inert&&!$('[data-act=export]').disabled&&!$('[data-act=save]').disabled,'unreleased title bar')
  assert(!$('.followPanel'),'loupe after replay')
  step("even replay clock")
  // Use the real renderer and a deterministic clock with two bursts. At half
  // time, uniform playback should have shown half the steps, not just burst 1.
  const tape=await desktop.send('timeline',current)
  {
   // Consecutive reads acknowledge the previous image. Simultaneous requests
   // must never overwrite each other, even when their dimensions match.
   const readFrame=async index=>(await desktop.send('frame',current,{index,viewport:true})).image
   const addresses=[199,200,199]
   const metrics=()=>desktop.send('measure').then(s=>s.replayReuses)
   const a=await metrics(),expected=[]
   for(const i of addresses)expected.push((await readFrame(i)).toDataURL())
   const b=await metrics()
   assert(b>a,'completed frames did not reuse the transfer buffer')
   const group=await Promise.all(addresses.map(readFrame))
   assert(await metrics()===b,'reused frame still in transit')
   assert(group.every((image,i)=>image.toDataURL()===expected[i]),'overlapping replay changed pixels')
  }
  replay(false,{...tape,native:true,elapsedUs:3000000,clock:[[0,2,0],[2,tape.count,3000000]]})
  const atStep=()=>+$('#replay output').dataset.step
  await wait(()=>atStep()===2&&!$('#skipGap').hidden,'first recorded batch')
  assert($('#rate').value==='recorded'&&$('#rate').title.includes('实录'),'default timing')
  visible('#skipGap')
  await delay(250)
  $('#toggleReplay').click()
  assert($('#skipGap').hidden&&atStep()===2,'pause during deliberation')
  $('#toggleReplay').click()
  await wait(()=>!$('#skipGap').hidden,'resume deliberation')
  $('#skipGap').click()
  await wait(()=>atStep()===tape.count,'skip recorded gap')
  $('#rate').click()
  await wait(()=>$('#ratePicker:popover-open [data-rate=auto]'),'original speed')
  assert($('#speedList [data-rate=recorded]').textContent.includes('停顿'),'unexplained recorded timing')
  $('#speedList [data-rate=auto]').click()
  assert($('#rate').title.includes('原速'),'original speed label')
  $('#toggleReplay').click()
  await wait(()=>atStep()>0&&atStep()<tape.count,'first visible mark')
  const started=performance.now()
  await delay(1500)
  const halfway=atStep()/tape.count
  assert(halfway>.35&&halfway<.65,'uneven midpoint: '+halfway)
  await wait(()=>atStep()===tape.count,'even replay completion',4500)
  log.even={halfway,ms:Math.round(performance.now()-started)}
  assert(Math.abs(log.even.ms-3000)<750&&$('#toggleReplay').title.startsWith('播放'),'uniform duration drift')
  change('#rate','2x')
  $('#toggleReplay').click()
  await wait(()=>atStep()>0&&atStep()<tape.count,'first accelerated mark')
  const accelerated=performance.now()
  await wait(()=>atStep()===tape.count,'accelerated replay completion',3000)
  log.doubleMs=Math.round(performance.now()-accelerated)
  assert(Math.abs(log.doubleMs-1500)<450,'multiplier drift')
  change('#rate','recorded')
  $('#toggleReplay').click()
  await wait(()=>atStep()===2,'first recorded batch')
  await delay(220)
  assert(atStep()===2,'skipped recorded wait')
  change('#rate','auto')
  await wait(()=>atStep()>2,'stale recorded timer after change',1200)
  $('#endReplay').click()
  await wait(()=>!$('#replay'),'release clock')
  if(revealLayers)act('side')
  closeTab(current.id)
  step("try from home")
  assert(isSession(current),'back to session before trial')
  act('toolShelf')
  await wait(()=>$('#toolList [data-op=impasto]'),'home catalog')
  await chooseTool('impasto')
  shelfClick('try')
  await wait(()=>current.native&&current.trial,'temporary canvas from home')
  assert(!dirty(current),'home trial modified original')
  step('trial across projects')
  const first=current,tmp=first.trial.image,origin=first.revision
  const compare=()=>document.dispatchEvent(new KeyboardEvent('keydown',{key:'\\',bubbles:true,cancelable:true}))
  compare()
  assert(!first.showTrial&&$('#art').toDataURL()===first.frame.toDataURL(),'view original')
  compare()
  assert(first.showTrial&&$('#art').toDataURL()===tmp.toDataURL(),'restore preview')
  activate(tabs.find(isSession));activate(first)
  assert(first.trial.image===tmp&&first.panel.isConnected&&$('#art').toDataURL()===tmp.toDataURL(),'tab lost preview')
  const second=await desktop.create('并行试画',first.w,first.h,'白色')
  desktop.showPanel(second,first.recipe)
  await desktop.trial(second)
  assert(second.trial&&!first.trial&&tmp.width===1&&first.panel&&!first.panel.isConnected,'limit background trial')
  const accepted=second.trial.image
  const adoption=desktop.applyTrial(second)
  activate(first)
  await adoption
  assert(second.frame===accepted&&accepted.width===second.w&&!second.panel,'switched during adoption')
  assert($('#techPanel')===first.panel&&$('#techMessage').textContent.includes('保留')&&first.revision===origin,'wrong original panel')
  assert(!dirty(first)&&dirty(second),'tab leaked history')
  desktop.close(second,true)
  act('tryTrial')
  await wait(()=>first.trial,'reopen saved controls')
  const retry=first.trial.image
  act('cancelTrial')
  assert(retry.width===1&&!dirty(first),'trial resources not released')
  desktop.close(first,true)
  step("gallery")
  const start=performance.now()
  const sample=await desktop.openSample(0)
  assert(sample?.native&&sample.layers.length===13,'sample native layers')
  log.sample_ms=Math.round(performance.now()-start)
  await capture('editor')
  await measure('opened')
  const t1=performance.now()
  await desktop.play(sample)
  await wait(()=>$('#replay[open]')&&+$('#replay output').dataset.step>=2,'sample play')
  $('#toggleReplay').click()
  log.replay_ms=Math.round(performance.now()-t1)
  log.track=+$('#seek').max
  log.initialChunks=+$('#replay canvas').dataset.loaded
  assert(log.initialChunks>0 && log.initialChunks<=2,'gallery should load only the first chunks')
  assert(log.track>=58159,'sample track')
  $('#seek').value=36000;$('#seek').dispatchEvent(new Event('input'))
  await wait(()=>+$('#replay output').dataset.step===36000,'seek',45000)
  const screenMark=$('#replay canvas').mark
  assert(screenMark?.length===4,'gallery seek did not supply a local rectangle')
  const [x0,y0,x1,y1]=screenMark
  const frame=$('#replay canvas'),spot=Math.floor((x0+x1)*sample.w/(2*frame.width))+', '+Math.floor((y0+y1)*sample.h/(2*frame.height))
  await wait(()=>$('#replay .followLocation')?.textContent===spot,'gallery uses the last mark after seek')
  await capture('replay')
  $('#endReplay').click()
  await wait(()=>!$('#replay'),'close sample replay')
  act('paintPanel')
  $('#budget').value=1200
  act('tryTrial')
  await wait(()=>sample.trial,'sample preview',30000)
  await capture('paint')
  await measure('preview')
  act('cancelTrial')
  act('toggleTheme')
  await capture('editor-dark')
  act('toolShelf')
  await wait(()=>$('#toolDetail .toolTitle'),'browse in dark mode')
  await chooseTool('impasto')
  await capture('tools-dark')
  await chooseTool('find')
  shelfClick('inspect')
  await wait(()=>$('#toolOutput canvas'),'inspect gallery paths')
  {
   const first=$('#toolOutput [data-mark]').dataset.mark
   $('#toolOutput [data-mark]').click()
   shelfClick('clearMarks')
   assert(!$('#toolOutput :checked')&&$('#toolDetail [data-tool=useMarks]').disabled,'clear selection')
   $('#toolOutput [data-mark]').click()
   shelfClick('more')
   await wait(()=>$('#toolOutput [data-mark]')?.dataset.mark!==first,'next marks')
   assert(!$('#toolOutput :checked')&&$('#markCount').textContent==='已选 1 笔','phantom page selection')
   const other=$$('#toolOutput [data-mark]')[2]
   other.click()
   shelfClick('previous')
   await wait(()=>$('#toolOutput [data-mark]')?.dataset.mark===first,'previous marks')
   assert($('#toolOutput [data-mark]').checked&&$('#markCount').textContent==='已选 2 笔','lost selection')
   visible('#toolDetail [data-tool=useMarks]');fits('#markActions')
   await capture('tools-dark-lookup')
   shelfClick('useMarks')
   await wait(()=>$('#toolDetail [data-key=ids]'),'multiple pages to editor')
   const expected=[first,other.dataset.mark]
   assert($('#toolDetail [data-key=ids]').value===JSON.stringify(expected),'wrong marks across pages')
   await chooseTool('follow_stroke')
   shelfClick('selectMarks')
   await wait(()=>$('#toolOutput [data-mark]'),'pick a source')
   assert($('#toolDetail [data-key=kind]').value==='stroke','source must be a stroke')
   $('#toolOutput [data-mark]').click()
   shelfClick('more')
   await wait(()=>$('#toolOutput [data-tool=previous]'),'second source page')
   const source=$$('#toolOutput [data-mark]')[1]
   source.click()
   shelfClick('useMarks')
   await wait(()=>$('#toolDetail [data-key=source]'),'bring one source')
   assert($('#toolDetail [data-key=source]').value===source.dataset.mark,'multi-page radio selection')
  }
  dialog.close()
  act('toggleTheme')
  closeTab(sample.id)
  await measure('closed')
  await delay(700)
  await measure('settled')
  await delay(4200)
  await measure('idle')
  assert(log.idle.worker===null,'idle engine failed to retire')
  const reopened=await desktop.open('open')
  assert(reopened.revision===revision,'reopen after idle worker exit')
  if(window.__handoff){
   step("Agent updates the same native file")
   await desktop.send("signal",reopened,{phase:"ready"})
   await wait(()=>reopened.layers.some(l=>l.name==="Agent · 海鸥"),"external save",35000)
   assert(!dirty(reopened)&&reopened.revision!==revision,"clean project reload")
   log.agentRevision=reopened.revision
   log.agentColor=Array.from($('#art').getContext("2d").getImageData(40,49,1,1).data)
   step("use Agent tool in the desktop")
   act('toolShelf')
   await wait(()=>$('#toolDetail .toolTitle'),'browse after external save')
   $('#toolSearch').value='海鸥';$('#toolSearch').dispatchEvent(new Event('input',{bubbles:true}))
   await wait(()=>$('#toolDetail h2')?.textContent==='sea-gull','external pen in catalog')
   await capture('tools-agent')
   shelfClick('try')
   await wait(()=>reopened.trial,'external pen preview')
   act('cancelTrial')
   assert(!dirty(reopened)&&reopened.revision===log.agentRevision,'kept agent revision')
   step("use compound pen twice")
   act('toolShelf')
   await wait(()=>$('#toolDetail .toolTitle'),'catalog for compound pen')
   $('#toolSearch').value='鎏金';$('#toolSearch').dispatchEvent(new Event('input',{bubbles:true}))
   await wait(()=>$('#toolDetail h2')?.textContent==='鎏金勾线'&&$('#toolDetail [data-tool=pen]'),'external compound brush')
   await capture('tools-compound')
   shelfClick('pen')
   assert(reopened.pen?.name==='鎏金勾线','agent tool selected as pen')
   const screen=$('#viewport'),bounds=screen.getBoundingClientRect(),captureFn=screen.setPointerCapture
   const before=selected().count
   screen.setPointerCapture=()=>{}
   const drag=(kind,x,y)=>screen.dispatchEvent(new PointerEvent(kind,{pointerType:'pen',pointerId:3,
     button:0,bubbles:true,pressure:0.9,clientX:bounds.left+reopened.left+x*reopened.zoom,clientY:bounds.top+reopened.top+y*reopened.zoom}))
   for(const y of [60,295]){
    drag('pointerdown',96,y);drag('pointermove',239,y+52);drag('pointermove',308,y+37);drag('pointerup',594,y)
    await reopened.queue
   }
   screen.setPointerCapture=captureFn
   assert(selected().count===before+4,'two marks per gesture')
   await capture('tools-compound-strokes')
   act('undo');await reopened.queue
   assert(selected().count===before+2,'one gesture removed in one undo')
   act('undo');await reopened.queue
   assert(!dirty(reopened)&&reopened.revision===log.agentRevision,'compound pen undo')
   act('tip');act('brush:0')
   step("concurrent conflict")
   await desktop.edit(reopened,selected(),"add","手工修改",{name:"手工修改"})
   await desktop.edit(reopened,selected(),"stroke","手工补笔",{path:[[90,200],[170,215]],size:12,color:"#126fa1"})
   const local=reopened.revision
   await desktop.send("signal",reopened,{phase:"dirty"})
   await wait(()=>reopened.external,"concurrent warning",30000)
   assert(reopened.revision===local&&dirty(reopened),"uncommitted changes must survive refresh")
   assert(!await desktop.saveProject(reopened),"stale save succeeded")
   assert(dirty(reopened),"failed save reset dirty state")
   reopened.name="手工副本"
   assert(await desktop.saveProject(reopened,true),"save as after conflict")
   log.copyPath=reopened.path
  }
  closeTab(reopened.id)
  if(window.__perf){
   step('native desktop pen latency')
   log.editors=[]
   for(const [width,height] of [[1920,1080],[3840,2160],[1800,1200]]){
    const art=width===1800?await desktop.openSample(0):
      await desktop.open('new',{width,height,background:'#efe4da'},{title:'Test'})
    await desktop.send('status',art) // Wait until any asynchronous warming has completed.
    setTool('pen')
    act('tip');act('brush:6')
    setFG('#bdd1a0');brush=26
    await delay(100)
    const target=$('#viewport'),bounds=target.getBoundingClientRect()
    const prev=target.setPointerCapture
    target.setPointerCapture=()=>{}
    const send=(kind,x,y,pressure)=>target.dispatchEvent(new PointerEvent(kind,{pointerType:'pen',pointerId:5,
      button:0,bubbles:true,pressure,clientX:bounds.left+art.left+x*art.zoom,clientY:bounds.top+art.top+y*art.zoom}))
    const old=selected().count,times=[]
    for(let i=0;i<22;i++){
     const x=100+i*149%(width-300),y=50+i*61%(height-150)
     const start=performance.now()
     send('pointerdown',x,y,.25)
     send('pointermove',x+47,y-9,.94)
     send('pointermove',x+94,y+32,.82)
     send('pointermove',x+146,y+13,.16)
     send('pointerup',x+146,y+13,0)
     await art.queue
     assert(selected().count===old+i+1,'missing stroke '+width+' / '+i)
     if(i>=2)times.push(Math.round((performance.now()-start)*100)/100)
     await delay(16)
    }
    const burst=performance.now()
    for(let i=0;i<24;i++){
     const y=120+i*24
     send('pointerdown',90,y,.6);send('pointerup',260,y,0)
    }
    await art.queue
    const burstMs=Math.round(performance.now()-burst)
    target.setPointerCapture=prev
    const ref=selected().ref
    const inspectCanvas=canvas=>canvas.getContext('2d').getImageData(0,0,width,height).data
    const display=inspectCanvas($('#art'))
    const sync=await desktop.send('sync',art)
    const source=inspectCanvas(sync.image)
    for(let i=0;i<display.length;i++)if(display[i]!==source[i])throw Error('stale pixel '+i+' width '+width)
    assert(sync.layers.find(n=>n.id===ref).count===old+46,'unexpected count')
    log.editors.push({width,height,layers:art.layers.length,times,burstMs})
    desktop.close(art,true)
   }
   const sheet=await desktop.open('new',{width:220,height:170,background:'white'},{title:'History'})
   for(let i=0;i<140;i++){
    await desktop.edit(sheet,selected(),'stroke','落笔'+i,{path:[[20+i,30+i%30]],color:'#884323',size:8})
   }
   if(!showSide)act('side')
   act('history')
   act('side')
   await desktop.edit(sheet,selected(),'stroke','隐藏侧栏时落笔',{path:[[23,23]],color:'teal',size:8})
   act('side')
   await wait(()=>$('.historyrow.selected'),'show latest history after reopening panel')
   const n=sheet.history.length
   log.historySteps=n
   log.historyRows=$$('.historyrow').length
   assert(n>140&&log.historyRows<n&&$('.historyrow.selected'),'virtual history')
   $('.stack').scrollTop=0
   await wait(()=>$('[data-act="jump:4"]'),'scroll old history')
   act('jump:4');await sheet.queue
   assert(sheet.index===4&&sheet.history.length===n,'history jump')
   await desktop.edit(sheet,selected(),'stroke','另起一笔',{path:[[86,92]],color:'teal',size:14})
   assert(sheet.index===5&&sheet.history.length===6&&sheet.history[5].label==='另起一笔','history after branching')
   desktop.close(sheet,true)
  }
  step('manual layer and selection workflow')
  {
   const doc=await desktop.open('new',{width:480,height:340,background:'white'},{title:'Manual'})
   const view=$('#viewport'),original=selected().ref
   view.setPointerCapture=()=>{}
   const press=(key,extra={})=>view.dispatchEvent(new KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...extra}))
   const drag=(x,y,x2,y2)=>{
    const r=view.getBoundingClientRect()
    for(const [kind,u,w] of [['pointerdown',x,y],['pointermove',x2,y2],['pointerup',x2,y2]])
     view.dispatchEvent(new PointerEvent(kind,{pointerId:1,pointerType:'mouse',button:0,bubbles:true,
      clientX:r.left+doc.left+u*doc.zoom,clientY:r.top+doc.top+w*doc.zoom}))
   }
   const pixel=(x,y)=>Array.from($('#art').getContext('2d').getImageData(x,y,1,1).data).join(',')
   const white='255,255,255,255'
   pane='layers';renderLayers()
   press('b');act('tip');act('brush:0');setFG('#101010');brush=18;alpha=100
   act('add');drag(50,70,300,70);await doc.queue
   assert(selected().count===1&&doc.layers.find(l=>l.ref===original).count===0,'draw immediately after adding a layer')
   const ink=pixel(100,70)
   assert(ink!==white,'visible ink')
   const eye='eye:'+selected().id
   act(eye);act(eye);await doc.queue
   assert(selected().visible&&pixel(100,70)===ink,'double visibility toggle')
   press('r');drag(200,110,80,40);press('e');drag(30,70,290,70);await doc.queue
   assert(pixel(100,70)===white&&pixel(240,70)===ink,'selection clips eraser')
   press('d',{ctrlKey:true});assert(!doc.rect,'deselect')
   press('z',{ctrlKey:true});await doc.queue
   assert(pixel(100,70)===ink,'undo restores erased pixels')
   press('m');drag(100,70,100,120);await doc.queue
   assert(pixel(100,70)===white&&pixel(100,120)===ink,'move layer')
   const opacity=$('#opacity')
   opacity.value='50';opacity.dispatchEvent(new Event('change',{bubbles:true}));await doc.queue
   assert(selected().alpha===50&&pixel(100,120)!==ink,'layer opacity')
   press('j',{ctrlKey:true});await doc.queue
   assert(doc.layers.length===4&&selected().alpha===50,'duplicate with opacity')
   act('lock:'+selected().id);await doc.queue
   const locked=doc.revision
   press('b');drag(100,200,230,200);await doc.queue
   assert(locked===doc.revision&&pixel(150,200)===white,'locked layer rejects paint')
   $('.panelFoot [data-act^="lock:"]').click();await doc.queue
   act('delete');await doc.queue
   assert(doc.layers.length===3,'delete layer')
   press('z',{ctrlKey:true});await doc.queue
   assert(doc.layers.length===4,'undo layer deletion')
   press('a',{ctrlKey:true});assert(doc.rect.join(',')==='0,0,480,340','select all pixels')
   press('d',{ctrlKey:true})
   press('v');assert(tool==='move','move shortcut')
   press('b')
   const choose=layer=>document.querySelector('[data-layer="'+layer.id+'"]')
   choose(doc.layers.at(-1)).click()
   const beforeClick=selected().ref
   press('N',{ctrlKey:true,shiftKey:true})
   choose(doc.layers.find(l=>l.ref===original)).click()
   drag(50,230,250,230);await doc.queue
   assert(doc.layers.length===5&&original!==beforeClick&&selected().ref===original&&selected().count===1,'manual layer choice wins over delayed auto-selection')
   const slider=$('#alpha')
   slider.focus()
   slider.dispatchEvent(new KeyboardEvent('keydown',{key:'z',ctrlKey:true,bubbles:true,cancelable:true}))
   await doc.queue
   assert(selected().count===0&&pixel(120,230)===white,'undo with opacity slider focused')
   const cmd=$('#cmd'),rev=doc.revision
   cmd.focus()
   cmd.dispatchEvent(new KeyboardEvent('keydown',{key:'z',ctrlKey:true,bubbles:true,cancelable:true}))
   await doc.queue
   assert(doc.revision===rev,'editing text must not undo paint')
   view.focus()
   const lock='lock:'+selected().id
   act(lock);act(lock);await doc.queue
   assert(!selected().locked,'rapid lock and unlock')
   act(lock);await doc.queue
   act('add');drag(40,150,200,150);await doc.queue
   assert(selected().count===1&&!selected().locked&&pixel(100,150)!==white,'paint on new layer above locked one')
   const painted=selected().ref
   const to=doc.layers.at(-1),transfer=new DataTransfer()
   choose(selected()).dispatchEvent(new DragEvent('dragstart',{bubbles:true,dataTransfer:transfer}))
   choose(to).dispatchEvent(new DragEvent('drop',{bubbles:true,dataTransfer:transfer}))
   await doc.queue
   assert(to.ref!==painted&&doc.layers.at(-1).ref===painted,'drag layer to top')
   choose(selected()).dispatchEvent(new MouseEvent('click',{detail:2,bubbles:true}))
   $('#newName').value='手绘修订';act('name:renameLayer');await doc.queue
   assert(selected().name==='手绘修订','rename selected layer')
   press('t');drag(32,280,32,280)
   $('#words').value='PhotoMind';act('placeText');await doc.queue
   assert(doc.layers.length===7&&selected().name==='PhotoMind','text on a separate layer')
   press('b')
   desktop.close(doc,true)
  }
  step('save and export locations')
  const initialFolder=await desktop.send('projectFolder')
  const small=await desktop.create('云海',40,32,'白色')
  const locationReady=()=>$('#exportLocation')&&!$('#locationPane').hasAttribute('aria-busy')
  const locationAction=async name=>{
   const button=$('[data-location="'+name+'"]')
   assert(button&&!button.disabled,'missing location action '+name)
   button.click()
   await wait(locationReady,name)
   assert(!$('#locationPane [role=alert]').textContent,'folder action '+name)
  }
  act('settings')
  $('#findSetting').value='默认路径'
  $('#findSetting').dispatchEvent(new Event('input'))
  visible('[data-act="section:locations"]')
  act('section:locations')
  await wait(locationReady,'storage preferences')
  assert($('#ProjectsPath').textContent===initialFolder&&$('#ExportsPath').textContent===initialFolder+'\\导出','initial locations')
  assert(getComputedStyle($('#ProjectsPath')).userSelect==='text','selectable locations')
  await capture('settings-locations')
  await locationAction('chooseProjects')
  const library=initialFolder+'\\作品位置',fixed=initialFolder+'\\固定导出'
  assert(desktop.folder()===library&&$('#ExportsPath').textContent===library+'\\导出','unsaved follows library')
  change('#exportLocation','fixed')
  await wait(locationReady,'fixed location')
  assert($('#ExportsPath').textContent===fixed,'fixed output')
  fits('#locationPane')
  await capture('settings-fixed')
  await locationAction('openProjects')
  await locationAction('openExports')
  closeTab(current.id)
  await desktop.saveProject(small,false,'Codex')
  assert(small.path===library+'\\Codex\\云海\\云海.photomind','new Agent project in chosen folder')
  const target={name:small.name,format:'png'}
  await desktop.send('export',small,target)
  const next=await desktop.send('export',small,target)
  assert(next.file==='云海 (2).png','fixed folder collision protection')
  const bundle=await desktop.send('deliver',small,{name:small.name})
  assert(bundle.folder===fixed+'\\云海','delivery follows fixed location')
  connection('locations')
  await wait(locationReady,'reopen locations')
  assert($('#exportLocation').value==='fixed','fixed mode restored')
  await locationAction('resetProjects')
  assert(desktop.folder()===initialFolder&&$('#ExportsPath').textContent===fixed,'independent project reset')
  change('#exportLocation','follow')
  await wait(locationReady,'follow current project')
  const here=await desktop.send('projectFolder',small)
  assert(here===library+'\\Codex\\云海'&&$('#ExportsPath').textContent===here+'\\导出','keep initialFolder project')
  closeTab(current.id)
  await desktop.send('export',small,target)
  log.locations={initialFolder,library,fixed,here}
  desktop.close(small,true)
  step("done")
  assert(!log.errors.length,'runtime errors')
  log.ok=true
 }catch(e){
  log.failure=String(e);log.stack=e.stack;log.message=document.querySelector('#toast')?.textContent
  log.panel=document.querySelector('#techMessage')?.textContent
  try{await capture('failed')}catch{}
 }finally{
  if(previousFollow!==null)save('followDetail',previousFollow)
  window.__report=log
 }
})()
