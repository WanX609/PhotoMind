// This file is embedded into the Windows host and runs only in --self-test.
(async()=>{
 const log={ok:false,errors:[],samples:[],steps:[]}
 const step=name=>log.steps.push(name)
 const assert=(ok,msg)=>{if(!ok)throw new Error(msg)}
 const delay=ms=>new Promise(r=>setTimeout(r,ms))
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 const wait=async(fn,msg,ms=16000)=>{
  const until=performance.now()+ms
  while(!fn()){
   if(performance.now()>until)throw Error(msg+' '+($('#toast')?.textContent||''))
   await delay(40)
  }
 }
 const act=name=>{
  const b=$('[data-act="'+name+'"]')
  assert(b&&!b.disabled,'missing or disabled: '+name)
  b.click()
 }
 const capture=async name=>{await delay(180);await desktop.send('capture',null,{name})}
 const measure=async name=>{log[name]=await desktop.send('measure')}
 const inspect=()=>Array.from($('#art').getContext('2d').getImageData(90,125,1,1).data)
 try{
  step("home")
  await wait(()=>$$('.sample img').length===4&&$$('.sample img').every(n=>n.naturalWidth),'home thumbs')
  await measure('home')
  log.viewport=[innerWidth,innerHeight,devicePixelRatio]
  log.initialAssets=performance.getEntriesByType('resource').map(r=>r.name.split('/').slice(-2).join('/'))
  assert(!log.initialAssets.some(s=>/replay|art.webp/.test(s))&&!log.home.worker,'non-lazy home')
  await capture('home')
  step("new")
  act('new');act('blank')
  $('#title').value='舟与海';$('#width').value=640;$('#height').value=400
  $('#base').value='白色'
  const t0=performance.now()
  act('create')
  await wait(()=>current.native,'new project')
  const p=current
  log.new_ms=Math.round(performance.now()-t0)
  assert(!dirty(p)&&p.w===640&&p.layers.length===2,'fresh project')
  const v=$('#viewport'),r=v.getBoundingClientRect()
  function event(kind,x,y){
   v.dispatchEvent(new PointerEvent(kind,{pointerId:1,pointerType:'mouse',bubbles:true,
    clientX:r.left+p.left+x*p.zoom,clientY:r.top+p.top+y*p.zoom,button:0}))
  }
  // Synthetic pointers cannot acquire OS capture. The browser handles real capture.
  const grab=v.setPointerCapture
  v.setPointerCapture=()=>{}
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
  step("extract a pen")
  act('library');await wait(()=>$('.savePen'),'capture ink')
  act('captureBrush');$('#techName').value='朱砂';act('writeBrush')
  await wait(()=>!dialog.open&&$('.recipeRow'),'saved brush')
  act('chooseRecipe:0');await wait(()=>$('.usePen'),'use as brush')
  act('takeBrush')
  assert(p.pen?.name==='朱砂'&&!p.panel,'pen was selected')
  v.setPointerCapture=()=>{}
  event('pointerdown',70,34);event('pointermove',320,70);event('pointerup',320,70)
  v.setPointerCapture=grab;await p.queue
  assert(p.layers.at(-1).count===7,'stroke from saved pen')
  act('undo');await p.queue
  act('tip')
  await wait(()=>$$('.brushMenu img').length===12&&$$('.brushMenu img').every(img=>img.naturalWidth===304),'native brush samples')
  assert($$('.brushMenu [aria-pressed="true"]').length===1&&$('.savedPen.active')?.textContent==='朱砂','current brush identity')
  await capture('brushes')
  act('brush:0')
  assert(!p.pen,'built-in brush')
  act('tip');act('pickSaved:0')
  assert(p.pen?.name==='朱砂','recent pen')
  act('tip');act('brush:0')
  step("native preview")
  act('paintPanel');$('#budget').value=240;act('tryTrial')
  await wait(()=>p.trial,'oil preview '+$('#techMessage').textContent)
  assert(p.layers.length===2,'preview committed unexpectedly')
  $('#techCompare input').click();assert(!p.showTrial&&inspect().join()==original.join(),'original')
  $('#techCompare input').click();assert(p.showTrial,'candidate')
  act('savePreset');$('#techName').value='海风';act('writeRecipe')
  await wait(()=>!dialog.open,'save recipe')
  act('cancelTrial');assert(!p.trial&&!p.panel,'cancel preview')
  act('library')
  await wait(()=>$$('.recipeRow').length===2,'library')
  $('#findRecipe').value='海风';$('#findRecipe').dispatchEvent(new Event('input',{bubbles:true}))
  await wait(()=>$$('.recipeRow').length===1&&$('.recipeRow').textContent.includes('海风'),'find saved recipe')
  act('chooseRecipe:0')
  await wait(()=>p.recipe,'recipe')
  act('tryTrial');await wait(()=>p.trial,'recipe preview')
  act('applyTrial')
  await wait(()=>!p.panel&&!p.pending,'adopt')
  assert(p.layers.length===3&&p.layers.at(-1).count>1,'editable output')
  log.autoMarks=p.layers.at(-1).count
  step("native save")
  act('save');await p.queue
  assert(p.path&&!dirty(p),'native save')
  log.path=p.path
  const revision=p.revision
  act('export');act('deliver:psd');await p.queue
  act('export');act('deliver:png');await p.queue
  act('handoff')
  assert($('#copyText').value.includes(p.revision)&&$('#config').value.includes('python.exe'),'handoff')
  act('dismiss')
  closeTab(p.id)
  await wait(()=>!current.native,'close')
  await desktop.open('open')
  assert(current.revision===revision,'native reopen')
  step("new project stroke replay")
  await desktop.play(current)
  await wait(()=>$('#replay[open]')&&+$('#seek').value>0,'replay')
  $('#toggleReplay').click()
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
  $('#endReplay').click()
  await wait(()=>!$('#replay'),'close replay')
  closeTab(current.id)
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
  step("done")
  assert(!log.errors.length,'runtime errors')
  log.ok=true
 }catch(e){
  log.failure=String(e);log.stack=e.stack;log.message=document.querySelector('#toast')?.textContent
  log.panel=document.querySelector('#techMessage')?.textContent
  try{await capture('failed')}catch{}
 }finally{window.__report=log}
})()
