// Worker code never enters the editor's JS realm. A data: worker has an
// opaque origin and inherits the application's CSP. Only the parent knows
// the native grant, selected document, paths and stream identifiers.
export function createViewWorker(pack,ready,render,failed){
 const {id,version}=pack
 const send=desktop.plugins.command
 let worker,grant,closed=false,timeout,queued,serial=0,pending=false
 const release=()=>{if(grant)send({op:'release',id,grant}).catch(()=>{})}
 function dispose(){
  if(closed)return
  closed=true
  clearTimeout(timeout)
  worker?.terminate()
  release()
  grant=worker=queued=null
 }
 function fail(error){
  if(closed)return
  dispose()
  desktop.plugins.failed(pack,error)
  failed(error)
 }
 // At most one event in flight, plus the newest state. A slow view
 // never queues old frames or holds up the live stream.
 function update(state){
  if(closed)return
  if(!worker||pending){queued=state;return}
  pending=state
  timeout=setTimeout(()=>fail(tr('响应超时')),serial===0?3500:1500)
  worker.postMessage({serial:++serial,state:{...state,locale:uiLanguage.locale}})
 }
 async function start(){
  const response=await send({op:'activate',id,version})
  grant=response.grant
  if(closed){release();return}
  const code=`"use strict";
    if(self.origin!=="null"||self.chrome?.webview)throw Error("Isolation unavailable")
    self.onmessage=({data})=>{
      const result=render(data.state)
      const message=JSON.stringify({serial:data.serial,result})
      if(message.length>196608)throw Error("View response too large")
      self.postMessage(message)
    }
    ${response.worker}\n`
  worker=new Worker('data:text/javascript;charset=utf-8,'+encodeURIComponent(code),{name:id})
  worker.onerror=event=>{event.preventDefault();fail(tr('脚本运行失败'))}
  worker.onmessageerror=()=>fail(tr('消息无效'))
  worker.onmessage=({data})=>{
   if(closed)return
   clearTimeout(timeout)
   try{
    if(!pending||typeof data!=='string'||data.length>196608)throw Error()
    const packet=JSON.parse(data)
    if(packet.serial!==serial||!packet.result||typeof packet.result!=='object'||Array.isArray(packet.result))throw Error()
    const sent=pending
    pending=false
    render(packet.result,grant,sent)
    if(queued){const next=queued;queued=null;update(next)}
   }catch{fail(tr('返回内容无效'))}
  }
  ready(grant)
  if(queued&&!pending){const next=queued;queued=null;update(next)}
 }
 start().catch(e=>fail(e.message))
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

export function mountEditorViews(packs,p,bar){
 const before=bar.querySelector('.spacer')
 let last
 const handles=visibleViews(pack=>{
  const view=statusView(pack,bar,before)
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
