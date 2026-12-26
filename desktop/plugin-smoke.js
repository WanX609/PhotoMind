// Only runs in a disposable profile selected by --self-test.
(async()=>{
 const began=performance.now(),report={ok:false,steps:[],errors:[],startupMs:window.__pluginStartupMs}
 const assert=(v,why)=>{if(!v)throw Error(why)}
 const sleep=ms=>new Promise(r=>setTimeout(r,ms))
 async function wait(fn,why,ms=11000){
  const start=performance.now()
  while(!fn()){
   if(performance.now()-start>ms)throw Error('timeout '+why+' '+($('#toast')?.textContent||''))
   await sleep(20)
  }
  const elapsed=Math.round(performance.now()-start)
  if(elapsed>(report.slowest?.ms||0))report.slowest={why,ms:elapsed}
 }
 const send=desktop.plugins.command
 const official='photomind.collaboration',counter='example.live-count'
 const row=(state,id)=>state.installed.find(r=>r.pack.id===id)
 const signal=phase=>desktop.send('signal',null,{phase:'pack-'+phase})
 const stage=window.__pluginStage
 window.__liveCheck=true
 window.addEventListener('error',e=>report.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>report.errors.push(String(e.reason)))
 const loaded=()=>performance.getEntriesByType('resource').some(x=>/\/(live-views|view-worker)\.js$/.test(x.name))
 const preferences=()=>performance.getEntriesByType('resource').some(x=>x.name.endsWith('/plugin-manager.js'))
 const workers=new Set()
 let replies=0
 // Observe both transports. The controller's Job counter below checks that
 // process-mode messages really launched OS children, independent of these hooks.
 let browserStarts=0
 desktop.plugins.command=(args,signal)=>{
  const {op,grant}=args
  if(op==='release'||op==='suspend')workers.delete(grant)
  if(op!=='render')return send(args,signal)
  workers.add(grant)
  return send(args,signal).then(packet=>{replies++;return packet})
 }
 const NativeWorker=window.Worker
 window.Worker=class extends NativeWorker{
  constructor(src,options){
   super(src,options)
   if(String(src).startsWith('data:')){
    browserStarts++;workers.add(this)
    this.addEventListener('message',()=>replies++)
   }
  }
  terminate(){workers.delete(this);super.terminate()}
 }
 async function rejected(call,label,reason=''){
  let rejected=false
  try{await call()}catch(e){rejected=e.message.includes(reason)}
  assert(rejected,label+' was accepted')
 }
 async function change(op,id,extra={}){
  const data=await send({op,id,...extra})
  if(data.state)desktop.plugins.use(data.state.active,data.state.bindings,data.changed)
  return data.state||data
 }
 async function preview(source,op='file',id=''){
  await signal(source)
  return await send({op,id})
 }
 async function install(source,op='file',id=''){
  const candidate=await preview(source,op,id)
  assert(candidate.ticket&&!candidate.pack.worker,'missing preview')
  return change('install',id,{ticket:candidate.ticket})
 }
 async function browse(){
  for(const label of ['repeated','traversal','substitution','unexpected','replaces','over-limit','duplicate']){
   await signal(label)
   await rejected(()=>send({op:'directory'}),'directory '+label)
  }
  await signal('directory')
  connection('plugins')
  const id='example.harbor'
  const action=op=>$('#pluginPane [data-plugin="'+op+'"]:not(:disabled)')
  const harbor=op=>$('#pluginPane [data-id="'+id+'"][data-plugin="'+op+'"]:not(:disabled)')
  const filter=q=>{
   const input=$('#packSearch')
   input.value=q
   input.dispatchEvent(new Event('input',{bubbles:true}))
   return $$('#pluginPane [data-pack]:not([hidden])').map(e=>e.dataset.pack)
  }
  await wait(()=>action('directory'),'directory entry')
  assert(!action('listed'),'directory fetched before request')
  action('directory').click()
  await wait(()=>harbor('listed'),'browse directory')
  assert($$('[data-pack="example.sketchbook"]').length===1,'installed plugin repeated in directory')
  assert(filter(' absent.directory ').length===0&&!$('#packEmpty').hidden,'empty search')
  assert(filter('WaNx609/PHOTOMIND').includes(id)&&filter('  EXAMPLE.harbOr ').join()===id,'source or id lookup')
  assert(filter('雾港').join()===id&&$('#packEmpty').hidden,'title search')
  filter('')
  await desktop.send('capture',null,{name:'plugin-directory'})
  await signal('junk')
  action('directory').click()
  await wait(()=>harbor('listed')&&$('#packMessage').textContent.includes('无法解析'),'failed refresh kept prior results')
  await signal('panel')
  harbor('listed').click()
  await wait(()=>harbor('listed')&&$('#packMessage').textContent.includes('编号已变化'),'reject wrong file identity')
  assert(!action('install'),'wrong plugin got an install action')
  await signal('harbor')
  harbor('listed').click()
  await wait(()=>action('install'),'preview from directory')
  const url='https://raw.githubusercontent.com/WanX609/PhotoMind/main/plugins/example.harbor.pmpack'
  assert($('.packSource').textContent.includes(url)&&!$('.verified'),'source or publisher mismatch')
  action('back').click()
  await wait(()=>harbor('listed'),'back to directory')
  assert(!row((await send({op:'list'})).state,id),'download installed without approval')
  harbor('listed').click()
  await wait(()=>action('install'),'second preview')
  action('install').click()
  await wait(()=>harbor('enable'),'explicit activation')
  const saved=row((await send({op:'list'})).state,id)
  assert(!saved.enabled&&saved.source===url&&!harbor('listed'),'unapproved activation, changed source or duplicate')
  harbor('enable').click()
  await wait(()=>harbor('disable')&&desktop.plugins.hasPalettes,'palette enabled')
  harbor('ask').click()
  harbor('remove').click()
  await wait(()=>harbor('listed')&&!desktop.plugins.hasPalettes,'removed and discoverable')
  report.steps.push('discovery','search','source check','manual approval')
 }
 try{
  await wait(()=>desktop.enginePath()&&$('.tabs .tab'),'startup')
  const home=current
  if(stage===12){
   // Measure the actual home page before requesting the full plugin list.
   const observe=async()=>{
    const {privateMiB,privateWorkingSetMiB,cpuMs,ms,processes,pluginGrants,pluginProcesses,pluginPeakBytes,mb}=await desktop.send('measure')
    return {privateMiB,privateWorkingSetMiB,cpuMs,ms,processes,workers:workers.size,pluginGrants,pluginProcesses,pluginPeakBytes,mb}
   }
   report.start=await observe()
   await sleep(window.__pluginIdle*1000)
   report.idle=await observe()
   assert(!report.start.pluginProcesses&&!report.idle.pluginProcesses,'plugin process at startup')
   assert(!loaded()&&!preferences()&&!workers.size,'background script at startup')
   assert(!desktop.plugins.activity.size,'background activation at startup')
   const time=performance.now()
   await desktop.create('插件基准',480,320,'透明')
   report.canvasMs=Math.round(performance.now()-time)
   const art=current,enabled=report.startupMs.activeBytes>2
   async function showViews(){
    await wait(()=>$$('footer [data-view]').filter(n=>n.textContent).length===3,'three status views')
    report.visibleMs??=Math.round(performance.now()-time)
    assert(workers.size===3,'invisible worker')
    run('props')
    await wait(()=>$$('.pluginPanels details').length===3,'panel declarations')
    assert(workers.size===3,'collapsed worker')
    $$('.pluginPanels summary').forEach(b=>b.click())
    await wait(()=>$$('.pluginPanels dd').length===9,'three properties panels')
    assert(workers.size===6,'missing panel')
    const running=Array.from(desktop.plugins.activity.values())
    assert(running.length===6&&running.every(s=>s.running===1&&s.first>=0),'missing activity')
    if(!report.firstReplies)report.firstReplies=running.map(s=>s.first)
   }
   if(enabled)await showViews()
   report.editor=await observe()
   async function leave(){
    activate(home)
    assert(workers.size===0&&!report.errors.length,'leak or startup error')
    assert(![...desktop.plugins.activity.values()].some(s=>s.running),'activity count leak')
    const state=await observe()
    assert(state.pluginGrants===0,'native grant remained active')
    return state
   }
   assert(!browserStarts&&report.editor.pluginProcesses===report.editor.workers,'wrong number of OS workers')
   assert(report.editor.pluginGrants===report.editor.workers,'grant count differs from mounted views')
   report.after=await leave()
   const frame=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
   if(window.__pluginCycles){
    // Reuse the same project. New documents would also grow the tab list,
    // the gallery and engine state, confounding the lifetime measurement.
    report.switches=[]
    for(let i=0;i<window.__pluginCycles;i++){
     await frame()
     activate(art)
     if(enabled)await showViews()
     else run('props')
     await frame()
     assert(current===art&&workers.size===report.editor.workers,'editor remount')
     report.switches.push(await leave())
    }
    await sleep(1000*Math.min(15,window.__pluginIdle))
    report.settled=await observe()
    assert(!report.settled.workers&&!report.settled.pluginGrants,'view returned on home')
   }
   // Measure management separately, after the startup and editing samples.
   const opened=performance.now()
   connection('plugins')
   await wait(()=>$('#packSearch'),'open preferences')
   await frame()
   const input=$('#packSearch'),ready=performance.now()
   report.manager={openMs:Math.round(ready-opened),nodes:$$('#pluginPane *').length}
   const available=(await send({op:'list'})).state.installed
   if(available.length){
    const id=available.at(-1).pack.id
    if(available.length>24){
     const first=()=>$('#packResults [data-pack]')?.dataset.pack
     assert(report.manager.nodes<1000&&first()===available[0].pack.id,'unbounded list or missing first item')
     $('#packResults [data-turn="1"]').click()
     assert(first()===available[24].pack.id,'next page')
     $('#packResults [data-turn="-1"]').click()
     assert(first()===available[0].pack.id,'previous page')
     await frame()
    }
    const filter=async value=>{
     const at=performance.now()
     input.value=value
     input.dispatchEvent(new Event('input',{bubbles:true}))
     await frame()
     return Math.round(performance.now()-at)
    }
    report.manager.searchMs=await filter(id)
    const visible=$$('#pluginPane [data-pack]:not([hidden])')
    assert(visible.length===1&&visible[0].dataset.pack===id,'last installed pack missing from search')
    report.manager.clearMs=await filter('')
    assert(!$('#packEmpty:not([hidden])')&&!workers.size,'search changed activation')
   }
   report.ok=true
   return
  }
  const status=()=>$('.viewStat')?.textContent
  const live=()=>liveUI.handle('liveNext')
  let state=(await send({op:'list'})).state
  assert(!loaded()&&!preferences()&&workers.size===0&&!JSON.stringify(state).includes('function render'),'eager script load')
  if(stage<4)assert(!row(state,'example.sketchbook').enabled,'old preference changed')
  const view=()=>page.classList.contains('extensionView')
  if(stage===13||stage===14){
   const id='atelier.stroke',version='1.0.0'
   const share=op=>change(op,id,{version})
   if(stage===13){
    await install('bad-recipe')
    await change('enable','atelier.invalid')
    await rejected(()=>change('publish','atelier.invalid',{version}),'invalid shared recipe')
    assert(!(await send({op:'list'})).state.shared.length,'invalid shared recipe became discoverable')
    await change('remove','atelier.invalid')
    await install('hybrid')
    await rejected(()=>share('publish'),'disabled publication')
    await change('enable',id)
    assert(!(await send({op:'list'})).state.shared.length,'silent publication')
    connection('plugins')
    const control=op=>$('#pluginPane [data-id="'+id+'"][data-plugin="'+op+'"]:not(:disabled)')
    await wait(()=>control('publish'),'authorise library')
    for(const op of ['publish','unpublish','publish']){
     const b=control(op)
     b.closest('details').open=true
     b.click()
     await wait(()=>control(op==='publish'?'unpublish':'publish'),'toggle library '+op)
    }
    assert(!workers.size,'publishing a recipe launched its script')
    report.steps.push('explicit publish','revoke','republish')
   }else{
    assert(state.shared.includes(id),'restart lost sharing')
    assert(!(await change('disable',id)).shared.length,'disable retained sharing')
    await change('enable',id)
    await share('publish')
    assert(!(await install('hybrid2')).shared.length,'new revision inherited sharing')
    await rejected(()=>share('publish'),'stale permission')
    await change('publish',id,{version:'1.1.0'})
    assert(!(await change('remove',id)).shared.length,'uninstall retained sharing')
    report.steps.push('automatic revocation','stale version')
    for(const key of ['hybrid','hybrid2','hybrid3','hybrid4','hybrid5'])await install(key)
    const item=row(await change('enable',id),id)
    assert(item.previous==='1.3.0'&&!item.older&&!JSON.stringify(item).includes('private template'),'eager detail lookup')
    const details=await send({op:'details',id,version:item.pack.version})
    assert(details.older.join()==='1.2.0,1.1.0'&&details.commands[0].text==='private template','bounded revision list')
    await rejected(()=>send({op:'details',id,version}),'stale template details')
   }
  }else if(stage===24){
   const id='atelier.stroke',item=row(state,id)
   const details=await send({op:'details',id,version:item.pack.version})
   assert(item.previous==='1.3.0'&&!details.older.length&&details.commands.length,'busy history blocked details')
   await rejected(()=>change('rollback',id),'rollback truncated busy history')
   await rejected(()=>install('hybrid6'),'upgrade truncated busy history')
   report.steps.push('preserve busy history')
  }else if(stage===15){
   const id='atelier.stroke'
   assert((await send({op:'details',id,version:row(state,id).pack.version})).older.join()==='1.2.0,1.1.0','restart lost earlier versions')
   await rejected(()=>change('rollback',id,{target:'1.0.0'}),'retired revision')
   await rejected(()=>change('rollback',id,{version:'1.3.0',target:'1.2.0'}),'stale version')
   connection('plugins')
   const target=()=>$('#pluginPane [data-plugin="rollback"][data-target="1.2.0"]')
   const detail=()=>$('#pluginPane details[data-inspect="atelier.stroke"]')
   await wait(detail,'installed details')
   assert(!target()&&!detail().textContent.includes('private template'),'eager template or rollback controls')
   detail().open=true
   await wait(()=>target(),'older version selector')
   assert(detail().textContent.includes('private template'),'template detail missing')
   target().closest('details').open=true
   target().click()
   await wait(()=>$('#pluginPane [data-plugin="rollback"]:not(:disabled)')&&!target(),'older version restored')
   const restored=row((await send({op:'list'})).state,id)
   assert(restored.pack.version==='1.2.0'&&restored.enabled&&restored.previous==='1.1.0','wrong history')
   assert(row(await change('rollback',id),id).pack.version==='1.1.0','second step')
   await change('remove',id)
   report.steps.push('retention','selected rollback','chain','clean removal')
  }else if(stage===10){
   const candidate=await send({op:'file'})
   const {id,version,view:slot,permissions}=candidate.pack
   const installed=await change('install',id,{ticket:candidate.ticket})
   assert(!row(installed,id).enabled,'implicitly enabled')
   await change('enable',id)
   assert(!workers.size,'unexpected background worker')
   Object.assign(report,{id,version,slot,permissions})
   report.steps.push('install','enable')
   if(slot){
    if(slot.startsWith('editor.')){
     await desktop.create('插件试验',320,240,'透明')
     if(slot==='editor.panel'){
      run('props')
      await wait(()=>$('.pluginPanels summary'),'properties panel')
      assert(!workers.size,'folded panel loaded a worker')
      $('.pluginPanels summary').click()
     }
    }
    else if(slot==='settings.shortcuts')connection('help')
    else live()
    await wait(()=>{
     if(replies&&!workers.size)throw Error('view rejected '+$('#toast').textContent)
     if(!replies||workers.size!==1)return false
     if(slot==='settings.shortcuts')return $('#bindingRows')
     return slot==='live.workspace'?view():document.querySelector('[data-view="'+id+'"]')
    },'render '+id,6500)
    activate(home)
    assert(!workers.size,'view not released')
    report.steps.push('render','dispose')
   }
   await change('disable',id)
   await change('remove',id)
   report.steps.push('disable','remove')
  }else if(stage===11){
   assert(state.deferred?.join()==='future.panel,future.ribbon'&&!JSON.stringify(state).includes('installationNote'),
    'missing future registrations or inactive metadata exposed')
   assert(!state.active.some(p=>p.id.startsWith('future.')),'activated unknown registration')
   await rejected(()=>send({op:'activate',id:'future.panel',version:'1.0.0'}),'future activation')
   await rejected(()=>preview('old-api'),'incompatible overwrite','当前版本无法管理')
   const future=row(state,counter)
   assert(future?.compatible===false&&!future.enabled&&future.previous==='1.0.0'&&
    !state.active.some(pack=>pack.id===counter),'incompatible extension active or lost on downgrade')
   await rejected(()=>send({op:'activate',id:counter,version:future.pack.version}),'incompatible worker')
   await rejected(()=>change('enable',counter),'incompatible enable')
   const other='example.return'
   const updated=row(await install('supported','file',other),other)
   assert(updated.compatible&&!updated.enabled&&updated.previous==='1.0.0','update lost compatible fallback or auto-enabled')
   assert(row(await change('rollback',other),other).pack.version==='1.0.0','update rollback missed compatible revision')
   await change('remove',other)
   const control=op=>$('#pluginPane [data-id="'+counter+'"][data-plugin="'+op+'"]')
   connection('plugins')
   await wait(()=>control('rollback'),'host downgrade recovery')
   const reserved=$('#pluginPane [data-pack="future.panel"]')
   assert(reserved&&!reserved.querySelector('button')&&reserved.textContent.includes('当前版本无法管理'),
    'missing read-only registration')
   assert(!control('enable')&&control('ask')&&control('rollback').closest('[data-pack]').innerText.includes('9999.0.0'),
    'downgrade actions or minimum version missing')
   control('rollback').click()
   await wait(()=>control('enable'),'restore compatible package')
   const restored=row((await send({op:'list'})).state,counter)
   assert(!restored.enabled&&restored.compatible&&restored.pack.version==='1.0.0','unsafe rollback activation')
   control('enable').click()
   await wait(()=>control('disable'),'enable after rollback')
   activate(home)
   live()
   await wait(()=>status()&&workers.size===1,'restored counter')
   await change('remove',counter)
   assert(!workers.size,'restored worker survived uninstall')
   report.steps.push('host downgrade','future registrations','rollback','explicit enable','remove')
  }else if(stage>=6&&stage<=9){
   const shortcuts='photomind.shortcuts'
   const key=(key,opts={},target=document.body)=>target.dispatchEvent(new KeyboardEvent('keydown',{key,...opts,bubbles:true,cancelable:true}))
   const binding=id=>$('#bindingRows [data-binding="'+id+'"]:not([data-reset])')
   const editorLoaded=()=>performance.getEntriesByType('resource').some(x=>x.name.endsWith('/shortcut-editor.js'))
   assert(!editorLoaded(),'shortcut code loaded at startup')
   if(stage===6){
    connection('help')
    assert(!$('#bindingFind')&&!workers.size,'uninstalled shortcut editor')
    connection('plugins')
    const control=op=>$('#pluginPane [data-plugin="'+op+'"][data-id="'+shortcuts+'"]:not([disabled])')
    await wait(()=>control('official'),'shortcut package')
    control('official').click()
    await wait(()=>$('#pluginPane [data-plugin=install]'),'shortcut preview')
    assert(!$('.packGrants').textContent.includes('绘画'),'wrong consent')
    $('#pluginPane [data-plugin=install]').click()
    await wait(()=>control('enable'),'shortcut installed')
    control('enable').click()
    await wait(()=>control('disable'),'shortcut enabled')
    assert(!editorLoaded()&&!workers.size&&!desktop.plugins.views.length,'shortcut active outside settings')
    $('#pluginPane [data-act=help]').click()
    await wait(()=>binding('undo'),'shortcut rows')
    assert(workers.size===1,'no editor worker')
    await desktop.send('capture',null,{name:'shortcut-editor'})
    const search=$('#bindingFind')
    search.value='Ctrl z';search.dispatchEvent(new Event('input'))
    await wait(()=>binding('undo')&&!binding('redo'),'shortcut search')
    search.value='';search.dispatchEvent(new Event('input'))
    await wait(()=>binding('tool:pen'),'shortcut clear search')
    binding('tool:pen').click()
    const capture=$('#bindingCapture')
    key('b',{altKey:true},capture)
    await wait(()=>$('#bindingSave').textContent==='替换并保存','shortcut global conflict')
    assert($('#bindingNote').textContent.includes('新建画布'),'unexplained conflict')
    key('v',{},capture)
    await wait(()=>$('#bindingNote').textContent.includes('移动'),'shortcut alias conflict')
    await desktop.send('capture',null,{name:'shortcut-conflict'})
    $('#bindingSave').click()
    await wait(()=>!dialog.open&&binding('tool:pen').textContent==='V','shortcut replace')
    assert(keymap.show('tool:move')==='M','unrelated alias removed')
    binding('undo').click()
    key('v',{ctrlKey:true},$('#bindingCapture'))
    assert($('#bindingSave').disabled,'paste key stolen')
    key('u',{ctrlKey:true},$('#bindingCapture'))
    await wait(()=>!$('#bindingSave').disabled,'record undo')
    $('#bindingSave').click()
    await wait(()=>!dialog.open&&binding('undo').textContent==='Ctrl+U','save undo')
    $('#bindingChanged').click()
    await wait(()=>!binding('redo')&&binding('undo'),'modified filter')
    activate(home)
    assert(!workers.size,'shortcut editor leaked')
    report.steps.push('install','record','conflict','change','dispose')
   }else if(stage===7){
    assert(keymap.show('undo')==='Ctrl+U'&&keymap.show('tool:pen')==='V','bindings not restored')
    const art=await desktop.create('按键测试',320,240,'透明')
    key('e');assert(tool==='eraser','eraser')
    key('v',{},$('#cmd'));assert(tool==='eraser','typed text selected pen')
    key('v');assert(tool==='pen','remapped brush')
    assert($('[data-act="tool:pen"]').title.endsWith('V'),'stale tool hint')
    const count=art.layers.length
    key('N',{ctrlKey:true,shiftKey:true})
    await wait(()=>art.layers.length>count&&!art.pending,'new layer')
    key('z',{ctrlKey:true})
    assert(!art.pending&&art.layers.length>count,'old undo still triggered')
    key('u',{ctrlKey:true})
    await wait(()=>art.layers.length===count&&!art.pending,'remapped undo command')
    key('Z',{ctrlKey:true,shiftKey:true})
    await wait(()=>art.layers.length>count&&!art.pending,'redo command')
    assert(!workers.size&&!editorLoaded(),'hotkeys spawned a worker')
    await change('disable',shortcuts)
    assert(keymap.show('undo')==='Ctrl+Z','disable')
    await change('enable',shortcuts)
    assert(keymap.show('undo')==='Ctrl+U','re-enable')
    const info=row(state,shortcuts).pack
    await desktop.send('signal',null,{phase:'hold-engine'})
    await wait(()=>window.__engineHeld,'reserve document queue')
    const {grant}=await send({op:'activate',id:shortcuts,version:info.version})
    window.__engineHeld=false
    report.steps.push('activate during engine work')
    await rejected(()=>send({op:'bindings',grant,stamp:'stale',values:{}}),'stale settings')
    await send({op:'release',grant,id:shortcuts})
    await rejected(()=>send({op:'bindings',grant}),'stale grant')
    connection('help')
    await wait(()=>binding('undo'),'editor after restart')
    $('[data-reset][data-binding=undo]').click()
    await wait(()=>!$('#bindingSave').disabled,'reset single')
    $('#bindingSave').click()
    await wait(()=>!dialog.open&&binding('undo').textContent==='Ctrl+Z','reset undo')
    $('#bindingReset').click();$('#bindingSave').click()
    await wait(()=>!dialog.open&&binding('tool:move').textContent==='M / V','reset defaults')
    activate(home)
    report.steps.push('restart','keyboard','disable','re-enable','stale','reset')
   }else{
    assert(keymap.show('undo')==='Ctrl+Z','invalid config changed default')
    connection('help')
    await wait(()=>$('#keysPane')?.textContent.includes('keybindings.json'),'invalid keymap warning')
    assert(!workers.size,'failed worker leaked')
    $('#bindingRepair').click()
    assert(!!$('#bindingBackup'),'missing backup confirmation')
    dialog.close()
    assert(!workers.size,'cancel unexpectedly started a worker')
    report.steps.push('invalid settings','cancel')
    if(stage===9){
     $('#bindingRepair').click()
     $('#bindingBackup').click()
     await wait(()=>!dialog.open&&binding('undo')?.textContent==='Ctrl+Z','restore malformed file')
     activate(home)
     await change('remove',shortcuts)
     report.steps.push('backup','repair','remove')
    }
   }
  }else if(stage===19){
   const last='example.schedule-12'
   assert(state.error&&state.shared.length===2&&state.scheduled,'busy files lost shares or subscriptions')
   await rejected(()=>change('updateMode',last,{mode:'auto',version:'1.0.0'}),'unsigned auto update')
   connection('plugins')
   await wait(()=>$('#packSearch'),'subscription view')
   const input=$('#packSearch')
   input.value=last
   input.dispatchEvent(new Event('input',{bubbles:true}))
   const check=$('#packResults [data-plugin="check"]')
   assert(check?.dataset.id===last,'locate subscription')
   const pending=await send({op:'official',id:'photomind.shortcuts'})
   const first=await send({op:'scheduled'})
   assert(first.checkedCount===12&&first.more&&!first.offers,'incomplete batch or false update')
   const next=await send({op:'scheduled'})
   assert(next.checkedCount===1&&!next.more&&next.offers,'unreachable update after failed sources')
   assert(input===$('#packSearch')&&input.value===last&&check.isConnected&&check.textContent.includes('1.1.0')&&
    document.documentElement.classList.contains('hasPackUpdate'),'background status discarded search or failed to refresh')
   assert(!(await send({op:'scheduled'})).checkedCount,'requests repeated')
   const changed=await change('install','photomind.shortcuts',{ticket:pending.ticket})
   const sub=row(changed,last).subscription
   assert(sub.version==='1.1.0'&&!sub.ready&&!sub.failed,'community update incorrectly staged')
   assert(!workers.size&&!desktop.plugins.activity.size,'schedule started a view')
   await change('remove','photomind.shortcuts')
   report.steps.push('batch failure isolation','preserve install ticket','no automatic community install')
  }else if(stage===20){
   assert(!state.scheduled&&state.error&&!(await send({op:'scheduled'})).checkedCount,'invalid schedule used')
   assert(state.installed.length===13,'schedule damage lost plugins')
   assert(state.installed.every(r=>r.subscription.mode===null),'unreadable policy shown as manual')
   await rejected(()=>change('updateMode','example.schedule-0',{mode:'manual',version:'1.0.0'}),'overwrite unreadable schedule')
   const id='example.schedule-3'
   const changed=await change(row(state,id).enabled?'disable':'enable',id)
   assert(!changed.scheduled&&changed.error===state.error,'lost paused schedule warning')
   report.steps.push('damaged preferences preserved')
  }else if(stage===21){
   assert(state.error&&!state.installed.length&&!state.shared.length,'restored an unverified share')
   report.steps.push('deferred sharing recovery')
  }else if(stage===22){
   const current=row(state,official)
   report.version=current.pack.version
   assert(state.error&&!state.scheduled&&current.subscription.failed&&!current.subscription.ready,
    'advanced installation before update preference commit')
   report.steps.push('busy schedule kept signed version')
  }else if(stage===25){
   const current=row(state,official)
   report.version=current.pack.version
   assert(!state.scheduled&&state.error&&current.subscription.mode===null,'lost unknown policy state')
   connection('plugins')
   const picker=()=>$('#pluginPane [data-mode="'+official+'"]:not(:disabled)')
   await wait(picker,'unreadable policy picker')
   const before=picker()
   assert(before.value===''&&before.selectedOptions[0].disabled,'manual already selected')
   before.value='manual';before.dispatchEvent(new Event('change',{bubbles:true}))
   await wait(()=>picker()&&picker()!==before&&picker().value==='manual','cancel pending update after recovery')
   const after=(await send({op:'list'})).state
   assert(!after.scheduled&&!after.error&&!row(after,official).subscription.ready,'pending policy survived')
   report.steps.push('recover and cancel pending update')
  }else if(stage===23){
   const id='atelier.stroke'
   assert(row(state,id)?.compatible===false&&state.error,'locked incompatible pin not detected')
   await rejected(()=>change('remove',id),'removal orphaned a shared recipe')
   report.steps.push('retained incompatible owner of busy share')
  }else if(stage>=16&&stage<=18){
   const initial=row(state,official)
   const mode=mode=>change('updateMode',official,{mode,version:initial.pack.version})
   const scheduled=()=>send({op:'scheduled'})
   report.version=initial.pack.version
   assert(initial.enabled&&initial.subscription.automatic,'missing signed subscription')
   if(stage===16){
    assert(!state.scheduled&&!(await scheduled()).checkedCount,'manual made a background check')
    connection('plugins')
    const policy=()=>$('#pluginPane [data-mode="'+official+'"]:not(:disabled)')
    await wait(()=>policy(),'policy picker')
    const before=policy()
    before.value='notify';before.dispatchEvent(new Event('change',{bubbles:true}))
    await wait(()=>policy()&&policy()!==before&&policy().value==='notify','save notify preference')
    const preview=await send({op:'check',id:official})
    const result=await scheduled()
    assert(result.offers&&result.checkedCount===1&&!(await scheduled()).checkedCount,'notice / throttling')
    const notice=row((await send({op:'list'})).state,official).subscription
    assert(notice.version===preview.pack.version&&!notice.ready,'notify auto-installed')
    await rejected(()=>mode('unknown'),'unknown subscription')
    await rejected(()=>change('updateMode',official,{version:'0.0.1',mode:'auto'}),'changed installation')
    activate(home)
   }
   if(stage===17)assert(initial.subscription.failed&&!initial.subscription.ready&&state.error,'damaged pending package')
   if(stage!==18){
    await mode('auto')
    live()
    await wait(view,'live view during scheduled check')
    const prior=desktop.plugins.activity.get(official).starts
    const candidate=await send({op:'check',id:official})
    assert((await scheduled()).offers,'missing staged update')
    const staged=row((await send({op:'list'})).state,official)
    assert(staged.subscription.ready&&staged.subscription.version===candidate.pack.version,'unstaged update')
    assert(staged.pack.version===initial.pack.version&&desktop.plugins.activity.get(official).starts===prior&&view(),'live view interrupted')
    if(stage===16){
     const cancelled=await mode('manual')
     assert(!cancelled.scheduled&&!cancelled.offers&&!row(cancelled,official).subscription.ready&&
      !(await scheduled()).checkedCount,'manual did not cancel pending installation')
     await mode('auto')
     assert((await scheduled()).offers&&row((await send({op:'list'})).state,official).subscription.ready,
      're-authorised update missing')
     report.steps.push('cancel and re-authorise')
    }
   }else{
    assert(initial.previous&&initial.subscription.mode==='auto'&&!state.offers,'activation did not keep policy')
    const back=row(await change('rollback',official),official)
    assert(back.subscription.mode==='manual'&&!(await scheduled()).checkedCount,'rollback restarted auto update')
    report.restored=back.pack.version
   }
   report.steps.push('scheduled policies','startup apply')
  }else if(stage>=29&&stage<=32){
   if(stage===29){
    await install('counter')
    state=await change('enable',counter)
    state=await change('runtime',counter,{version:row(state,counter).pack.version,mode:'worker'})
    assert(row(state,counter).runtime==='worker','old compatibility not selected')
   }else{
    if(stage===30){
     assert(row(state,counter).runtime==='worker','lost explicit preference on restart')
     state=await install('v2','check',counter)
     await rejected(()=>change('rollback',counter),'locked target preference')
     state=(await send({op:'list'})).state
     assert(row(state,counter).previous==='1.0.0','failed rollback lost history')
    }else if(stage===31)state=await change('rollback',counter)
    assert(row(state,counter).runtime==='process','unexpected browser opt-in')
    live()
    const expected=stage===30?'新版计数 <b>':'等待落笔'
    await wait(()=>status()===expected,'selected revision')
    assert(!browserStarts&&(await desktop.send('measure')).pluginProcesses===1,'stale browser choice')
    activate(home)
   }
   report.steps.push('restart-safe runtime selection')
  }else if(stage>=26&&stage<=28){
   // Upgrade an existing signed workspace without reinstalling it. No catalog
   // is present at this point. Measure the host, independently of our JS hooks.
   const installed=row(state,official)
   assert(installed?.enabled&&installed.runtime==='process','signed view lost or runtime changed')
   report.version=installed.pack.version
   const measure=()=>desktop.send('measure')
   assert((await measure()).pluginProcesses===0,'worker at startup')
   if(stage===28){
    const grant=await send({op:'activate',id:official,version:report.version})
    assert(grant.runtime==='process'&&!grant.worker,'unexpected compatibility activation')
    await rejected(()=>send({op:'render',grant:grant.grant,id:official,serial:1,locale:'en-US',state:{}}),'missing native bridge')
    const {pluginProcesses,pluginGrants}=await measure()
    assert(!pluginProcesses&&!pluginGrants&&!browserStarts,'unsafe fallback or grant leak')
    report.steps.push('missing bridge contained')
   }else{
    live()
    await wait(()=>view()&&replies>0,'upgraded live workspace')
    const {pluginProcesses,pluginGrants,pluginPeakBytes}=await measure()
    assert(pluginProcesses===1&&pluginGrants===1&&pluginPeakBytes>0&&!browserStarts,'wrong view runtime')
    Object.assign(report,{pluginProcesses,pluginPeakBytes,browserStarts})
    if(stage===27){
     await signal('running')
     await sleep(30000)
     throw Error('owner loss not exercised')
    }
    activate(home)
    assert(!workers.size,'worker retained on home')
    report.steps.push('upgraded workspace','isolated process','return home')
   }
  }else if(stage===4||stage===5){
   const hint=()=>$('.liveReadonly')?.title
   if(stage===4){
    const pack=await send({op:'official'})
    await change('install',official,{ticket:pack.ticket})
    state=await change('enable',official)
   }
   live()
   await wait(view,'signed workspace')
   if(stage===5){
    const previous=row(state,official).pack.version
    const upgrade=await send({op:'check',id:official})
    assert(!upgrade.expanded&&upgrade.update,'unexpected publisher upgrade')
    state=await change('install',official,{ticket:upgrade.ticket})
    assert(row(state,official).previous===previous,'no rollback point')
    await wait(()=>view()&&hint()&&workers.size===1,'signed view update')
   }
   report.version=row(state,official).pack.version;report.hint=hint()
   if(stage===5){
    await change('rollback',official)
    await wait(()=>view()&&!hint()&&workers.size===1,'signed view rollback')
    report.restored=hint()
   }
   report.steps.push('publisher')
  }else if(stage===1){
   report.steps.push('upgrade')
   assert(row(state,official).upgrade&&!row(state,official).enabled,'legacy flag still active')
   connection('plugins')
   const button=op=>$('#pluginPane [data-plugin="'+op+'"]:not([disabled])')
   await wait(()=>button('check'),'upgrade')
   const upgrade=$('#pluginPane [data-pack="'+official+'"] [data-plugin=check]')
   assert(upgrade.textContent==='升级','migration label')
   upgrade.click()
   await wait(()=>button('install'),'upgrade preview')
   assert(button('install').textContent==='升级并启用'&&$('.packGrants'),'missing consent')
   button('install').click()
   await wait(()=>desktop.plugins.views.length===1,'upgrade result')
   assert(preferences()&&!loaded()&&workers.size===0,'eager view initialization')
   closeTab(current.id)
   live()
   await wait(view,'upgraded view')
   activate(home)
   assert(!workers.size,'worker remained on home')
   report.steps.push('lazy')
  }else if(stage===2){
   assert(row(state,official).enabled,'missing install')
   live()
   await wait(view,'offline activation')
   const watch=current
   assert(workers.size===1,'unnecessary workers')
   activate(home)
   await rejected(()=>send({op:'check',id:official}),'missing upstream')
   for(const name of ['unknown','forbidden','tampered','duplicate','junk','legacy','oversize','bad-color','bad-version','swap']){
    await rejected(()=>preview(name),name)
   }
   for(const url of ['http://example.org/pack.pmpack','https://localhost/pack.pmpack',
    'https://example.org/pack.zip','https://example.org/pack.pmpack?key=private']){
    await rejected(()=>send({op:'url',url}),'invalid download URL')
   }
   report.steps.push('offline','validation')
   const sketch='example.sketchbook'
   const original=row(state,sketch).source
   await change('enable',sketch)
   await rejected(()=>preview('moved'),'silent change of origin')
   await rejected(()=>preview('counter','file',sketch),'wrong ID')
   const moved=await preview('moved','file',sketch)
   assert(moved.moved&&!moved.expanded,'source change not disclosed')
   state=await change('install',sketch,{ticket:moved.ticket})
   assert(!row(state,sketch).enabled&&row(state,sketch).source!==original,'silent re-enable')
   state=await change('rollback',sketch)
   assert(!row(state,sketch).enabled&&row(state,sketch).source===original,'lost source on rollback')
   report.steps.push('origin')
   const canceled=await preview('counter')
   await send({op:'cancel'})
   await rejected(()=>send({op:'install',ticket:canceled.ticket}),'expired approval')
   const forgotten=await preview('counter')
   await send({op:'list'})
   await rejected(()=>send({op:'install',ticket:forgotten.ticket}),'hidden approval')
   state=await install('counter')
   assert(!row(state,counter).enabled,'implicitly trusted')
   await rejected(()=>send({op:'activate',id:counter,version:'1.0.0'}),'disabled view')
   await change('enable',counter)
   activate(watch)
   await wait(()=>view()&&status()==='等待落笔','two independent views')
   assert(workers.size===2&&!browserStarts,'worker count')
   const activation=await send({op:'activate',id:counter,version:'1.0.0'})
   assert(activation.runtime==='process'&&!('worker' in activation),'source crossed the WebView boundary')
   const request={op:'render',grant:activation.grant,serial:1,locale:'de-DE',state:{frame:{},live:{}}}
   await rejected(()=>send({...request,id:official}),'cross-view grant')
   await send({op:'release',id:counter,grant:activation.grant})
   await rejected(()=>send({...request,id:counter}),'expired grant')
   const controls=()=>document.querySelector('[data-runtime="example.live-count"]')
   connection('plugins')
   await wait(controls,'runtime choice')
   assert(controls().value==='process'&&!document.querySelector('[data-runtime="example.sketchbook"]'),'runtime default')
   const originalControl=controls()
   originalControl.value='worker'
   originalControl.dispatchEvent(new Event('change',{bubbles:true}))
   await wait(()=>controls()&&controls()!==originalControl&&controls().value==='worker','browser opt-in')
   closeTab(current.id);activate(watch)
   await wait(()=>view()&&status()==='等待落笔'&&browserStarts===1,'explicit compatibility')
   report.steps.push('process default','private grant','compatibility opt-in')
   await rejected(()=>preview('reused','check',counter),'changed same-version worker','内容已变化')
   await rejected(()=>preview('future','check',counter),'future host','9999.0.0')
   assert(workers.size===2&&status()==='等待落笔'&&!(await preview('counter','check',counter)).ticket,'lost installed view')
   report.steps.push('immutable versions','host compatibility')
   const workspaceNode=$('.viewActions'),surface=$('#liveImage')
   state=await install('v2','check',counter)
   await wait(()=>view()&&status()==='新版计数 <b>','updated status')
   assert(row(state,counter).runtime==='process'&&browserStarts===1,'new bytes inherited browser access')
   assert(workspaceNode&&workspaceNode===$('.viewActions')&&surface&&surface===$('#liveImage'),'status upgrade reset the live canvas')
   assert(!$('.viewStat b')&&row(state,counter).enabled,'unsafe markup')
   await change('rollback',counter)
   await wait(()=>view()&&status()==='等待落笔','rollback')
   assert(browserStarts===1,'rollback reused a retired browser choice')
   for(let i=0;i<8;i++){activate(home);activate(watch)}
   await wait(()=>view()&&status()==='等待落笔','switch race')
   assert(workers.size===2,'leaked worker after switching')
   report.steps.push('update','rollback','switch')
   await signal('higher')
   const meta=await send({op:'check',id:counter,probe:true})
   assert(meta.available&&!meta.ticket&&!meta.pack&&meta.version==='1.1.0','probe exposed install or content')
   connection('plugins')
   const all=()=>$('#pluginPane [data-plugin=all]:not(:disabled)')
   await wait(all,'check all')
   all().click()
   $('#packMessage button').click()
   await wait(()=>all()&&$('#packMessage').textContent.includes('已取消检查'),'cancel inventory')
   all().click()
   const review=()=>$('#pluginPane [data-pack="example.live-count"] [data-plugin=check]')
   await wait(()=>all()&&review()?.textContent.includes('1.1.0'),'found update')
   assert($('#pluginPane [data-pack="photomind.collaboration"] .packFailure')&&!workers.size,'missing source blocked inventory')
   review().click()
   await wait(()=>$('#pluginPane [data-plugin=install]'),'permission review')
   assert(Array.from($$('#pluginPane .packGrants')).some(n=>n.textContent.includes('新增权限')&&n.textContent.includes('图层')),'permission labels')
   $('#pluginPane [data-plugin=back]').click()
   closeTab(current.id);activate(watch)
   await wait(()=>view()&&status()==='等待落笔','declined upgrade replaced running plugin')
   report.steps.push('check all','cancel','review permissions')
   const proposal=await preview('higher','check',counter)
   assert(proposal.expanded&&proposal.added.join()==='live.layers'&&!proposal.removed.length,'permission diff')
   state=await change('install',counter,{ticket:proposal.ticket})
   assert(!row(state,counter).enabled,'broader access should require consent')
   await rejected(()=>change('enable',counter),'view conflict')
   await change('rollback',counter)
   await change('enable',counter)
   await wait(()=>view()&&status()==='等待落笔','permissions restored')
   // A worker disappears briefly during a normal upgrade too. Require
   // evidence that the replacement started, failed and stopped its worker.
   const failedVersion=version=>{
    const stats=desktop.plugins.activity.get(counter)
    return stats?.version===version&&stats.errors===1&&!stats.running&&!stats.replies&&
     view()&&!$('.viewStat')&&workers.size===1&&desktop.plugins.views.length===1
   }
   await install('error','check',counter)
   await wait(()=>failedVersion('1.0.2'),'fault isolation')
   activate(home);activate(watch)
   await wait(()=>view()&&workers.size===1,'suspended crash loop')
   assert(desktop.plugins.views.length===1,'crashed view auto-activated')
   connection('plugins')
   const retry=()=>$('#pluginPane [data-pack="example.live-count"] [data-plugin=retry]')
   await wait(retry,'session diagnostics')
   assert($('.packFailure').textContent.includes('脚本运行失败')&&!workers.size,'wrong diagnostic')
   const summary=id=>document.querySelector('[data-pack="'+id+'"] .packActivity')?.textContent
   assert(summary(counter).includes('视图异常 1 次')&&summary(counter).includes('已释放')&&
    summary(official).includes('最慢消息'),'missing session diagnostics')
   retry().click()
   assert(!retry()&&desktop.plugins.views.length===2&&!workers.size,'retry must be lazy')
   closeTab(current.id);activate(watch)
   await wait(()=>view()&&desktop.plugins.views.length===1&&workers.size===1,'retry failure contained')
   report.steps.push('suspend','retry')
   await change('rollback',counter)
   await wait(()=>view()&&status()==='等待落笔','recover view')
   await install('large-reply','check',counter)
   await wait(()=>failedVersion('1.0.4'),'oversized worker reply')
   await change('rollback',counter)
   await wait(()=>view()&&status()==='等待落笔','recover after oversized reply')
   report.steps.push('reply-budget')
   await install('timeout','check',counter)
   await wait(()=>failedVersion('1.0.3'),'hung view isolation')
   await change('remove',counter)
   await wait(()=>view()&&workers.size===1,'removed worker')
   const grant=(await send({op:'activate',id:official,version:row(state,official).pack.version})).grant
   await change('disable',official)
   await rejected(()=>desktop.send('liveStop',null,{grant,session:1}),'revoked stop','未获准')
   await rejected(()=>desktop.send('liveFork',null,{grant,session:1}),'revoked copy','未获准')
   assert(!workers.size&&!view()&&$('#liveStage'),'disable did not return to viewer')
   report.steps.push('consent','timeout','revocation')
   await install('observer')
   await change('enable','example.observer')
   await wait(view,'read-only workspace')
   assert(!page.classList.contains('viewControls')&&!$('.liveReadonly').hidden&&
     $('.liveReadonly').textContent==='只读','community view hid host controls')
   await change('remove','example.observer')
   await install('badview')
   await change('enable','example.panel')
   await wait(()=>$('#toast').textContent.includes('返回内容无效')&&!workers.size,'malformed layout')
   assert(!view()&&$('#liveStage')&&!$('#side'),'partial workspace remained')
   await change('remove','example.panel')
   await change('enable',official)
   await wait(view,'re-enable')
   activate(home)
   assert(!workers.size,'background worker')
   await install('counter')
   await change('enable',counter)
  }else{
   await rejected(()=>preview('reused','check',counter),'substituted repair','内容已变化')
   await rejected(()=>send({op:'activate',id:counter,version:'1.0.0'}),'still damaged','损坏')
   await install('counter','check',counter)
   await change('remove',counter)
   live()
   await wait(()=>$('#toast').textContent.includes('损坏'),'detect tampering')
   assert(!view()&&$('#liveStage')&&!workers.size,'damaged view active')
   const repair=await send({op:'check',id:official})
   await change('install',official,{ticket:repair.ticket})
   activate(home);live()
   await wait(view,'repair from source')
   await change('remove',official)
   assert(!view()&&!workers.size&&current.live,'remove did not restore viewer')
   report.steps.push('repair','remove')
   activate(home)
   await browse()
   closeTab(current.id)
   await install('tool')
   await change('enable','atelier.stroke')
   const art=await desktop.create('工具试验',320,240,'透明')
   assert(await desktop.saveProject(art),'save before plugin handoff')
   const sketch='example.sketchbook'
   state=await change('enable',sketch)
   const command=state.active.find(p=>p.id===sketch).commands[0]
   assert(command==='检查明暗'&&!JSON.stringify(state.active).includes('缩小观察'),'eager command body')
   const resolve=desktop.plugins.commands()[0][1]
   const draft=$('#cmd')
   const filling=fillShortcut(art,resolve)
   draft.value='still typing'
   await filling
   assert(draft.value==='still typing','late template replaced user input')
   $('[data-act=commands]').click()
   $$('#pop [data-act^="use:"]').find(b=>b.textContent.includes(command)).click()
   await wait(()=>art.cmd?.startsWith('缩小观察'),'template text on demand')
   assert(!dirty(art)&&!workers.size,'template executed')
   await change('disable',sketch)
   await rejected(resolve,'stale template')
   report.steps.push('template laziness','draft protection','template revocation')
   const colors=()=>$('#colors [data-act=pluginColors]')
   await wait(colors,'palette button')
   colors().click()
   const swatch=$('#pop .pluginPalette [data-act="swatch:#ffd27a"]')
   assert(swatch&&!workers.size,'data-only swatches missing or launched a worker')
   swatch.click()
   assert(fg==='#ffd27a'&&$('#hex').value==='#FFD27A','foreground color')
   await install('colors')
   await change('enable','atelier.colors')
   colors().click()
   assert($$('#pop .pluginPalette').length===2,'independent palettes')
   await change('remove','atelier.colors')
   assert(!pop.matches(':popover-open')&&colors(),'stale palette after removal')
   report.steps.push('swatches')
   const print='example.print-size',audit='example.audit'
   const initial=art.index+1
   const chip=id=>document.querySelector('footer [data-view="'+id+'"]')?.textContent
   await install('print');await change('enable',print)
   await install('audit');await change('enable',audit)
   await wait(()=>chip(print)==='11.3 × 8.5 cm'&&chip(audit)==='320x240 #'+initial,'editor contributions')
   assert(workers.size===2,'unexpected editor worker')
   activate(home)
   assert(!workers.size,'background editor worker')
   activate(art)
   await wait(()=>chip(print)&&chip(audit),'editor remount')
   const {createViewWorker}=await import('./view-worker.js')
   const auditPack=(await send({op:'list'})).state.active.find(p=>p.id===audit)
   const readings=[]
   const passive=createViewWorker(auditPack,()=>{},value=>readings.push(value.text),m=>report.errors.push(m))
   const post=version=>passive.update({document:{width:320,height:240,ppi:72,layers:1,version,versions:101,dirty:false}})
   post(1)
   await wait(()=>readings.length===1,'passive status ready')
   for(let v=2;v<=101;v++)post(v)
   await wait(()=>readings.at(-1)==='320x240 #101','latest status after burst')
   assert(readings.length<=3,'view replayed stale document events')
   post(102)
   passive.dispose()
   assert(workers.size===2,'coalescing leaked a worker')
   report.steps.push('bounded passive updates')
   report.steps.push('editor isolation','editor co-existence')
   const panel='example.project-info',details=()=>$('.pluginPanels [data-view="example.project-info"]')
   await install('panel');await change('enable',panel)
   assert(!details()&&workers.size===2,'panel launched in color pane')
   run('props')
   await wait(details,'properties')
   assert(!details().open&&workers.size===2,'folded panel activated')
   details().querySelector('summary').click()
   const rendered=()=>workers.size===3&&details()?.querySelector('dd')?.textContent==='4 ∶ 3'
   await wait(rendered,'read-only properties')
   const owner=details(),originalWorkers=[...workers]
   renderColors()
   assert(details()===owner&&rendered()&&originalWorkers.every(w=>workers.has(w)),'properties refresh restarted view')
   run('side');await wait(()=>workers.size===2,'hidden sidebar released')
   run('side');await wait(rendered,'sidebar reopened')
   await install('badpanel');await change('enable','example.extra')
   await wait(()=>$('.pluginPanels [data-view="example.extra"] summary'),'second properties view')
   $('.pluginPanels [data-view="example.extra"] summary').click()
   await wait(()=>!$('.pluginPanels [data-view="example.extra"]')&&rendered(),'invalid panel isolation')
   await change('remove','example.extra')
   assert(details()===owner&&rendered(),'neighbour panel disturbed')
   details().querySelector('summary').click()
   await wait(()=>workers.size===2&&!details().querySelector('dd'),'collapsed view remained active')
   const counts=desktop.plugins.activity.get(panel)
   assert(counts.starts===2&&!counts.running&&counts.replies>=2&&!counts.errors,'wrong panel activity')
   await change('remove',panel)
   assert(!desktop.plugins.activity.has(panel),'removed plugin retained diagnostics')
   assert(!$('.pluginPanels')&&workers.size===2,'empty panel after removal')
   run('color')
   report.steps.push('lazy properties','sidebar hide','invalid panel','collapse')
   run('toolShelf')
   await wait(()=>$('#toolList [data-choice]'),'shelf')
   $('#toolFilters [data-tool=packs]').click()
   await wait(()=>$('#toolDetail h2')?.textContent==='试金石','read shared tool')
   assert($$('#toolList [data-choice]').length===1,'plugin tool filter')
   const share=$('#toolDetail [data-tool=shareTools]')
   share.closest('details').open=true
   share.click()
   await wait(()=>share.nextElementSibling.textContent.includes('tool:试金石:shared.'),'share pinned tool')
   share.closest('details').open=false
   report.steps.push('agent handoff')
   const width=$('#toolDetail [data-key=size]')
   assert(width.min==='3'&&width.max==='56'&&width.step==='1'&&width.getAttribute('aria-label')==='Width','number control')
   assert($('#toolDetail [data-key=tip]').options.length===2,'choice control')
   assert($('#toolDetail [data-key=highlight]').getAttribute('aria-label')==='Edge <i>','control title')
   const source=$('#toolDefinition')
   assert(!source.querySelector('pre').textContent,'formatted source without user request')
   source.open=true
   await wait(()=>source.querySelector('pre').textContent.includes('Edge <i>'),'inspect tool declaration')
   assert(!source.querySelector('pre i'),'interpreted tool source as markup')
   source.open=false
   width.value='57';width.dispatchEvent(new Event('input',{bubbles:true}))
   $('#toolDetail [data-tool=pen]').click()
   await wait(()=>$('#toolError')?.textContent,'out of range pen')
   assert(dialog.open&&!art.pen,'invalid pen left the shelf')
   width.value='16';width.dispatchEvent(new Event('input',{bubbles:true}))
   assert($('#toolDetail [data-range]').value==='16','slider did not follow width')
   $('#toolDetail [data-tool=pen]').click()
   await wait(()=>art.pen?.plugin==='atelier.stroke'&&!dialog.open,'use plugin pen without saving a copy')
   assert(art.pen.width===16&&art.pen.spec.controls.size.maximum===56,'lost tool input definition')
   $('.options [data-act=size]').click()
   assert($('#sizeSlider')?.min==='3'&&$('#sizeInput')?.max==='56','pen range lost in toolbar')
   setBrushSize(100);assert(brush===56,'shortcut exceeded plugin range')
   setBrushSize(1);assert(brush===3,'shortcut below plugin range')
   setBrushSize(16);closeMenu()
   for(const slot of ['editor.menu','editor.canvas']){
    if(slot==='editor.menu')run('menu',document.querySelector('header button'))
    else $('#art').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:143,clientY:221}))
    await wait(()=>$('#pop [data-act="toolShelf:packs"]'),slot+' entry')
    $('#pop [data-act="toolShelf:packs"]').click()
    await wait(()=>dialog.open&&$('#toolDetail h2')?.textContent==='试金石',slot+' opens tools')
    assert($$('#toolList [data-choice]').length===1&&!art.trial&&!selected().count,slot+' changed canvas')
    dialog.close()
    await new Promise(r=>setTimeout(r,0))
    report.steps.push(slot)
   }
   $('.options .pluginPicker').click()
   await wait(()=>$('#pop .pluginTool'),'plugin picker')
   $('#pop .pluginTool').click()
   await wait(()=>$('#toolDetail h2')?.textContent==='试金石','open from toolbar')
   assert($$('#toolList [data-choice]').length===1&&!art.trial,'picker bypassed preview')
   report.steps.push('toolbar')
   $('#toolSearch').value='试金石';$('#toolSearch').dispatchEvent(new Event('input',{bubbles:true}))
   await wait(()=>$('#toolDetail h2')?.textContent==='试金石','reopen tool')
   $('#toolDetail [data-tool=try]').click()
   await wait(()=>art.trial&&art.recipe?.spec&&!art.calculating,'plugin trial')
   run('applyTrial')
   await wait(()=>!art.panel&&!art.pending,'adopt')
   assert(selected().count===2,'recipe did not produce editable marks')
   const pointer={pointerId:9,pointerType:'mouse'}
   desktop.begin(pointer,art,selected(),'pen',30,40)
   desktop.move(pointer,gesture,270,140)
   await desktop.finish(gesture)
   await wait(()=>selected().count===4&&!art.pending,'freehand compound pen')
   await wait(()=>chip(audit)==='320x240 #'+(initial+2),'editor update')
   run('undo')
   await wait(()=>selected().count===2&&!art.pending,'undo plugin pen as one stroke')
   await wait(()=>chip(audit)==='320x240 #'+(initial+1),'editor undo')
   const printNode=$('footer [data-view="example.print-size"]')
   // The browser rejects functions during structured cloning. Trigger a real
   // synchronous send failure after activation, outside the start promise.
   const rejectedFrames=[],acceptedFrames=[]
   const invalid=createViewWorker(auditPack,()=>{},model=>acceptedFrames.push(model.text),m=>rejectedFrames.push(m))
   invalid.update({document:{width:320,height:240,ppi:72,layers:1,version:1,versions:1,dirty:false}})
   await wait(()=>acceptedFrames.length===1&&workers.size===3,'clone test worker')
   invalid.update({document:()=>{}})
   await wait(()=>rejectedFrames.length===1,'clone test rejection')
   assert(acceptedFrames.length===1&&workers.size===2&&chip(print),'clone failure affected other views')
   invalid.dispose()
   report.steps.push('worker send isolation')
   await change('remove',audit)
   await wait(()=>!chip(audit)&&chip(print)&&workers.size===1,'editor remove')
   assert(printNode.isConnected,'unrelated editor view restarted')
   await change('remove',print)
   assert(!chip(print)&&!workers.size,'editor unload')
   report.steps.push('plugin-pen','undo')
   await change('remove','atelier.stroke')
   await rejected(()=>desktop.send('shareTools',art,{id:'atelier.stroke',version:'1.0.0'}),'removed package handoff')
   assert(!art.pen&&!art.pens.length,'removed package left pen active')
   assert(!$('.options .pluginPicker'),'removed package left stale toolbar')
   assert(!desktop.plugins.activity.size,'retained activity')
   assert(!colors()&&!desktop.plugins.tools().length&&await desktop.saveProject(art),'save independent art')
   report.steps.push('tool','uninstall')
  }
  assert(!report.errors.length,'unexpected UI exception')
  report.ok=true
 }catch(e){
  Object.assign(report,{failure:String(e),stack:e.stack,tip:$('#toast')?.textContent,workers:workers.size})
  await desktop.send('capture',null,{name:'plugin-failure'}).catch(()=>{})
 }finally{report.uiMs=Math.round(performance.now()-began);window.__report=report}
})()
