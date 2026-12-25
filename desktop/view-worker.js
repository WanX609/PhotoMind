export const activationTimeout=3500
const responseTimeout=1500

// WebView2 serializes the message once. Reject non-data values it would
// silently drop (notably functions) without cloning or encoding a second
// copy of the layer list. Optional fields in live events can be undefined.
function checkState(value,depth=0){
 if(value==null||typeof value==='string'||typeof value==='boolean'||Number.isFinite(value))return
 if(typeof value!=='object'||depth>=32||typeof value.toJSON==='function')throw Error()
 if(Array.isArray(value)){
  for(const item of value)checkState(item,depth+1)
 }else{
  if(Object.prototype.toString.call(value)!=='[object Object]')throw Error()
  for(const key in value)if(Object.hasOwn(value,key))checkState(value[key],depth+1)
 }
}

// The native host runs process views. Only a compatibility activation
// supplies worker source. Neither script receives the grant or host paths.
export function createViewWorker(pack,ready,render,failed){
 const {id,version}=pack
 const send=desktop.plugins.command
 const activity=desktop.plugins.activity
 let stats,requested,runtime,source
 // A text label does not need a message per stroke. Give each passive
 // view its own pacing and back off if it is slow. Interactive replies
 // (shortcuts and live handoff) keep their existing event semantics.
 const label=pack.view.endsWith('.status'),panel=pack.view==='editor.panel'
 const interval=label?64:panel?100:0
 const maxLength=label?1024:panel?8192:196608
 let sentAt=0,notBefore=0
 let transport,grant,closed=false,timeout,wake,standby,queued,serial=0,pending=false
 const activation=new AbortController()
 let remaining=activationTimeout,started=0
 function pauseClock(){
  if(timeout==null)return
  clearTimeout(timeout)
  timeout=null
  remaining-=performance.now()-started
 }
 function runClock(){
  if(timeout!=null||document.hidden||closed)return
  started=performance.now()
  timeout=setTimeout(()=>{
   if(document.hidden){visibility();return}
   fail(tr('响应超时'))
  },Math.max(0,remaining))
 }
 function stop(){
  const current=transport
  transport=null
  if(runtime==='process')current?.abort()
  else current?.terminate()
 }
 function retireHidden(){
  standby=null
  if(closed||!document.hidden||!pending||!transport)return
  // A response timer paused on minimize must not leave a stuck render
  // running indefinitely. Preserve the grant and the unspent visible time.
  stop()
  if(runtime==='process')send({op:'suspend',id,grant}).catch(()=>{})
  queued??=pending
  pending=false
 }
 function visibility(){
  if(document.hidden){
   pauseClock()
   // A process also has a wall-clock deadline in the host. Withdraw
   // pending work now so a minimized window cannot outlive that deadline.
   if(runtime==='process')retireHidden()
   else if(transport&&pending&&standby==null){
    standby=setTimeout(retireHidden,serial===1?activationTimeout:responseTimeout)
   }
   return
  }
  clearTimeout(standby)
  standby=null
  if(!stats){
   stats=activity.get(id)??{version,starts:0,running:0,replies:0,merged:0,errors:0,peak:0}
   activity.set(id,stats)
   stats.starts++
   stats.running++
   requested=performance.now()
   start().catch(e=>fail(e.message))
   return
  }
  if(!runtime||pending)runClock()
  resume()
 }
 const onExit=e=>{if(e.detail===grant)fail(tr('脚本运行失败'))}
 const release=()=>{if(grant)send({op:'release',id,grant}).catch(()=>{})}
 function dispose(){
  if(closed)return
  closed=true
  if(stats)stats.running--
  clearTimeout(timeout)
  clearTimeout(wake)
  clearTimeout(standby)
  document.removeEventListener('visibilitychange',visibility)
  document.removeEventListener('pm-view-exit',onExit)
  activation.abort()
  stop()
  release()
  grant=queued=pending=source=null
 }
 function fail(error){
  if(closed)return
  stats.errors++
  dispose()
  desktop.plugins.failed(pack,error)
  failed(error)
 }
 // At most one event in flight, plus the newest state. A slow view
 // never queues old frames or holds up the live stream.
 function resume(){
  if(closed||!queued||!runtime||pending||wake||document.hidden)return
  const wait=notBefore-performance.now()
  if(wait>1){
   wake=setTimeout(()=>{wake=0;resume()},Math.ceil(wait))
   return
  }
  pending=queued;queued=null
  // A resumed request may have changed input but keeps its deadline.
  if(transport)remaining=responseTimeout
  if(remaining<=0){fail(tr('响应超时'));return}
  runClock()
  // Start code only with visible input and a running response deadline.
  if(!transport){
   try{transport=runtime==='process'?new AbortController():launch(source)}
   catch{fail(tr('脚本运行失败'));return}
  }
  sentAt=performance.now()
  try{
   const state={...pending,locale:uiLanguage.locale},current=transport
   serial++
   if(runtime==='worker'){current.postMessage({serial,state});return}
   checkState(state)
   send({op:'render',id,grant,serial,state,locale:navigator.language},current.signal).then(
    packet=>{if(current===transport)receive(packet)},
    ()=>{if(current===transport)fail(tr('脚本运行失败'))})
  }catch{fail(tr('消息无效'))}
 }
 function update(state){
  if(closed)return
  if(queued&&stats)stats.merged++
  queued=state
  resume()
 }
 document.addEventListener('visibilitychange',visibility)
 async function start(){
  runClock()
  const response=await send({op:'activate',id,version},activation.signal)
  grant=response.grant
  if(closed){release();return}
  // The host may need to read settings before the view can accept input.
  // Cancelling the view also cancels that read. Don't start an unused worker.
  await ready(grant,activation.signal)
  if(closed)return
  // Count activation, setup and the first render together, but not the interval
  // when a view has no input yet or the document is hidden.
  pauseClock()
  if(remaining<=0){fail(tr('响应超时'));return}
  if(response.runtime==='process'){
   runtime='process'
   document.addEventListener('pm-view-exit',onExit)
  }
  else if((response.runtime===undefined||response.runtime==='worker')&&typeof response.worker==='string'){
   runtime='worker'
   source=response.worker
  }else{fail(tr('消息无效'));return}
  resume()
 }
 function launch(script){
  const code=`"use strict";
    if(self.origin!=="null"||self.chrome?.webview)throw Error("Isolation unavailable")
    self.onmessage=({data})=>{
      const result=render(data.state)
      const message=JSON.stringify({serial:data.serial,result})
      if(message.length>${maxLength})throw Error("View response too large")
      self.postMessage(message)
    }
    ${script}\n`
  const current=new Worker('data:text/javascript;charset=utf-8,'+encodeURIComponent(code),{name:id})
  current.onerror=event=>{event.preventDefault();if(transport===current)fail(tr('脚本运行失败'))}
  current.onmessageerror=()=>{if(transport===current)fail(tr('消息无效'))}
  current.onmessage=({data})=>{if(transport===current)receive(data)}
  return current
 }
 function receive(packet){
  if(standby!=null){clearTimeout(standby);standby=null}
  pauseClock()
  if(remaining<=0){fail(tr('响应超时'));return}
  try{
   // Native replies are already size-limited and decoded at the bridge.
   if(runtime==='worker'){
    if(typeof packet!=='string'||packet.length>maxLength)throw Error()
    packet=JSON.parse(packet)
   }
   if(!pending||packet.serial!==serial||!packet.result||typeof packet.result!=='object'||Array.isArray(packet.result))throw Error()
   const sent=pending,now=performance.now()
   pending=false
   render(packet.result,grant,sent)
   if(requested!=null){stats.first=Math.round(now-requested);requested=null}
   stats.replies++
   stats.peak=Math.max(stats.peak,Math.round(now-sentAt))
   if(interval)notBefore=sentAt+Math.max(interval,Math.min(1000,(now-sentAt)*4))
   resume()
  }catch{fail(tr('返回内容无效'))}
 }
 visibility()
 return {update,dispose}
}

