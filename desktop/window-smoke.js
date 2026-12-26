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
 // Drive the same title-bar button as a user. Keep the same artwork in
 // view even when the number of columns changes part-way down a long shelf.
 async function checkAnchor(list,edge='middle'){
  const scroll=$('.projectScroll')
  const first=()=>Array.from(scroll.querySelectorAll('.projectEntry')).find(node=>
   node.getBoundingClientRect().bottom>scroll.getBoundingClientRect().top+2)
  const anchor=edge==='end'?scroll.querySelector('[data-row="4999"]'):first(),id=anchor.dataset.row
  const top=anchor.getBoundingClientRect().top-scroll.getBoundingClientRect().top
  const button=$('[data-frame="maximize"]')
  const initialTitle=button.title
  const initial=innerWidth,height=innerHeight
  const elapsed=[],samples=[]
  for(const full of [true,false,true,false]){
   window.__captionSample=null
   const before=performance.now()
   button.click()
   const clickMs=round(performance.now()-before)
   while((innerWidth>initial)!==full||(button.title!==initialTitle)!==full){
    assert(performance.now()-before<4000,'caption button did not change window state')
    await new Promise(requestAnimationFrame)
   }
   const latencyMs=round(performance.now()-before)
   elapsed.push(latencyMs)
   await new Promise(requestAnimationFrame)
   const {frame}=await desktop.send('measure')
   assert(frame.maximized===full,'title and native state differ')
   const view=window.__captionSample
   assert(frame.caption?.window&&view&&view.frameMs>=Math.max(view.ackMs,view.resizedMs),'missing caption sample')
   samples.push({started:Math.round(performance.timeOrigin+before),latencyMs,clickMs,
    ...view,...frame.caption})
   if(full)assert(frame.top===frame.left,'tab strip extends outside work area')
   else assert(initial===innerWidth&&height===innerHeight,'client area changed on restore')
   const card=scroll.querySelector('[data-row="'+id+'"]')
   const area=scroll.getBoundingClientRect(),rect=card?.getBoundingClientRect()
   assert(rect&&rect.top<area.bottom&&rect.bottom>area.top,'lost project on resize '+id)
   if(edge==='end')assert(Math.abs(scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop)<2,'lost end of list')
   if(!full)assert(Math.abs(rect.top-area.top-top)<2,'scroll drift on restore '+id)
  }
  log.buttons??={}
  log.captionTimings??={}
  const key=(list?'list-':'grid-')+edge
  log.buttons[key]=elapsed
  log.captionTimings[key]=samples
 }
 // Hold the two requests at the bridge, then jump across 200 virtual rows.
 // A pending request for a discarded page must never delay the last rows.
 async function checkCoverQueue(){
  const scroll=$('.projectScroll'),send=desktop.send,requests=[],release=[]
  const wait=async ready=>{
   for(let i=0;!ready()&&i<100;i++)await delay(20)
   assert(ready(),'cover queue did not settle')
  }
  const rows=[...scroll.querySelectorAll('.sample')]
  const markRows=()=>{
   scroll.querySelectorAll('.sample').forEach(row=>{
    row.title=row.parentNode.dataset.row
    row.dataset.cover=''
   })
   loadCovers(scroll)
  }
  desktop.send=(cmd,project,body)=>{
   if(cmd!=='recentCover')return send(cmd,project,body)
   requests.push(+body.path)
   return new Promise(resolve=>release.push(resolve))
  }
  try{
   scroll.scrollTop=0
   markRows()
   await wait(()=>requests.length>=2&&pendingCovers.size>0)
   assert(requests.length===2,'unbounded thumbnail queue')
   scroll.scrollTop=scroll.scrollHeight
   await wait(()=>scroll.querySelector('[data-row="199"]'))
   markRows()
   await wait(()=>[...pendingCovers].some(t=>t.title==='199')&&![...pendingCovers].some(t=>+t.title<100))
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
  const cache=desktop.library,path='shared.photomind',resolvers=[]
  desktop.send=(cmd,...args)=>cmd==='recentCover'?new Promise(resolve=>resolvers.push(resolve)):send(cmd,...args)
  try{
   const home=cache.cover(path),directory=cache.cover(path.toUpperCase())
   assert(resolvers.length===1,'two views started duplicate cover work')
   cache.forgetExport(path)
   const updated=cache.cover(path)
   cache.forgetExport('unrelated.photomind')
   assert(resolvers.length===2,'new revision skipped after invalidation')
   const jpeg=surface(2,2).toDataURL('image/jpeg').split(',')[1]
   resolvers[1]({jpeg,size:[2,2]})
   const fresh=await updated
   resolvers[0]({jpeg,size:[3,3]})
   assert(!await home&&!await directory&&fresh.size[0]===2,'stale cover won the race')
   assert(await cache.cover(path)===fresh&&resolvers.length===2,'second visit decoded PNG')
   const preview=new Image()
   preview.src=fresh.thumb;await preview.decode()
   assert(preview.naturalWidth===2,'compressed thumbnail did not decode')
  }finally{
   cache.forgetExport(path)
   desktop.send=send
  }
 }
 async function minimize(){
  const input=$('#prompt'),events=[]
  input.focus()
  const observe=()=>events.push(document.visibilityState)
  document.addEventListener('visibilitychange',observe)
  try{
   await check('minimize')
   for(let i=0;i<60&&events.length<2;i++)await delay(25)
   log.visibility=events
   assert(!document.hidden&&events.join(',')==='hidden,visible','visibility on restore '+events)
   assert(document.activeElement===input,'lost prompt on restore')
  }finally{document.removeEventListener('visibilitychange',observe)}
 }
 // Exercise the actual caption button and the landing page's container queries.
 // Keep PNG encoding out of the frame timing benchmarks.
 async function homePixels(){
  const box=$('.promptBox'),button=$('[data-frame="maximize"]')
  const initial=innerWidth,height=innerHeight,title=button.title
  const markers=[]
  function mark(parent,color,position){
   const dot=document.createElement('i')
   dot.style.cssText='pointer-events:none;z-index:2147483647;width:14px;height:14px;background:#'+color+';'+position
   parent.append(dot);markers.push(dot)
  }
  const previous=box.style.position
  box.style.position='relative'
  mark(document.body,'e42971','position:fixed;left:9px;top:9px')
  mark(document.body,'12ce73','position:fixed;right:9px;top:9px')
  mark(document.body,'284de9','position:fixed;left:9px;bottom:9px')
  mark(document.body,'ffae12','position:fixed;right:9px;bottom:9px')
  mark(box,'8b36da','position:absolute;left:calc(50% - 7px);top:calc(50% - 7px)')
  log.pixels=[]
  const elapsed=[],samples=[]
  try{
   await check('beginPixels')
   for(let i=0;i<=log.screen.samples;i++){
    const full=i%2===1,start=performance.now()
    if(i){window.__captionSample=null;button.click()}
    while((innerWidth>initial)!==full||(button.title!==title)!==full){
     assert(performance.now()-start<4000,'home transition '+i)
     await new Promise(requestAnimationFrame)
    }
    const latencyMs=round(performance.now()-start)
    await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))
    const frame=await check('frame'),rect=box.getBoundingClientRect()
    if(i){
     const view=window.__captionSample
     assert(view&&frame.caption?.window,'missing home caption timing')
     elapsed.push(latencyMs)
     samples.push({latencyMs,...view,...frame.caption})
    }
    assert(frame.exact&&Math.abs(innerWidth*devicePixelRatio-frame.Width)<2&&
      Math.abs(innerHeight*devicePixelRatio-frame.Height)<2,'home viewport '+JSON.stringify(frame))
    assert(full||innerWidth===initial&&innerHeight===height,'restore drift')
    assert(Math.abs(rect.left+rect.width/2-innerWidth/2)<3&&rect.left>=0&&rect.right<=innerWidth,'home clipped')
    const center=Math.round((rect.top+rect.height/2)*devicePixelRatio)
    const pixels=await desktop.send('resizeCheck',null,{mode:'pixels',center})
    log.pixels.push({...pixels,full,width:innerWidth,height:innerHeight,dpr:devicePixelRatio,
      font:getComputedStyle($('.landing')).fontSize})
   }
  }finally{
   markers.forEach(m=>m.remove());box.style.position=previous
   await check('endPixels')
  }
  log.buttons={home:elapsed}
  log.captionTimings={home:samples}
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
  const latency=transitions.map(({started},i)=>{
   const end=transitions[i+1]?.started??Infinity
   const change=events.find(e=>performance.timeOrigin+e>=started&&performance.timeOrigin+e<end)
   const next=times.find(f=>f>=change&&performance.timeOrigin+f<end)
   return round(performance.timeOrigin+next-started)
  })
  assert(latency.every(Number.isFinite),name+' missing transition')
  log.scenarios[name]={...measurements,transitions,latency,frames:times.length,p95: p95(gaps),max:round(Math.max(0,...gaps)),
   over33:gaps.filter(x=>x>33.5).length,events:events.length,eventP95:p95(jumps),widths:sizes.size}
  await delay(260)
  const frameSize=await check('frame')
  assert(frameSize.exact&&Math.abs(innerWidth*devicePixelRatio-frameSize.Width)<2&&
   Math.abs(innerHeight*devicePixelRatio-frameSize.Height)<2,name+' final size '+JSON.stringify(frameSize))
  assert(times.length>4&&sizes.size>1,name+' inactive test window '+JSON.stringify({
   screen:log.screen,frames:times.length,widths:sizes.size,frameSize}))
  const v=$('#viewport')?.getBoundingClientRect(),art=$('#art')?.getBoundingClientRect()
  if(art)assert(Math.abs(art.x+art.width/2-v.x-v.width/2)<1&&
   Math.abs(art.y+art.height/2-v.y-v.height/2)<1&&art.width<=v.width&&art.height<=v.height,name+' canvas fit')
  assert($('.tab.here')?.getBoundingClientRect().width>0,name+' active tab')
 }
 try{
  for(let tries=0;!$('.tabs .tab')&&tries<200;tries++)await delay(30)
  log.screen=await check('initial')
  assert((await check('frame')).background.toLowerCase()===palette()[1].toLowerCase(),'frame color mismatch')
  await measure('home')
  await measure('homeToggle','toggle')
  await measure('systemMenu','system')
  await minimize()
  await homePixels()
  run('directory')
  list=false
  for(const n of [14,200]){
   while(opened.length<n){
    const i=opened.length,path=['headland','anemones','koi','summer'][i%4]
    opened.push({name:'工程 '+i,id:1000+i,w:2400,h:1600,cover:path+'/thumb.webp?test='+i})
   }
   renderGallery()
   await delay(200)
   const count=$$('.sample img').length
   assert(count>0&&count<=n&&count<150&&$('.sample img').naturalWidth,'missing or unbounded covers')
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
   assert(+last.parentElement.dataset.row===n-1,'wrong last row')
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
  // Metadata only. No documents or preview files are created for this benchmark.
  const original=desktop.send
  const simulated=Array.from({length:5000},(_,i)=>({name:'模拟工程 '+i,path:'虚拟/'+i+'.photomind',time:1000000000000-i}))
  let packet
  desktop.send=(cmd,...args)=>cmd==='recent'?Promise.resolve(packet):original(cmd,...args)
  log.large=[]
  try{
   for(const layout of [false,true]){
    list=layout
    packet={items:simulated,stamp:'mock'}
    const t=performance.now()
    await desktop.refreshRecents()
    const region=$('.projectScroll')
    assert(region.scrollHeight>region.clientHeight*10,'missing virtual height')
    const initial=performance.now()-t
    const costs=[]
    for(let i=0;i<20;i++){
     const start=performance.now()
     packet={updates:[{...simulated[i],time:1100000000000+i}],stamp:'mock'+i}
     await desktop.refreshRecents()
     assert($('.sample').title===simulated[i].path,'delta did not reorder')
     const mounted=$$('.projectEntry').length
     assert(mounted>0&&mounted<150,'unbounded cards')
     assert($('.projectScroll').scrollHeight>0,'layout')
     costs.push(performance.now()-start)
     await delay(18)
    }
    const scroll=$('.projectScroll')
    const jump=async y=>{
     scroll.scrollTop=y
     await delay(110)
     assert(scroll.querySelectorAll('.sample').length<150,'scroll grew DOM')
    }
    await jump(scroll.scrollHeight)
    assert(scroll.querySelector('[data-row="4999"] .sample')?.title===simulated.at(-1).path,'last entry')
    await checkAnchor(layout,'end')
    await jump(scroll.scrollHeight/2)
    assert(scroll.querySelector('[data-row="2500"]'),'middle entry')
    await checkAnchor(layout)
    await jump(0)
    assert(scroll.querySelector('[data-row="0"]'),'first entry')
    await checkAnchor(layout,'start')
    const query=$('#projectQuery')
    query.value='模拟工程 4999'
    query.dispatchEvent(new Event('input'))
    assert($$('.projectEntry').length===1&&$('.sample').title===simulated.at(-1).path,'offscreen search')
    query.value=''
    query.dispatchEvent(new Event('input'))
    costs.sort((a,b)=>a-b)
    log.large.push({layout:list?'list':'grid',total:simulated.length,mounted:$$('.projectEntry').length,
     initialMs:round(initial),updateP95Ms:p95(costs),updateMedianMs:round(costs[10])})
   }
  }finally{desktop.send=original;list=false;await desktop.refreshRecents()}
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
