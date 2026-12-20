// Exercise the real native scanner, thumbnail pipeline and WebView. No document commands.
(async()=>{
 const delay=ms=>new Promise(r=>setTimeout(r,ms))
 const frame=()=>new Promise(r=>requestAnimationFrame(r))
 const log={ok:false,longTasks:[]}
 const round=n=>Math.round(n*10)/10
 const wait=async (test,reason)=>{
  for(let i=0;i<350;i++){if(test())return;await delay(40)}
  throw Error(reason)
 }
 const measure=async()=>({...await desktop.send('measure'),nodes:$$('.projectEntry').length,
  images:$$('.sample img').filter(el=>el.naturalWidth).length})
 const quiet=async()=>{
  await frame();await frame()
  await wait(()=>!loadingCovers&&!pendingCovers.size,'cover queue did not settle')
  await frame();await frame()
 }
 async function sampleIdle(seconds=window.__galleryIdle){
  const samples=[await measure()]
  for(let i=0;i<seconds;i++){
   await delay(1000)
   samples.push(await measure())
  }
  if(samples.some(item=>item.worker!=null))throw Error('Browsing started the painting engine')
  return samples
 }
 async function scroll(region,reverse){
  const height=region.scrollHeight-region.clientHeight
  if(height<=0)throw Error('Not enough projects to scroll')
  const before=performance.now(),start=await frame(),times=[]
  const wakeMs=round(performance.now()-before)
  let last=start
  while(last-start<3500){
   const now=await frame()
   times.push(now-last);last=now
   region.scrollTop=height*Math.abs((reverse?1:0)-Math.min(1,(now-start)/3500))
  }
  times.push((await frame())-last)
  const settle=performance.now()
  await quiet()
  const sample=region.querySelector(reverse?'.projectEntry:first-child .sample':'.projectEntry:last-child .sample')
  if(!sample||sample.title!==desktop.recents()[reverse?0:log.count-1]?.path)throw Error('Incorrect gallery endpoint')
  if(desktop.recents()[reverse?0:log.count-1].cover)await wait(()=>sample.querySelector('img')?.naturalWidth,'visible cover not loaded')
  times.sort((a,b)=>a-b)
  return {frames:times.length,wakeMs,median:round(times[times.length>>1]),p95:round(times[Math.floor(times.length*.95)]),
   max:round(times.at(-1)),over25:times.filter(t=>t>25).length,over50:times.filter(t=>t>50).length,
   settleMs:round(performance.now()-settle),memory:await measure()}
 }
 try{
  const observer=new PerformanceObserver(entries=>{
   for(const t of entries.getEntries())log.longTasks.push([round(t.startTime),round(t.duration)])
  })
  observer.observe({type:'longtask',buffered:true})
  await wait(()=>desktop.recents().length,'no projects discovered')
  await quiet()
  log.home=await measure()
  log.homeIdle=await sampleIdle(Math.min(30,window.__galleryIdle))
  log.screen=[innerWidth,innerHeight,devicePixelRatio]
  log.count=desktop.recents().length
  list=false
  const before=performance.now()
  run('directory')
  const region=$('.projectScroll')
  await frame();await frame()
  log.firstPaintMs=round(performance.now()-before)
  await quiet()
  log.initialMs=round(performance.now()-before)
  log.startIdle=await sampleIdle()
  log.down=await scroll(region,false)
  log.back=await scroll(region,true)
  log.idle=await sampleIdle()
  observer.disconnect()
  log.ok=true
 }catch(e){log.error=e.stack||String(e)}
 window.__report=log
})()