// Reconcile only the visible page. Keep a neighbouring worker's state and
// grant when a different package is added, repaired, upgraded or removed.
export function visibleViews(mount){
 const running=new Map()
 function sync(packs,changed){
  for(const [id,{version,view}] of running){
   if(id===changed||!packs.some(pack=>pack.id===id&&pack.version===version)){
    running.delete(id)
    view.dispose()
   }
  }
  for(const pack of packs){
   if(!running.has(pack.id))running.set(pack.id,{version:pack.version,view:mount(pack)})
  }
 }
 return {
  sync,
  update(...args){for(const {view} of running.values())view.update(...args)},
  dispose(){sync([])}
 }
}

// Both status slots accept a single short label. The host owns positioning,
// styling, tooltips and disposal. Never treat a plugin response as markup.
export function statusView(pack,bar,before=null){
 const chip=document.createElement('span')
 chip.className='viewStat cut'
 chip.dataset.view=pack.id
 chip.title=pack.name
 bar.insertBefore(chip,before)
 const worker=createViewWorker(pack,()=>{},model=>{
  const {text}=model
  if(Object.keys(model).length!==1||typeof text!=='string'||text.length>60||/[\x00-\x1f\x7f]/.test(text))throw Error()
  if(chip.textContent!==text)chip.textContent=text
 },reason=>{
  chip.remove()
  toast(pack.name+' · '+reason)
 })
 return {update:worker.update,dispose(){chip.remove();worker.dispose()}}
}

