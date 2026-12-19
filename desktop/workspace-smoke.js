// Local, isolated fixtures only. Never reads the artist's workspace or calls a model.
(async()=>{
 const log={ok:false,steps:[],errors:[]}
 const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms))
 const assert=(v,why)=>{if(!v)throw Error(why)}
 const wait=async(fn,why,ms=15000)=>{
  const t=performance.now()
  while(!await fn()){if(performance.now()-t>ms)throw Error('timeout '+why);await delay(45)}
 }
 const act=action=>{
  const b=$('[data-act="'+action+'"]')
  assert(b&&!b.disabled,'disabled '+action)
  b.click()
 }
 const capture=async name=>{await delay(130);await desktop.send('capture',null,{name})}
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 try{
  await wait(()=>desktop.enginePath()&&$('.tabs .pinned'),'home')
  const home=current
  if(window.__resumeTest){
   log.steps.push('restart')
   assert(desktop.plugins.collaboration&&desktop.plugins.commands().length===2,'plugin persistence after restart')
   await wait(()=>dialog.open&&$('[data-act^="rescue:"]'),'recovery offer')
   assert(dialog.textContent.includes('重启恢复'),'title')
   await capture('recover-after-restart')
   $('[data-act^="rescue:"]').click()
   await wait(()=>current.native,'restored')
   assert(!current.path&&dirty(current)&&current.layers.at(-1).count===1,'recovery must be detached')
   assert(await desktop.saveProject(current)&&current.path.endsWith('重启恢复.photomind'),'save new copy')
   assert((await desktop.send('recoveryList')).length===0,'duplicate recovery')
   const items=(await desktop.send('recent')).items
   assert(items.some(i=>i.name==='星星'&&i.pinned)&&items.every(i=>i.name!=='重新定位'),'pin and removal after restart')
   log.ok=!log.errors.length
   return
  }
  log.steps.push('plugins')
  assert(!desktop.plugins.collaboration,'collaboration must be opt-in')
  connection('plugins')
  const pluginButton=op=>$('#pluginPane [data-plugin="'+op+'"]:not([disabled])')
  const press=async op=>{
   await wait(()=>pluginButton(op),'missing plugin '+op)
   pluginButton(op).click()
  }
  await press('official');await press('install')
  await wait(()=>pluginButton('enable'),'enable install')
  assert(!desktop.plugins.collaboration,'install silently enabled')
  await press('enable')
  await wait(()=>desktop.plugins.collaboration,'enable plugin')
  await press('disable')
  await wait(()=>!desktop.plugins.collaboration,'disable plugin')
  await press('ask');await press('remove')
  await wait(()=>pluginButton('official'),'removed')
  const signal=phase=>desktop.send('signal',null,{phase:'plugin-'+phase})
  const plugin=(op,extra)=>desktop.send('plugins',null,{op,...extra})
  for(const fixture of ['code','bad']){
   await signal(fixture)
   let rejected=false
   try{await plugin('file')}catch{rejected=true}
   assert(rejected,'untrusted '+fixture)
  }
  await signal('v1')
  await press('file');await press('install');await press('enable')
  await wait(()=>desktop.plugins.commands().length===2,'new commands')
  await signal('v2')
  await press('check');await press('install')
  await wait(()=>pluginButton('rollback'),'updated')
  assert(desktop.plugins.commands().length===2,'update lost enabled state')
  await press('rollback')
  await wait(()=>pluginButton('check')&&!pluginButton('rollback'),'rolled back')
  await press('official');await press('install');await press('enable')
  await wait(()=>desktop.plugins.collaboration,'official enabled')
  await capture('plugins')
  activate(home);blank()
  assert($('#canvasPreset').textContent.includes('宽幅写生'),'plugin presets missing')
  dialog.close()
  log.steps.push('recovery')
  const a=await desktop.create('星星',320,240,'白色')
  await desktop.edit(a,selected(),'stroke','暖光',{path:[[10,15],[70,90]],size:10,color:'red'})
  const b=await desktop.create('风',320,240,'白色')
  await desktop.edit(b,selected(),'stroke','微风',{path:[[60,35],[70,95]],size:11,color:'blue'})
  await wait(()=>a.backup?.time&&b.backup?.time,'automatic backup')
  assert(!a.path&&!b.path&&dirty(a)&&dirty(b),'automatic backup must not mark original saved')
  assert(!desktop.protection.askQuit()&&$('#quitList').children.length===2,'exit protection')
  await capture('quit-many')
  act('dismiss')
  assert(!dialog.open&&dirty(a)&&dirty(b),'cancelled quit')
  await desktop.saveProject(a)
  assert(!dirty(a)&&!(await desktop.send('recoveryState',a)).time,'normal save clears backup')
  closeTab(b.id)
  assert(dialog.open,'close dirty tab')
  act('discard:'+b.id)
  assert(!tabs.includes(b)&&tabs.includes(a),'discard one')
  activate(a)
  assert(desktop.protection.askQuit(),'clean quit blocked')
  log.steps.push('export')
  act('export');act('imageOptions')
  $('#outputW').value='160';$('#outputW').dispatchEvent(new Event('input'))
  assert(+$('#outputH').value===120,'scale')
  await capture('image-options')
  act('customExport');await a.queue;await a.exportTask
  const getHistory=()=>desktop.send('receipt',a,{action:'list'})
  let out=await getHistory()
  assert(out.length===1&&a.w===320&&a.h===240&&!dirty(a),'scaled export')
  for(const key of ['open','folder','copy']){
   const path=await desktop.send('receipt',a,{id:out[0].id,action:key})
   assert(path===out[0].output||key==='folder'&&out[0].output.startsWith(path),'output action '+key)
  }
  act('export');act('quickExport');await a.queue;await a.exportTask
  out=await getHistory()
  assert(out.length===2&&out[0].output!==out[1].output,'no overwrite')
  act('export');act('exportHistory');await wait(()=>$$('#historyOutputs section').length===2,'history')
  act('dismiss')
  log.steps.push('saved')
  desktop.close(a,true);activate(home)
  log.steps.push('library')
  activate(tabs.find(t=>t.kind==='directory'))
  const entry=name=>$$('.projectEntry').find(card=>card.querySelector('.detail .cut').textContent===name)
  await wait(()=>entry('星星'),'saved item')
  entry('星星').querySelector('.entryMenu').click()
  act('manage:copy')
  await wait(()=>entry('星星 副本'),'independent copy')
  entry('星星').querySelector('.entryMenu').click()
  act('manage:pin')
  await wait(()=>entry('星星').querySelector('svg'),'pin')
  assert(entry('星星')===$('.projectEntry'),'pinned entry order')
  entry('星星 副本').querySelector('.entryMenu').click()
  act('manage:rename')
  $('#projectName').value='移走测试'
  act('manageConfirm:rename')
  await wait(()=>entry('移走测试'),'renamed file')
  await desktop.send('signal',null,{phase:'disconnect'})
  desktop.refreshRecents()
  await wait(()=>entry('移走测试')?.classList.contains('missing'),'external move')
  entry('移走测试').querySelector('.sample').click()
  await wait(()=>entry('重新定位')&&!entry('移走测试'),'relink')
  act('batch')
  $('#allFiles').click()
  assert($$('.batchFiles input:checked').length===2,'select all')
  act('batchStart')
  await wait(()=>$$('#batchResult [data-receipt="copy"]').length===2,'batch export')
  act('dismiss')
  const when=entry('重新定位').querySelector('.sample').title
  entry('重新定位').querySelector('.entryMenu').click()
  act('manage:remove');act('manageConfirm:remove')
  await wait(()=>!entry('重新定位'),'removed but kept on disk')
  assert((await desktop.send('recent')).items.every(row=>row.path!==when),'rescan restored suppressed item')
  activate(home)
  const interrupted=await desktop.create('重启恢复',160,120,'透明')
  await desktop.edit(interrupted,selected(),'stroke','雨',{path:[[11,12],[60,75]],size:7,color:'navy'})
  await wait(()=>interrupted.backup?.time,'checkpoint before simulated exit')
  assert(!log.errors.length,'runtime errors')
  log.ok=true
 }catch(e){
  Object.assign(log,{failure:String(e),stack:e.stack,tip:$('#toast')?.textContent})
  try{await capture('workspace-error')}catch{}
 }finally{window.__report=log}
})()
