'use strict'

// View preferences belong to this device. They never change a project's revision.
function createViews(){
 let timer,cache
 function values(){
  if(!cache){
   let data
   try{data=JSON.parse(read('canvasViews','[]'))}catch{}
   cache=new Map(Array.isArray(data)?data.filter(t=>Array.isArray(t)&&typeof t[0]==='string'&&t[1]?.size):[])
  }
  return cache
 }
 function keep(p){
  if(!p?.native||p.closed||!p.path||!p.layers||p.loading)return
  const key=p.path.toLowerCase(),views=values()
  const layer=p.layers.find(l=>l.id===p.sel)?.ref
  const value={size:[p.w,p.h],zoom:p.fit?0:p.zoom,x:p.dx/p.zoom,y:p.dy/p.zoom,layer,change:p.lastAgentChange}
  if(JSON.stringify(views.get(key))===JSON.stringify(value))return
  views.delete(key);views.set(key,value)
  while(views.size>160)views.delete(views.keys().next().value)
  save('canvasViews',JSON.stringify([...views]))
 }
 function changed(p){
  if(!p.path)return
  clearTimeout(timer);timer=setTimeout(()=>keep(p),500)
 }
 function restore(p){
  if(!p.path)return
  const view=values().get(p.path.toLowerCase())
  if(!view)return
  const {size,zoom,x,y,layer,change}=view
  if(Array.isArray(change)&&change.length===2&&change.every(k=>p.history.some(h=>h.revision===k)))p.lastAgentChange=change
  const match=p.layers.find(l=>l.ref===layer)
  if(match)p.sel=match.id
  if(size[0]!==p.w||size[1]!==p.h||![zoom,x,y].every(Number.isFinite)||zoom<.01||zoom>18)return
  // Preserve the sightline in document space, including a display scale change.
  p.fit=false;p.zoom=zoom
  p.dx=clamp(x,-p.w/2,p.w/2)*zoom
  p.dy=clamp(y,-p.h/2,p.h/2)*zoom
 }
 window.addEventListener('pagehide',()=>keep(current))
 function move(oldPath,newPath){
  const views=values(),key=oldPath.toLowerCase(),next=newPath.toLowerCase()
  if(!views.has(key)||key===next)return
  if(!views.has(next))views.set(next,views.get(key))
  views.delete(key);save('canvasViews',JSON.stringify([...views]))
 }
 return {keep,changed,restore,move}
}
