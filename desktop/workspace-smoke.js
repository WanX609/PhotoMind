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
   await wait(()=>dialog.open&&$('[data-act^="rescue:"]'),'recovery offer')
   assert(dialog.textContent.includes('重启恢复'),'title')
   await capture('recover-after-restart')
   $('[data-act^="rescue:"]').click()
   await wait(()=>current.native,'restored')
   assert(!current.path&&dirty(current)&&current.layers.at(-1).count===1,'recovery must be detached')
   assert(await desktop.saveProject(current)&&current.path.endsWith('重启恢复.photomind'),'save new copy')
   assert((await desktop.send('recoveryList')).length===0,'duplicate recovery')
   log.ok=!log.errors.length
   return
  }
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
  log.steps.push('saved')
  desktop.close(a,true);activate(home)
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
