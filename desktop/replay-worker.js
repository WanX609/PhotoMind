'use strict'

// This worker owns decompression buffers, checkpoints and the offscreen player.
// Only the newest seek may publish a frame. Termination releases the whole cache.
importScripts('player.js')
let seek, surface, ticket
self.onmessage=async({data:{tape,id,index}})=>{
 if(tape){
  surface=new OffscreenCanvas(tape.width,tape.height)
  seek=markPlayer(tape,surface)
  return
 }
 ticket=id
 try{
  const label=await seek(index,()=>ticket===id)
  if(ticket!==id)return
  const frame=surface.transferToImageBitmap()
  const loaded=id<=3?performance.getEntriesByType('resource').filter(r=>r.name.endsWith('.bin')).length:null
  self.postMessage({id,label,frame,loaded,mark:surface.mark},[frame])
 }catch(e){
  self.postMessage({id,error:e.message})
 }
}
