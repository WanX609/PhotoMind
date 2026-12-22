// Only run on the isolated, locally copied projects from check_performance.py.
(async()=>{
 const log={ok:false,projects:[],errors:[]}
 const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms))
 const assert=(condition,why)=>{if(!condition)throw Error(why)}
 const now=()=>performance.now()
 const ms=t=>+(now()-t).toFixed(1)
 const paint=()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
 const wait=async(cond,why,timeout=46000)=>{
  const t=now()
  while(!cond()){if(ms(t)>timeout)throw Error('timeout '+why+' '+$('#openingStatus')?.textContent);await delay(6)}
 }
 // The slider moves when a frame is requested. Measure only completed frames.
 // Keep a fixed number of samples, even on drawings that took hours.
 async function playThrough(record){
  const output=$('#replay output'),end=record.count
  // Benchmark rendering without counting the artist's intentional pauses.
  if($('#toggleReplay').title.startsWith('暂停'))$('#toggleReplay').click()
  change('#rate','auto')
  change('#seek',0,'input')
  await wait(()=>shown('original',0),'uniform replay start')
  assert($('#rate').value==='auto'&&end>1,'expected uniform replay')
  const baseline=await desktop.send('measure')
  const result=record.through={frames:0,over100:0,maxGap:0,quarters:[]}
  let first,last,previous=0,reversed=false
  function sample(){
   const step=+output.dataset.step
   if(!step||step===previous)return
   const t=now()
   if(!previous){first=last=t;result.first=step}
   if(step<previous)reversed=true
   const gap=t-last
   if(gap>result.maxGap){result.maxGap=gap;result.slowest=[previous,step]}
   if(gap>100)result.over100++
   while(result.quarters.length<4&&(step-1)*4>=(end-1)*(result.quarters.length+1))
    result.quarters.push([step,+(t-first).toFixed(1)])
   result.frames++;last=t;previous=step
  }
  const observer=new MutationObserver(sample)
  observer.observe(output,{attributes:true,attributeFilter:['data-step']})
  try{
   $('#toggleReplay').click()
   sample()
   const deadline=now()+window.__playThrough*1000
   while(previous!==end){
    assert(output.isConnected&&now()<deadline,'play-through timed out at '+previous)
    await delay(100)
   }
  }finally{observer.disconnect()}
  const final=await desktop.send('measure')
  result.transfers=final.replayTransfers-baseline.replayTransfers
  result.pixelBytes=final.replayBytes-baseline.replayBytes
  result.ms=+(last-first).toFixed(1)
  result.maxGap=+result.maxGap.toFixed(1)
  assert(!reversed&&result.first===1&&$('#toggleReplay').title.startsWith('播放'),'replay order or completion')
  // Compare to independent timing metadata after the player has stopped.
  const {elapsedUs}=await desktop.send('timeline',current)
  if(elapsedUs){
   result.expected=elapsedUs/1000
   const error=Math.max(...result.quarters.map(([step,t])=>Math.abs(t-(step-1)/(end-1)*result.expected)))
   assert(error<1000,'uneven replay, deviation '+Math.round(error)+' ms')
  }
 }
 const change=(sel,v,type='change')=>{
  const el=$(sel);el.value=v
  assert(el.value===String(v),'value '+sel+' '+v)
  el.dispatchEvent(new Event(type,{bubbles:true}))
 }
 const clickTab=id=>head.querySelector('[data-tab="'+id+'"] span').click()
 const shown=(track,step)=>$('#replay output')?.dataset.step===String(step)&&$('#replay output').dataset.track===track
 const seek=async(f,track='original')=>{
  const i=Math.round(+$('#seek').max*f),t=now()
  change('#seek',i,'input')
  await wait(()=>shown(track,i),'frame '+i)
  const received=ms(t)
  await paint()
  return [received,ms(t)]
 }
 // Take the real caption path, including WebMessageReceived. Only a resize
 // followed by an animation frame counts. Never time a simulated paint loop.
 async function switchDuringPlayback(record,count){
  const button=$('[data-frame="maximize"]'),output=$('#replay output'),play=$('#toggleReplay')
  if(play.title.startsWith('暂停'))play.click()
  change('#rate','auto')
  await seek(0)
  const original=[innerWidth,innerHeight]
  record.switches=[]
  play.click()
  await wait(()=>+output.dataset.step>0,'start playback')
  let previous=+output.dataset.step
  for(let i=0;i<count;i++){
   await delay(180+(i*43)%151)
   assert(previous<record.count,'use a longer recording or fewer switches')
   const box=button.getBoundingClientRect()
   assert(!button.closest('[inert]')&&button.contains(document.elementFromPoint(
    box.x+box.width/2,box.y+box.height/2)),'caption blocked by player')
   window.__captionSample=null
   const width=innerWidth,height=innerHeight,start=now()
   const latency=await new Promise((resolve,reject)=>{
    const timeout=setTimeout(()=>reject(Error('no frame after maximize/restore')),4000)
    addEventListener('resize',()=>requestAnimationFrame(()=>{
     clearTimeout(timeout)
     resolve(ms(start))
    }),{once:true})
    button.click()
   })
   const step=+output.dataset.step
   assert(output.isConnected&&step>=previous&&step<=record.count,'replay jumped backwards')
   assert(width!==innerWidth||height!==innerHeight,'window did not change size')
   previous=step
   // Collect the native timing only after measuring the first resized
   // frame. Do not query process counters in the playback loop.
   await wait(()=>window.__captionSample,'playback caption sample',4000)
   const frame=await desktop.send('resizeCheck',null,{mode:'frame'})
   assert(frame.exact&&frame.caption?.window&&Math.abs(innerWidth*devicePixelRatio-frame.Width)<2&&
    Math.abs(innerHeight*devicePixelRatio-frame.Height)<2,'replay viewport or caption mismatch')
   record.switches.push({latency,step,...window.__captionSample,...frame.caption})
  }
  if(play.title.startsWith('暂停'))play.click()
  assert(previous>record.switches[0].step,'replay made no progress while switching')
  assert(original[0]===innerWidth&&original[1]===innerHeight,'window was not restored')
 }
 const handover=async(p,record)=>{
  const layer=p.layers.find(l=>l.visible&&l.alpha&&!l.locked&&!l.group&&!l.adjustment&&!l.clip&&l.count)
  if(!layer)return
  const initial=p.index,count=layer.count,origin=p.revision,steps=[]
  const originalPixels=await identity(p.frame)
  const other=await desktop.open('new',{width:400,height:240},{title:'Temporary'})
  const otherStart=other.index,otherVersion=other.revision
  clickTab(p.id)
  assert(current===p&&!dirty(p),'lost opened document after warm switch')
  for(let i=0;i<6;i++){
   if(i===3){
    // Clicking a tab alone may only change the view. A real stroke on the
    // second canvas also transfers ownership in the desktop worker.
    clickTab(other.id)
    await desktop.edit(other,other.layers.find(l=>!l.locked),'stroke','Test',{
     path:[[30,50],[86,70]],color:'#ad5525',size:20,brush:'wet_oil',seed:21})
    assert(current===other&&other.revision!==otherVersion,'second canvas was not edited')
    clickTab(p.id)
   }
   const x=Math.round(p.w*.075)+i*7,t=now()
   const l=p.layers.find(n=>n.ref===layer.ref)
   const reply=await desktop.edit(p,l,'stroke','补笔',{
    path:[[x,Math.round(p.h*7/120)],[x+35,Math.round(p.h*2/15)]],
    color:'#f0ab83',size:10,brush:'wet_oil',seed:i+55})
   assert(reply&&p.layers.find(n=>n.ref===layer.ref)?.count===count+i+1,'mark after switch')
   steps.push(ms(t))
  }
  await desktop.play(p)
  await wait(()=>+$('#seek')?.max>=record.count+6,'edited timeline')
  const times=[]
  for(let i=5;i>0;i--)times.push(await seek(1-i/(+$('#seek').max)))
  $('#endReplay').click()
  await wait(()=>!$('#replay'),'end edited replay')
  const edited=await identity(p.frame),head=p.revision
  clickTab(other.id)
  await desktop.jump(other,otherStart)
  assert(current===other&&other.revision===otherVersion,'undo affected the wrong canvas')
  clickTab(p.id)
  const resume=now()
  await desktop.jump(p,null,-1)
  const resumeUndo=ms(resume)
  assert(p.index===initial+5&&p.revision!==head,'undo after switching canvases')
  await desktop.jump(p,null,1)
  assert(p.revision===head&&await identity(p.frame)===edited,'redo changed canvas pixels')
  const back=now()
  await desktop.jump(p,initial)
  assert(p.revision===origin&&!dirty(p),'replay or undo changed original')
  record.handover={layer:p.layers.findIndex(n=>n.ref===layer.ref),count,steps,times,resumeUndo,undo:ms(back)}
  assert(await identity(p.frame)===originalPixels,'restoring the original changed canvas pixels')
  closeTab(other.id)
 }
 // Resizing for a thumbnail can use different interpolation paths after a
 // tab switch. Compare every RGBA byte and keep readback outside timed spans.
 const identity=async(c=$('#replay canvas'))=>{
  const w=c.width,h=c.height
  const rgba=c.getContext('2d').getImageData(0,0,w,h).data
  const hash=await crypto.subtle.digest('SHA-256',rgba)
  return w+'x'+h+':'+new Uint8Array(hash).join('.')
 }
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 try{
  await wait(()=>desktop.enginePath()&&desktop.recents().some(r=>r.title==='test-0'),'gallery')
  const home=current,rows=desktop.recents().filter(r=>/^test-\d+$/.test(r.title)).sort((a,b)=>a.title.localeCompare(b.title))
  assert(rows.length,'no projects')
  await paint()
  log.initial=await desktop.send('measure')
  for(const row of rows){
   const record={file:row.title}
   log.projects.push(record)
   const open=()=>desktop.open('recentOpen',{path:row.path},{path:row.path})
   const abort=open()
   assert(current.openingView,'no loading tab')
   const hold=current
   await delay(50)
   $('#cancelOpen').click()
   await abort
   assert(!tabs.includes(hold)&&current===home&&!dirty(home),'cancel left a tab')
   const t=now()
   const load=open(),slot=current
   await paint()
   record.shell=ms(t)
   if(row.cover){
    await wait(()=>$('#openingStage img')?.naturalWidth||$('#openingStage canvas')||current.native,'preview')
    await paint()
    record.cover=ms(t)
   }
   if(current.openingView){
    const before=now()
    clickTab(home.id)
    await paint()
    assert(current===home&&!page.inert,'tab locked during open')
    record.switchDuringOpen=ms(before)
    clickTab(slot.id)
    if(row===rows[0])await desktop.send('capture',null,{name:'opening-preview'})
   }
   const p=await load
   assert(current===p&&p?.native&&$('#art')&&p.history.length>1,'incomplete project '+$('#openingStatus')?.textContent)
   await paint()
   record.open=ms(t)
   record.size=[p.w,p.h]
   record.afterOpen=await desktop.send('measure')
   let start=now()
   await desktop.play(p)
   await wait(()=>$('#replay[open]')&&$('#seek').max>0,'timeline')
   record.timeline=ms(start)
   record.count=+$('#seek').max
   if(window.__testTransitions)await switchDuringPlayback(record,window.__testTransitions)
   if(window.__playThrough)await playThrough(record)
   record.seeks=[]
   for(const f of [0,.1,.6,.9,.3,.55,.551,.552,.553,1])record.seeks.push(await seek(f))
   const finalFrame=await identity()
   const endCanvas=$('#replay canvas')
   const composed=surface(endCanvas.width,endCanvas.height,p.frame)
   assert(surface(60,40,composed).toDataURL()===surface(60,40,endCanvas).toDataURL(),'last frame differs from open canvas')
   start=now()
   for(const f of [.85,.3,.2,.62,.68,.31,.54])change('#seek',Math.round(f*record.count),'input')
   const finish=+$('#seek').value
   await wait(()=>shown('original',finish),'coalesced seek')
   await paint()
   record.drag=ms(start)
   const before=await identity()
   const cacheable=endCanvas.width*endCanvas.height<=2e6
   assert(before!==finalFrame,'scrub did not change pixels')
   for(const r of ['30','120','auto']){
    change('#rate',r)
    assert(+$('#seek').value===finish,'rate reset timeline')
   }
   start=now()
   clickTab(home.id)
   assert(current===home&&!page.inert,'blocked by player')
   clickTab(p.id)
   await wait(()=>shown('original',finish),'position on tab return')
   await paint()
   record.roundTrip=ms(start)
   if(cacheable)assert($('#replay canvas')===endCanvas,'allocated a new surface for a parked frame')
   assert($('#rate').value==='auto'&&await identity()===before,'lost pixels on return')
   start=now()
   change('#track','edits')
   await seek(.6,'edits')
   record.history=ms(start)
   clickTab(home.id);clickTab(p.id)
   await wait(()=>shown('edits',Math.round(+$('#seek').max*.6)),'lost history position')
   start=now()
   change('#track','original')
   await wait(()=>shown('original',finish),'lost stroke position')
   await paint()
   record.backToStrokes=ms(start)
   $('#toggleReplay').click()
   await wait(()=>+$('#replay output').dataset.step>finish,'auto playback',6000)
   await delay(630)
   $('#toggleReplay').click()
   record.played=+$('#replay output').dataset.step-finish
   if(window.__perf){
    await seek(.23)
    $('#toggleReplay').click()
    start=now()
    for(const r of ['120','15','auto']){
     change('#rate',r)
     await delay(45)
    }
    const pos=$('#seek').value
    clickTab(home.id)
    clickTab(p.id)
    await wait(()=>shown('original',+pos),'tab during running playback')
    assert($('#rate').value==='auto'&&$('#toggleReplay').title.startsWith('播放'),'rate or pause after switch')
    record.rateSwitch=ms(start)
    $('#toggleReplay').click()
    await delay(15)
    record.playingDrag=await seek(.43)
   }
   $('#endReplay').click()
   await wait(()=>!$('#replay')&&!page.inert,'release')
   assert(!dirty(p),'replay changed project')
   const info=await desktop.send('support',null,{action:'info'})
   record.cacheMiB=Math.round(info.bytes/1048576)
   closeTab(p.id)
   await wait(()=>isSession(current),'close project')
   start=now()
   const reopen=open()
   await wait(()=>$('#openingStage canvas')||current.native,'warm preview')
   await paint()
   record.warmPreview=ms(start)
   const warm=await reopen
   await paint()
   record.warmOpen=ms(start)
   assert(warm?.revision===p.revision&&warm?.native&&current===warm,'wrong version reopened')
   await desktop.play(warm)
   record.warmSeek=await seek(.54)
   assert(await identity()===before,'disk cache changed displayed pixels')
   $('#endReplay').click()
   await wait(()=>!$('#replay'),'release warm')
   record.afterReplay=await desktop.send('measure')
   if(window.__perf)await handover(warm,record)
   closeTab(warm.id)
  }
  await delay(2500)
  log.end=await desktop.send('measure')
  assert(!log.errors.length,'script errors')
  log.ok=true
 }catch(e){log.error=String(e);log.stack=e.stack}
 finally{window.__report=log}
})()
