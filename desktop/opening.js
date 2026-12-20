'use strict'

// Pending tabs deliberately have no layers, commands or writable path in the
// engine. Only the host can open a path. The gallery image is a placeholder.
function createOpeningTab(project,path,owner,options,{send,releaseFrame,retry,manual,rescue}){
 const tab={id:project.id,kind:'opening',path,returnTo:owner.id,
  name:options.title||path.split(/[\\/]/).pop().replace(/\.(impasto|photomind)$/i,'')}
 const prior=options.sleeping,index=tabs.indexOf(prior)
 // Ctrl+O, reopened tabs and restored sessions have no gallery on screen.
 // Prefer their saved-revision cover over any older PNG export.
 const cover=options.cover||[...document.querySelectorAll('.gallery .sample')].find(
  tile=>tile.title===path)?.querySelector('img')?.src
 // Freeze the previous visual before leaving the watcher. This canvas can
 // never be promoted to an editable frame, even on a cache hit.
 const live=options.preview
 let visual=live?surface(live.width,live.height,live):null
 let status=tr('正在打开'),ratio=null,error='',timer,wake,ended=false,received=false
 const started=performance.now()
 function refresh(){
  if(current!==tab||ended)return
  const stage=$('#openingStage')
  if(!stage)return
  if(visual&&visual.parentNode!==stage)stage.replaceChildren(visual)
  const note=$('#openingStatus')
  note.textContent=error||(visual instanceof HTMLImageElement?tr('缩略预览 ·'):'')+status+(typeof ratio==='number'?'  '+ratio+'%':'')
  const meter=$('#openingProgress')
  if(typeof ratio==='number')meter.value=ratio
  else meter.removeAttribute('value')
  meter.hidden=!!error
  $('#retryOpen').hidden=!error
  $('#cancelOpen').textContent=error?tr('关闭'):tr('取消')
  $('#openingBar').classList.toggle('failed',!!error)
 }
 function show(){
  page.className='openingPage'
  page.innerHTML=`<section id="openingStage" aria-label="${tr('工程预览')}"></section>`+
    `<div id="openingBar"><span id="openingStatus" role="status"></span><progress id="openingProgress" max="100" aria-label="${tr('打开进度')}"></progress>`+
    `<button id="retryOpen" hidden>${tr('重试')}</button><button id="cancelOpen" title="${tr('取消打开  Esc')}">${tr('取消')}</button></div>`
  $('#cancelOpen').onclick=cancel
  if(manual)$('#retryOpen').textContent=tr('重新选择…')
  $('#retryOpen').onclick=()=>{cancel();retry()}
  refresh()
 }
 function small(src){
  if(ended||!src||visual)return
  const image=new Image()
  image.alt=tr('工程缩略图');image.src=src;image.decoding='async'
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
  clearTimeout(project.protectTimer)
  if(!error)send('close',project,{failedOpen:rescue}).catch(e=>toast(e.message))
  done()
  const pos=tabs.indexOf(tab)
  if(pos<0)return
  removeTabAt(pos)
  if(current===tab)activate(tabs.find(p=>p.id===tab.returnTo&&!p.sleeping)||tabs.find(p=>!p.sleeping))
  else renderHead()
 }
 function fail(e){
  error=e.message||String(e)
  tab.unlisted=true
  refresh()
  if(current!==tab)toast(tr('无法打开「{0}」',tab.name))
 }
 async function load(){
  while(!ended){
   const reply=await send('openPoll',project,{previewReceived:received},null,()=>ended?false:null)
   if(ended){releaseFrame(reply.image);return}
   if(!reply.opening){
    if(reply.previewReady)reply.image=visual
    return reply
   }
   if(reply.image){releaseFrame(visual);visual=reply.image;received=true}
   status=({queued:tr('等待打开'),loading:tr('读取工程'),render:tr('准备画布')})[reply.phase]||tr('正在打开')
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
 if(!visual&&path)desktop.library.cover(path).then(data=>small(data?.thumb)).catch(()=>{})
 if(current===owner||!tabs.includes(owner))activate(tab)
 else renderHead()
 return {tab,load,fail,done}
}
