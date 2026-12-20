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
