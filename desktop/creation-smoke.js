(async()=>{
 const log={ok:false,steps:[],errors:[]},delay=ms=>new Promise(r=>setTimeout(r,ms))
 const assert=(test,text)=>{if(!test)throw Error(text)}
 const wait=async (fn,what,ms=85000)=>{
  const end=performance.now()+ms
  while(!fn()){if(performance.now()>end)throw Error('Timed out · '+what);await delay(60)}
 }
 const click=name=>{
  const el=$('[data-act="'+name+'"]')
  assert(el&&!el.disabled,'missing '+name);el.click()
 }
 const type=(sel,text)=>{const el=$(sel);el.value=text;el.dispatchEvent(new Event('input'));submit()}
 const capture=async name=>{await delay(100);await desktop.send('capture',null,{name})}
 const getColor=()=>[...$('#art').getContext('2d').getImageData(22,40,1,1).data]
 const started=async p=>{
  await wait(()=>p.runState?.steer||p.lastRun,'activate')
  assert(p.running,'startup failed '+JSON.stringify(p.lastRun))
 }
 const snapshot=p=>({running:p.running,revision:p.revision,live:p.liveSerial,state:p.runState,result:p.lastRun})
 const frame=async p=>{
  await wait(()=>p.liveSerial||!p.running,'live frame')
  assert(p.liveSerial&&p.running,'no live frame '+JSON.stringify(snapshot(p)))
  await delay(140)
 }
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 try{
  await wait(()=>desktop.canLaunch('Codex')&&$('#prompt'),'installed Codex',11000)
  provider='Codex';method='cli';syncAgentControls()
  save('model.Claude Code','')
  save('model.Codex','')
  save('models.Codex','[]')
  click('modelMenu');click('modelFetch')
  await wait(()=>$('.modelRows [data-model="gpt-5.4-mini"]'),'model list',6000)
  $('.modelRows [data-model="gpt-5.4-mini"]').click()
  assert(agentModel('Codex')==='gpt-5.4-mini','model was not selected')
  const agent=name=>{click('provider');click('agent:'+agents.indexOf(name))}
  for(const name of ['Cursor','DeepSeek Harness']){
   agent(name)
   assert($('.agentChoice').innerText.includes(name)&&!$('.modelPick'),'manual client should have no model control')
  }
  agent('Claude Code')
  assert(!agentModel('Claude Code')&&$('.agentChoice').innerText.includes('Claude Code'),'model must belong to the selected client')
  if(desktop.canLaunch('Claude Code')){
   click('modelMenu');$('.modelRows [data-model="sonnet"]').click()
   assert(agentModel('Claude Code')==='sonnet','Claude alias')
  }
  agent('Codex')
  assert(agentModel('Codex')==='gpt-5.4-mini'&&$('.modelPick').innerText.includes('Fixture Mini'),'restore per-client selection')
  save('model.Claude Code','')
  log.steps.push('local setup')
  type('#prompt','创建 108 × 84 透明画布，命名为海报')
  await wait(()=>current.native&&current.name==='海报','blank canvas',10000)
  assert($('.agentbox [data-act=provider]').innerText.includes('Codex')&&$('.modelPick').innerText.includes('Fixture Mini'),'visible selection')
  assert(!current.cmd&&!dialog.open&&current.layers.length===1,'local request triggered a model')
  desktop.close(current,true)
  const editSample='打开海岬灯塔，在海面上加一艘帆船。'
  type('#prompt',editSample)
  await wait(()=>dialog.open&&$('#taskText'),'sample instructions',16000)
  assert(current.sample===0&&$('#taskText').value===editSample&&!current.path,'lost sample request')
  click('dismiss')
  desktop.close(current,true)
  log.steps.push('confirm')
  const prompt='请新建 384 × 256 的工程，命名为「水面」，请画一片海，海面有黑色的礁石。'
  type('#prompt',prompt)
  await wait(()=>dialog.open&&$('#taskText'),'confirmation',5000)
  const p=current
  assert(!p.path&&!p.running&&p.w===384&&p.h===256,'unexpected pre-confirm save')
  assert($('#taskText').value===prompt&&getColor()[0]===255,'lost instruction or wrong background')
  assert(!$('#taskPreview').checked&&!$('#taskGuide').checked,'unexpected blank canvas attachment')
  await capture('creation-confirm')
  const base=p.revision
  click('agentStart')
  await started(p)
  log.path=p.path
  assert(p.path.endsWith('水面.photomind')&&p.revision===base,'project save')
  assert((await desktop.send('projectFolder',p)).endsWith('\\Codex\\水面'),'current project folder')
  assert((await desktop.send('projectFolder'))+'\\Codex\\水面\\水面.photomind'===p.path,'library folder')
  assert(desktop.inFlight(),'closing guard')
  log.steps.push('steer')
  type('#cmd','再加一笔亮色。')
  await wait(()=>!p.cmd,'steer request',6000)
  await frame(p)
  await wait(()=>getColor()[0]===30||!p.running,'blue preview',7000)
  log.preview=getColor()
  assert(log.preview[0]===30&&p.revision===base,'preview must not change original')
  assert($('.agentbox').scrollWidth<=$('.agentbox').clientWidth+1,'command overflow')
  log.steps.push('compare')
  click('agentCompare')
  assert(getColor()[0]===255&&p.revision===base,'show source without changing history')
  $('#viewport').dispatchEvent(new KeyboardEvent('keydown',{key:'\\',bubbles:true,cancelable:true}))
  assert(!p.showOriginal&&getColor()[0]===30,'return to live preview')
  log.steps.push('switch')
  activate(tabs[0]);assert(isSession(current),'switch out')
  activate(p);assert(p.running&&$('.stopTask')&&!$('.stopTask').hidden,'switch back')
  await capture('creation-live')
  await wait(()=>!p.running,'commit')
  log.first=snapshot(p)
  assert(p.revision!==base&&p.layers.at(-1).name==='Light'&&!dirty(p),'saved edit')
  assert(p.frame&&!p.liveFrame&&getColor()[0]===30,'drop preview and retain pixels')
  assert(!desktop.inFlight(),'process finished')
  click('taskInfo')
  assert($('#agentReport').textContent.includes('完成本地测试'),'assistant report')
  click('dismiss')
  const path=p.path
  const before=p.revision
  desktop.close(p)
  assert(isSession(current),'return home')
  const next=await desktop.open('recentOpen',{path},{path})
  assert(next.revision===before,'reopen')
  log.steps.push('shared technique')
  click('toolShelf')
  await wait(()=>$('#toolDetail h2')?.textContent==='SeaLight','Agent technique',7000)
  assert($('#toolList').textContent.includes('本工程的 Agent'),'show origin')
  assert($('#toolDetail [data-path]')?.dataset.key==='track','parameter binding')
  $('#toolFilters [data-tool=packs]').click()
  await wait(()=>$('#toolList [data-package]'),'local data packs')
  $('#toolList [data-package]').click()
  await wait(()=>$('#toolDetail h2')?.textContent==='SeaLight','read one pack without installing it')
  $('#toolCall').open=true
  await wait(()=>$('#toolCall pre')?.textContent.includes('artist.light.pmpack'),'SDK call preview')
  const example=JSON.parse($('#toolCall pre').textContent)
  assert(example.op==='use'&&example.revision&&example.params.track[0][0]===90,'inspect package gesture')
  assert(Object.keys(example.params).length===1,'unchanged defaults in copied call')
  await capture('creation-tools')
  $('#toolDetail [data-tool=derive]').click()
  assert($('#toolScope').value==='agent','derive tool scope')
  $('#toolScope').value='workspace'
  $('#toolName').value='SeaLightCopy'
  $('#toolDetail [data-tool=save]').click()
  await wait(()=>$('#toolDetail h2')?.textContent==='SeaLightCopy','save to personal tools',7000)
  const slider=$('#toolDetail [data-range]')
  $('#toolCall').open=true
  await wait(()=>$('#toolCall pre')?.textContent,'inspect saved call')
  slider.value='24';slider.dispatchEvent(new Event('input',{bubbles:true}))
  assert($('#toolDetail [data-key=width]').value==='24','copy lost constraints')
  const tuned=JSON.parse($('#toolCall pre').textContent)
  assert(tuned.params.width===24&&!tuned.pack&&tuned.name==='SeaLightCopy','wrong tuned call')
  $('#toolDetail [data-tool=handoff]').click()
  assert($('#toolScope').value==='agent','handoff must target just this agent workspace')
  $('#toolName').value='CloudLight'
  $('#toolDetail [data-tool=save]').click()
  await wait(()=>$('#toolDetail h2')?.textContent==='CloudLight','handoff back to agent',7000)
  click('dismiss')
  assert(next.revision===before,'tool library edited painting')
  log.steps.push('resume')
  next.rect=[10,24,144,88]
  type('#cmd','继续修改第二版，在选区里补一朵云。')
  await wait(()=>dialog.open&&$('#taskText'),'resume dialog',6500)
  assert($('#freshThread')&&!$('#freshThread').checked,'prior conversation')
  assert($('#taskPreview').checked&&!$('#taskGuide').checked,'selection preview')
  await capture('creation-resume')
  click('agentStart')
  await started(next)
  assert(next.resumed,'missing thread')
  await frame(next)
  click('agentCompare')
  log.steps.push('interrupt')
  click('agentStop')
  await wait(()=>!next.running,'interrupt',19000)
  log.second=snapshot(next)
  assert(next.lastRun.title==='已停止'&&next.revision!==before,'interrupted checkpoint')
  assert(next.layers.at(-1).name==='Cloud'&&!dirty(next)&&!next.showOriginal&&!next.liveFrame,'saved interrupted paint')
  const revision=next.revision
  log.steps.push('no-op')
  type('#cmd','观察即可，不需要修改。')
  await wait(()=>dialog.open&&$('#freshThread')&&$('#taskText').value.includes('观察即可'),'new thread',6000)
  $('#freshThread').click()
  $('#taskPreview').checked=false
  click('agentStart')
  await wait(()=>next.running||next.lastRun?.title==='未能开始','start new',6500)
  await wait(()=>!next.running,'finish new')
  log.last=snapshot(next)
  assert(!next.resumed&&next.revision===revision&&next.lastRun.title==='没有新版本','false success')
  click('export');click('deliver:bundle');await next.queue;await next.exportTask
  log.delivery=$('.deliveryPath')?.textContent
  assert(log.delivery,'delivery')
  await capture('creation-delivery')
  click('dismiss')
  log.steps.push('concurrent save')
  await desktop.send('signal',next,{phase:'ready'})
  type('#cmd','给浪尖加一点白。')
  await wait(()=>dialog.open&&$('#taskText')?.value.includes('浪尖'),'conflict dialog',6000)
  click('agentStart')
  await started(next)
  await wait(()=>!next.running&&!next.checking&&next.layers.at(-1).name==='External','external save')
  assert(next.lastRun.recovery&&next.lastRun.title==='未写回工程','missing recovery')
  log.recovery=await desktop.send('agentRecovery',next)
  desktop.close(next)
  const reopened=await desktop.open('recentOpen',{path},{path})
  const info=await desktop.send('agentInfo',reopened)
  assert(info.recovery&&info.resume,'lost recovery or conversation on reopen')
  log.steps.push('done')
  assert(!log.errors.length,'uncaught errors')
  log.ok=true
 }catch(e){
  log.reason=String(e);log.stack=e.stack;log.current=snapshot(current)
  log.toast=$('#toast')?.textContent
  await capture('creation-failed').catch(()=>{})
 }finally{save('model.Codex','');save('models.Codex','[]');window.__report=log}
})()
