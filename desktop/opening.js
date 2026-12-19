'use strict'

// Pending tabs deliberately have no layers, commands or writable path in the
// engine. Only the host can open a path. The gallery image is a placeholder.
function createOpeningTab(project,path,owner,options,{send,releaseFrame,open}){
 const tab={id:project.id,kind:'opening',path,returnTo:owner.id,
  name:options.title||path.split(/[\\/]/).pop().replace(/\.(impasto|photomind)$/i,'')}
 const prior=options.sleeping,index=tabs.indexOf(prior)
 const tile=[...document.querySelectorAll('.gallery .sample')].find(t=>t.title===path)
 const cover=tile?.querySelector('img')?.src
 let status='正在打开',ratio=null,visual,error='',timer,wake,ended=false
 const started=performance.now()
 function refresh(){
  if(current!==tab||ended)return
  const stage=$('#openingStage')
  if(!stage)return
  if(visual&&visual.parentNode!==stage)stage.replaceChildren(visual)
  const note=$('#openingStatus')
  note.textContent=error||(visual instanceof HTMLImageElement?'缩略预览 · ':'')+status+(typeof ratio==='number'?'  '+ratio+'%':'')
  const meter=$('#openingProgress')
  if(typeof ratio==='number')meter.value=ratio
  else meter.removeAttribute('value')
  meter.hidden=!!error
  $('#retryOpen').hidden=!error
  $('#cancelOpen').textContent=error?'关闭':'取消'
  $('#openingBar').classList.toggle('failed',!!error)
 }
 function show(){
  page.className='openingPage'
  page.innerHTML='<section id="openingStage" aria-label="工程预览"></section>'+
    '<div id="openingBar"><span id="openingStatus" role="status"></span><progress id="openingProgress" max="100" aria-label="打开进度"></progress>'+
    '<button id="retryOpen" hidden>重试</button><button id="cancelOpen" title="取消打开  Esc">取消</button></div>'
  $('#cancelOpen').onclick=cancel
  $('#retryOpen').onclick=()=>{
   cancel()
   open('recentOpen',{path},{path,brief:options.brief})
  }
  refresh()
 }
 function small(src){
  if(ended||!src||visual)return
  const image=new Image()
  image.alt='工程缩略图';image.src=src;image.decoding='async'
  visual=image
  refresh()
 }
 function done(keep){
  ended=true
  clearTimeout(timer)
  wake?.()
  if(visual!==keep)releaseFrame(visual)
  visual=null
 }
 function cancel(){
  if(ended)return
  project.closed=true
  if(!error)send('close',project).catch(e=>toast(e.message))
  done()
  const pos=tabs.indexOf(tab)
  if(pos<0)return
  tabs.splice(pos,1)
  if(current===tab)activate(tabs.find(p=>p.id===tab.returnTo&&!p.sleeping)||tabs[0])
  else renderHead()
 }
 function fail(e){
  error=e.message||String(e)
  refresh()
  if(current!==tab)toast('无法打开「'+tab.name+'」')
 }
 async function load(){
  while(!ended){
   const reply=await send('openPoll',project,{previewReceived:visual instanceof HTMLCanvasElement},null,()=>ended?false:null)
   if(ended){releaseFrame(reply.image);return}
   if(!reply.opening){
    if(reply.previewReady)reply.image=visual
    return reply
   }
   if(reply.image)visual=reply.image
   status=({queued:'等待打开',loading:'读取工程',render:'准备画布'})[reply.phase]||'正在打开'
   ratio=reply.percent
   refresh()
   await new Promise(resolve=>{
    wake=resolve
    timer=setTimeout(resolve,current!==tab?250:performance.now()-started<550?36:96)
   })
  }
 }
 tab.openingView={show,cancel}
 if(index>=0)tabs.splice(index,1,tab)
 else tabs.push(tab)
 small(cover)
 if(!cover)send('recentCover',null,{path}).then(data=>small(data?.thumb)).catch(()=>{})
 if(current===owner||!tabs.includes(owner))activate(tab)
 else renderHead()
 return {tab,load,fail,done}
}