// A disclosure is cheap. Only an open, visible one owns a worker. In
// particular, hiding the sidebar or entering focus mode releases the grant.
function panelView(pack,bar){
 const section=document.createElement('details'),title=document.createElement('summary'),rows=document.createElement('dl')
 section.dataset.view=pack.id
 title.textContent=pack.name
 section.append(title,rows)
 bar.append(section)
 let worker,latest,closed=false
 function draw(model){
  if(Object.keys(model).length!==1||!Array.isArray(model.rows)||model.rows.length>8)throw Error()
  const children=[]
  for(const row of model.rows){
   if(!row||Object.keys(row).length!==2)throw Error()
   for(const [text,element,max] of [[row.label,'dt',40],[row.value,'dd',80]]){
    if(typeof text!=='string'||!text.trim()||text.length>max||/[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]/.test(text))throw Error()
    const cell=document.createElement(element)
    cell.textContent=text
    children.push(cell)
   }
  }
  rows.replaceChildren(...children)
 }
 function stop(){
  worker?.dispose()
  worker=null
  rows.replaceChildren()
 }
 function dispose(){
  closed=true
  observer.disconnect()
  section.ontoggle=null
  section.remove()
  stop()
 }
 const observer=new ResizeObserver(([entry])=>{
  if(closed||!section.open)return
  if(!entry.contentRect.width){if(worker)stop();return}
  if(!worker){
   worker=createViewWorker(pack,()=>{
    // The native activation may finish after the disclosure has closed
    // but before the browser dispatches its deferred toggle event.
    if(!section.open||!section.isConnected)stop()
   },draw,reason=>{
    dispose()
    toast(pack.name+' · '+reason)
   })
   if(latest)worker.update(latest)
  }
 })
 section.ontoggle=()=>{
  if(section.open)observer.observe(section)
  else{observer.disconnect();stop()}
 }
 return {update(state){latest=state;worker?.update(state)},dispose}
}

export function mountEditorViews(packs,p,bar){
 const before=bar.querySelector('.spacer')
 let last
 const handles=visibleViews(pack=>{
  const view=pack.view==='editor.panel'?panelView(pack,bar):statusView(pack,bar,before)
  if(last)view.update(last)
  return view
 })
 handles.sync(packs)
 return {
  sync:handles.sync,
  update(){
   const doc={width:p.w,height:p.h,ppi:p.ppi,layers:p.layers.length,
    version:p.index+1,versions:p.history.length,dirty:dirty(p)}
   if(last&&Object.keys(doc).every(key=>last.document[key]===doc[key]))return
   last={document:doc}
   handles.update(last)
  },
  dispose:handles.dispose
 }
}
