'use strict'
// Each operation stores the XOR of the before/after RGBA rectangle. The same
// bytes undo a step, so stepping back never needs to re-render a whole layer.
function markPlayer(tape,canvas){
 const {width,height,chunks}=tape
 const image=new ImageData(width,height),pixels=new Uint32Array(image.data.buffer)
 const ctx=canvas.getContext('2d'),cache=new Map(),checkpoints=new Map()
 let cursor=0,kind=0
 function locate(index){
  let lo=0,hi=chunks.length-1
  while(lo<hi){
   const mid=(lo+hi)>>1
   if(chunks[mid][0]<=index)lo=mid+1
   else hi=mid
  }
  return lo
 }
 async function load(id){
  const [end,body]=chunks[id],first=id?chunks[id-1][0]:0
  let input
  if(tape.external){
   const file=await fetch(body)
   if(!file.ok)throw Error('缺少笔迹片段')
   input=file.body
  }else{
   const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(body):Uint8Array.from(atob(body),c=>c.charCodeAt(0))
   input=new Blob([bytes]).stream()
  }
  const stream=input.pipeThrough(new DecompressionStream('deflate'))
  const view=new DataView(await new Response(stream).arrayBuffer()),marks=[]
  let pos=0
  for(let j=first;j<end;j++){
   const type=view.getUint8(pos),x=view.getUint16(pos+1,true),y=view.getUint16(pos+3,true)
   const w=view.getUint16(pos+5,true),h=view.getUint16(pos+7,true)
   marks.push({type,x,y,w,h,offset:pos+9})
   pos+=9+w*h*4
  }
  return {first,end,marks,view}
 }
 function block(id){
  if(!cache.has(id)){
   if(cache.size>=4)cache.delete(cache.keys().next().value)
   cache.set(id,load(id))
  }
  return cache.get(id)
 }
 function apply(mark,view){
  let offset=mark.offset
  for(let row=0;row<mark.h;row++){
   let pos=(mark.y+row)*width+mark.x
   for(let col=0;col<mark.w;col++,offset+=4)pixels[pos++]^=view.getUint32(offset,true)
  }
 }
 return async (target,valid)=>{
  if(!valid())return
  if(target<Math.abs(target-cursor)){cursor=0;pixels.fill(0);kind=0}
  for(const [step,saved] of checkpoints){
   if(Math.abs(step-target)<Math.abs(cursor-target)){
    cursor=step;pixels.set(saved.pixels);kind=saved.kind
   }
  }
  while(cursor!==target){
   const forward=cursor<target,id=locate(forward?cursor:cursor-1)
   const {first,end,marks,view}=await block(id)
   if(!valid())return
   while(cursor!==target&&(forward?cursor<end:cursor>first)){
    const mark=marks[(forward?cursor:cursor-1)-first]
    apply(mark,view)
    cursor+=forward?1:-1
    if(forward)kind=mark.type
   }
   if(forward&&cursor===end&&cursor%4096===0&&!checkpoints.has(cursor)){
    // Keep random access useful without retaining a canvas every 4096 steps forever.
    if(checkpoints.size>=5)checkpoints.delete(checkpoints.keys().next().value)
    checkpoints.set(cursor,{pixels:pixels.slice(),kind})
   }
  }
  if(cursor){
   const {first,marks}=await block(locate(cursor-1))
   if(!valid())return
   const {type,x,y,w,h}=marks[cursor-1-first]
   kind=type
   // The final delta is the last mark, even when a seek skips thousands of
   // steps. Keep its bounds in tape coordinates until the host fits the art.
   canvas.mark=w&&h?[x,y,x+w,y+h]:null
  }else{kind=0;canvas.mark=null}
  if(canvas.width!==width||canvas.height!==height){canvas.width=width;canvas.height=height}
  ctx.putImageData(image,0,0)
  return ['起稿','笔触','形状','渐变','调整'][kind]
 }
}
