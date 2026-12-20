// Only --self-test. Measure frame delivery separately from HWND and DOM work.
(async()=>{
 const log={ok:false,scenarios:{},errors:[]}
 const assert=(v,msg)=>{if(!v)throw Error(msg)}
 const delay=ms=>new Promise(r=>setTimeout(r,ms))
 const check=mode=>desktop.send('resizeCheck',null,{mode})
 const round=v=>Math.round(v*10)/10
 const p95=xs=>round(xs.sort((a,b)=>a-b)[Math.floor((xs.length-1)*.95)]||0)
 window.addEventListener('error',e=>log.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>log.errors.push(String(e.reason)))
 function checkCard(button){
  const rect=button.getBoundingClientRect(),image=button.querySelector('img').getBoundingClientRect()
  const label=button.querySelector('.detail').getBoundingClientRect()
  assert(rect.height>30&&button.contains(document.elementFromPoint(rect.left+12,rect.top+12)),'cover not clickable')
  assert(Math.abs(image.height-image.width*9/16)<1.1&&label.top>=image.bottom&&
   label.bottom<=rect.bottom+1&&label.right<=rect.right+1,'clipped gallery label or thumbnail')
 }
 // Hold the two requests at the bridge, then scroll past 200 real DOM rows.
 // A pending request for a discarded page must never delay the last rows.
 async function checkCoverQueue(){
  const scroll=$('.projectScroll'),send=desktop.send,requests=[],release=[]
  const wait=async ready=>{
   for(let i=0;!ready()&&i<100;i++)await delay(20)
   assert(ready(),'cover queue did not settle')
  }
  const rows=[...scroll.querySelectorAll('.sample')]
  rows.forEach((row,i)=>{row.title=String(i);row.dataset.cover=''})
  desktop.send=(cmd,project,body)=>{
   if(cmd!=='recentCover')return send(cmd,project,body)
   requests.push(+body.path)
   return new Promise(resolve=>release.push(resolve))
  }
  try{
   scroll.scrollTop=0
   loadCovers(scroll)
   await wait(()=>requests.length>=2&&pendingCovers.size>0)
   assert(requests.length===2,'unbounded thumbnail queue')
   scroll.scrollTop=scroll.scrollHeight
   await wait(()=>pendingCovers.has(rows.at(-1))&&![...pendingCovers].some(t=>+t.title<100))
   release.shift()()
   await wait(()=>requests.length===3)
   assert(requests[2]>100,'offscreen work delayed scrolling')
   log.covers={total:rows.length,requests}
  }finally{
   stopCovers()
   desktop.send=send
   for(const resolve of release)resolve()
  }
  await wait(()=>loadingCovers===0)
  assert(requests.length===3&&!pendingCovers.size,'late directory work')
 }
 async function measure(name,mode='drag'){
  await delay(320)
  const times=[],events=[],sizes=new Set()
  let frame=0
  function tick(){
   times.push(performance.now())
   frame=requestAnimationFrame(tick)
  }
  function resize(){events.push(performance.now());sizes.add(innerWidth)}
  window.addEventListener('resize',resize)
  frame=requestAnimationFrame(tick)
  let native
  try{native=await check(mode)}finally{
   cancelAnimationFrame(frame)
   window.removeEventListener('resize',resize)
  }
  const gaps=times.slice(1).map((t,i)=>t-times[i]), jumps=events.slice(1).map((t,i)=>t-events[i])
  const {transitions,...measurements}=native
  const latency=transitions.map(t=>{
   const change=events.find(e=>performance.timeOrigin+e>=t)
   return round(performance.timeOrigin+times.find(f=>f>=change)-t)
  })
  assert(latency.every(Number.isFinite),name+' missing transition')
  log.scenarios[name]={...measurements,latency,frames:times.length,p95: p95(gaps),max:round(Math.max(0,...gaps)),
   over33:gaps.filter(x=>x>33.5).length,events:events.length,eventP95:p95(jumps),widths:sizes.size}
  await delay(260)
  const frameSize=await check('frame')
  assert(frameSize.exact&&Math.abs(innerWidth*devicePixelRatio-frameSize.Width)<2&&
   Math.abs(innerHeight*devicePixelRatio-frameSize.Height)<2,name+' final size '+JSON.stringify(frameSize))
  assert(times.length>4&&sizes.size>1,name+' inactive test window')
  const v=$('#viewport')?.getBoundingClientRect(),art=$('#art')?.getBoundingClientRect()
  if(art)assert(Math.abs(art.x+art.width/2-v.x-v.width/2)<1&&
   Math.abs(art.y+art.height/2-v.y-v.height/2)<1&&art.width<=v.width&&art.height<=v.height,name+' canvas fit')
  assert($('.tab.here')?.getBoundingClientRect().width>0,name+' active tab')
 }
 try{
  for(let tries=0;!$('.tabs .pinned')&&tries<200;tries++)await delay(30)
  log.screen=await check('initial')
  assert((await check('frame')).background.toLowerCase()===palette()[1].toLowerCase(),'frame color mismatch')
  await measure('home')
  run('directory')
  list=false
  for(const n of [14,200]){
   while(opened.length<n){
    const i=opened.length,path=['headland','anemones','koi','summer'][i%4]
    opened.push({name:'工程 '+i,id:1000+i,w:2400,h:1600,cover:path+'/thumb.webp?test='+i})
   }
   renderGallery()
   await delay(200)
   assert(document.querySelectorAll('.sample img').length===n&&$('.sample img').naturalWidth,'missing covers')
   checkCard($('.sample'))
   await measure('grid'+n)
   if(n===14){
    await desktop.send('capture',null,{name:'resize-directory'})
    await measure('gridToggle','toggle')
   }
   const scroll=$('.projectScroll')
   scroll.scrollTop=scroll.scrollHeight
   await delay(140)
   const last=scroll.querySelector('.projectEntry:last-child .sample')
   checkCard(last)
   scroll.scrollTop=0
  }
  list=true
  renderGallery()
  await measure('list200')
  await checkCoverQueue()
  await check('compact')
  await delay(260)
  const height=$('.projectEntry .sample').getBoundingClientRect().height
  assert(Math.abs(height-(66/1.59+15))<=1,'compact row height '+height)
  const query=$('#projectQuery').getBoundingClientRect(),open=$('.directoryHead .primary').getBoundingClientRect()
  assert(query.width>75&&open.right<=innerWidth&&$('.directoryHead h1').getBoundingClientRect().height<42,'directory toolbar clipping')
  list=false;renderGallery(true)
  await delay(180)
  checkCard($('.projectEntry .sample'))
  if(innerHeight>=400)assert($('.sample .detail').getBoundingClientRect().bottom<=$('.projectScroll').getBoundingClientRect().bottom+1,
   'first project row not fully visible at minimum size')
  await desktop.send('capture',null,{name:'resize-compact'})
  await check('initial')
  opened.length=0
  await desktop.create('4K',3840,2160,'白色')
  const canvas=$('#art')
  await measure('canvas')
  await desktop.send('capture',null,{name:'resize-canvas'})
  await measure('canvasToggle','toggle')
  assert($('#art')===canvas&&sampleArt(canvas,1900,1000).join()==='255,255,255,255','canvas replaced or changed')
  log.ok=!log.errors.length
 }catch(e){log.error=String(e)+' '+e.stack}
 finally{window.__report=log}
})()
