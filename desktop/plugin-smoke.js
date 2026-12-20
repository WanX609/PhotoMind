// Only runs in a disposable profile selected by --self-test.
(async()=>{
 const report={ok:false,steps:[],errors:[]}
 const assert=(v,why)=>{if(!v)throw Error(why)}
 const sleep=ms=>new Promise(r=>setTimeout(r,ms))
 async function wait(fn,why,ms=11000){
  const start=performance.now()
  while(!fn()){
   if(performance.now()-start>ms)throw Error('timeout '+why+' '+($('#toast')?.textContent||''))
   await sleep(20)
  }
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
 const NativeWorker=window.Worker
 window.Worker=class extends NativeWorker{
  constructor(src,options){super(src,options);if(String(src).startsWith('data:'))workers.add(this)}
  terminate(){workers.delete(this);super.terminate()}
 }
 async function rejected(call,label,reason=''){
  let rejected=false
  try{await call()}catch(e){rejected=e.message.includes(reason)}
  assert(rejected,label+' was accepted')
 }
 async function change(op,id,extra={}){
  const data=await send({op,id,...extra})
  if(data.state)desktop.plugins.use(data.state.active,data.state.bindings)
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
 try{
  await wait(()=>desktop.enginePath()&&$('.tabs .pinned'),'startup')
  const home=current
  const status=()=>$('.viewStat')?.textContent
  const live=()=>liveUI.handle('liveNext')
  let state=(await send({op:'list'})).state
  assert(!loaded()&&!preferences()&&workers.size===0&&!JSON.stringify(state).includes('function render'),'eager script load')
  if(stage<4)assert(!row(state,'example.sketchbook').enabled,'old preference changed')
  const view=()=>page.classList.contains('extensionView')
  if(stage>=6){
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
    const {grant}=await send({op:'activate',id:shortcuts,version:info.version})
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
   for(const name of ['unknown','forbidden','tampered','duplicate','junk','legacy','oversize']){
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
   assert(workers.size===2,'worker count')
   state=await install('v2','check',counter)
   await wait(()=>view()&&status()==='新版计数 <b>','updated status')
   assert(!$('.viewStat b')&&row(state,counter).enabled,'unsafe markup')
   await change('rollback',counter)
   await wait(()=>view()&&status()==='等待落笔','rollback')
   for(let i=0;i<8;i++){activate(home);activate(watch)}
   await wait(()=>view()&&status()==='等待落笔','switch race')
   assert(workers.size===2,'leaked worker after switching')
   report.steps.push('update','rollback','switch')
   state=await install('higher','check',counter)
   assert(!row(state,counter).enabled,'broader access should require consent')
   await rejected(()=>change('enable',counter),'view conflict')
   await change('rollback',counter)
   await change('enable',counter)
   await wait(()=>view()&&status()==='等待落笔','permissions restored')
   await install('error','check',counter)
   await wait(()=>view()&&!$('.viewStat')&&workers.size===1,'fault isolation')
   await change('rollback',counter)
   await wait(()=>view()&&status()==='等待落笔','recover view')
   await install('timeout','check',counter)
   await wait(()=>view()&&!$('.viewStat')&&workers.size===1,'hung view isolation')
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
  }else{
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
   await install('tool')
   await change('enable','atelier.stroke')
   const art=await desktop.create('工具试验',320,240,'透明')
   run('toolShelf')
   await wait(()=>$('#toolList [data-choice]'),'shelf')
   $('#toolSearch').value='试金石';$('#toolSearch').dispatchEvent(new Event('input',{bubbles:true}))
   await wait(()=>$('#toolDetail h2')?.textContent==='试金石','read shared tool')
   $('#toolDetail [data-tool=try]').click()
   await wait(()=>art.trial&&art.recipe?.spec&&!art.calculating,'plugin trial')
   run('applyTrial')
   await wait(()=>!art.panel&&!art.pending,'adopt')
   assert(selected().count===2,'recipe did not produce editable marks')
   await change('remove','atelier.stroke')
   assert(!desktop.plugins.tools().length&&await desktop.saveProject(art),'save independent art')
   report.steps.push('tool','uninstall')
  }
  assert(!report.errors.length,'unexpected UI exception')
  report.ok=true
 }catch(e){
  Object.assign(report,{failure:String(e),stack:e.stack,tip:$('#toast')?.textContent,workers:workers.size})
  await desktop.send('capture',null,{name:'plugin-failure'}).catch(()=>{})
 }finally{window.__report=report}
})()
