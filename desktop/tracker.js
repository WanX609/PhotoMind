'use strict'

// One loupe for the visible tab. The source is the read-only frame that was
// already presented, never a new render or a request to the drawing process.
globalThis.photoMindTracker=(()=>{
 const gap=12, period=80
 let enabled,host,box,detail,location,marker,observer,drag,position
 let zoom,width,latest,timer=0,drawn=-Infinity,view,trail=[],sample,previous
 function clear(stage){
  if(stage&&host!==stage)return
  clearTimeout(timer);timer=0
  observer?.disconnect();box?.remove()
  host=box=detail=location=marker=observer=drag=latest=view=sample=previous=null
  drawn=-Infinity;trail=[]
 }
 function toggle(on){
  enabled=on;save('followDetail',on?'1':'0')
  if(!on)clear()
 }
 function savePosition(){
  save('followPosition',position.join(','))
 }
 function placePanel(x,y){
  const availableWidth=host.clientWidth-gap*2,availableHeight=host.clientHeight-gap*2
  box.style.width=width?width+'px':''
  box.style.maxWidth=Math.max(0,Math.min(availableWidth,Math.floor((availableHeight-34)*1.6)))+'px'
  const w=Math.max(0,availableWidth-box.offsetWidth)
  const h=Math.max(0,availableHeight-box.offsetHeight)
  if(x!=null)position=[w?clamp((x-gap)/w,0,1):1,h?clamp((y-gap)/h,0,1):0]
  box.style.left=Math.round(gap+w*position[0])+'px'
  box.style.top=Math.round(gap+h*position[1])+'px'
 }
 function resizePanel(w,left,right,y){
  const limit=Math.min(480,Math.floor((host.clientHeight-gap*2-34)*1.6),right==null?host.clientWidth-gap-left:right-gap)
  width=clamp(Math.round(w),180,Math.max(180,limit))
  placePanel(right==null?left:right-width,y)
 }
 function create(stage){
  host=stage
  width=clamp(Number(read('followWidth'))||0,0,480)
  if(width<180)width=0
  zoom=clamp(Number(read('followZoom'))||1,.5,4)
  const point=read('followPosition').split(',').map(Number)
  position=point.length===2&&point.every(n=>n>=0&&n<=1)?point:[1,0]
  box=document.createElement('aside')
  box.className='followPanel';box.tabIndex=0
  box.setAttribute('aria-label',tr('跟笔放大镜，方向键移动，加减键调整大小'))
  box.title=tr('拖动移动，下角调整大小，滚轮缩放细节，双击复位')
  box.innerHTML=`<header><span class="followMap"><i></i></span>${tr('落笔位置')}<span class="followLocation"></span></header><canvas class="checker" width="512" height="320"></canvas><span class="loupeGrip left"></span><span class="loupeGrip right"></span>`
  host.append(box)
  detail=box.querySelector('canvas');location=box.querySelector('.followLocation');marker=box.querySelector('i')
  observer=new ResizeObserver(()=>{if(host===stage)placePanel()})
  observer.observe(stage);placePanel()
  box.onpointerdown=e=>{
   e.stopPropagation()
   if(e.button!==0||drag)return
   box.setPointerCapture(e.pointerId)
   const edge=e.target.closest('.loupeGrip')
   drag={id:e.pointerId,dir:!edge?0:edge.classList.contains('left')?-1:1,
    x:e.clientX,y:e.clientY,left:box.offsetLeft,top:box.offsetTop,width:box.offsetWidth}
  }
  box.onpointermove=e=>{
   e.stopPropagation()
   if(drag?.id!==e.pointerId)return
   const {x,y,left,top,dir,width}=drag
   if(dir)resizePanel(width+dir*(e.clientX-x),left,dir<0?left+width:null,top)
   else placePanel(left+e.clientX-x,top+e.clientY-y)
  }
  box.onpointerup=box.onpointercancel=box.onlostpointercapture=e=>{
   e.stopPropagation()
   if(drag?.id!==e.pointerId)return
   if(drag.dir)save('followWidth',width)
   savePosition();drag=null
  }
  box.onclick=e=>e.stopPropagation()
  box.onwheel=e=>{
   e.stopPropagation();e.preventDefault()
   if(!e.deltaY)return
   const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?100:1)
   const value=clamp(zoom*1.2**clamp(-delta/100,-1,1),.5,4)
   if(value===zoom)return
   zoom=value;save('followZoom',zoom);paint()
  }
  box.ondblclick=e=>{
   e.stopPropagation();position=[1,0];width=0;zoom=1
   save('followWidth','');save('followZoom','');placePanel();savePosition();paint()
  }
  box.onkeydown=e=>{
   if(['+','=','-'].includes(e.key)){
    e.stopPropagation();e.preventDefault()
    width=clamp(box.offsetWidth+(e.key==='-'?-24:24),180,480)
    save('followWidth',width);placePanel();return
   }
   const delta={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key]
   if(!delta)return
   e.stopPropagation();e.preventDefault()
   const d=e.shiftKey?32:8
   placePanel(box.offsetLeft+delta[0]*d,box.offsetTop+delta[1]*d);savePosition()
  }
 }
 // Older senders may have no geometry. Estimate the
 // changed area from a small downsample. Never read back the whole image.
 function difference(src,w,h){
  const x=80,y=48
  if(!sample){
   const c=document.createElement('canvas');c.width=x;c.height=y
   sample=c.getContext('2d',{willReadFrequently:true})
  }
  sample.globalCompositeOperation='copy';sample.drawImage(src,0,0,x,y)
  const now=sample.getImageData(0,0,x,y).data,then=previous
  previous=now
  if(!then)return null
  let l=x,t=y,r=-1,b=-1
  for(let i=0;i<now.length;i+=4){
   if(Math.abs(now[i]-then[i])+Math.abs(now[i+1]-then[i+1])+Math.abs(now[i+2]-then[i+2])+Math.abs(now[i+3]-then[i+3])<10)continue
   const col=i/4%x,row=Math.floor(i/(4*x))
   l=Math.min(l,col);r=Math.max(r,col);t=Math.min(t,row);b=Math.max(b,row)
  }
  return r<l?null:[l*w/x,t*h/y,(r+1)*w/x,(b+1)*h/y]
 }
 function camera(bounds,w,h,now){
  const ratio=detail.width/detail.height
  const full=Math.max(w,h*ratio)
  if(!bounds){trail=[];return {x:w/2,y:h/2,span:full}}
  const [l,t,r,b]=bounds.map((v,i)=>clamp(v,0,i%2?h:w))
  if(r<=l||b<=t||(r-l)*(b-t)>.85*w*h)return camera(null,w,h,now)
  const px=(l+r)/2,py=(t+b)/2
  let span=Math.min(full,Math.max(full*.21,Math.min(80,full),1.65*(r-l),1.65*(b-t)*ratio))
  // Keep nearby marks inside a dead zone. A flurry of scattered strokes
  // widens the view instead of making the camera chase every change.
  trail=trail.filter(p=>now-p.time<360)
  trail.push({x:px,y:py,time:now})
  let x=px,y=py
  const xs=trail.map(p=>p.x),ys=trail.map(p=>p.y)
  const dx=Math.max(...xs)-Math.min(...xs),dy=Math.max(...ys)-Math.min(...ys)
  if(trail.length>=3&&Math.max(dx,dy*ratio)>span*.65){
   x=Math.min(...xs)+dx/2;y=Math.min(...ys)+dy/2
   span=Math.min(full,Math.max(span,1.24*dx,1.24*dy*ratio))
  }else if(view&&now-drawn<600){
   if(view.span<full*.98)span=Math.max(span,view.span*.82)
   x=clamp(view.x,px-span*.21,px+span*.21)
   y=clamp(view.y,py-span*.21/ratio,py+span*.21/ratio)
  }
  x=span>=w?w/2:clamp(x,span/2,w-span/2)
  y=span/ratio>=h?h/2:clamp(y,span/(2*ratio),h-span/(2*ratio))
  return {x,y,span,px,py}
 }
 function draw(){
  timer=0
  if(!host?.isConnected)return clear()
  const {src,bounds,size,fallback}=latest
  if(!src.width||!src.height)return
  const [w,h]=size,now=performance.now()
  if(!fallback||bounds)previous=null
  const region=bounds||(fallback?difference(src,w,h):null)
  view=camera(region,w,h,now)
  drawn=now;paint()
 }
 function paint(){
  if(!view||!latest)return
  const {src,size:[w,h],bounds}=latest,c=detail.getContext('2d')
  let {x,y,span,px,py}=view
  if(px!=null&&zoom!==1){
   const ratio=detail.width/detail.height
   span=Math.min(Math.max(w,h*ratio),span/zoom)
   x=span>=w?w/2:clamp(px,span/2,w-span/2)
   y=span/ratio>=h?h/2:clamp(py,span/(2*ratio),h-span/(2*ratio))
  }
  const s=detail.width/span,ox=detail.width/2-x*s,oy=detail.height/2-y*s
  c.clearRect(0,0,detail.width,detail.height)
  c.imageSmoothingEnabled=!crispPixels(w,h,s)
  c.drawImage(src,ox,oy,w*s,h*s)
  const marked=px!=null
  marker.hidden=!marked
  location.textContent=marked?(bounds?'':'≈ ')+Math.floor(px)+', '+Math.floor(py):tr('全景')
  if(marked){
   marker.style.left=(px/w*100)+'%';marker.style.top=(py/h*100)+'%'
   // A hollow sight keeps the new paint visible. No overlay is ever written
   // to the source canvas, project, clipboard or exported image.
   c.beginPath();c.arc(ox+px*s,oy+py*s,17,0,2*Math.PI)
   c.strokeStyle='#111a';c.lineWidth=7;c.stroke()
   c.strokeStyle='#fff';c.lineWidth=3;c.stroke()
  }
 }
 function show(stage,src,bounds,size,fallback=false,jump=false){
  enabled??=read('followDetail','1')!=='0'
  if(!enabled||!stage||!src)return
  if(stage!==host){clear();create(stage)}
  if(jump||latest&&(size[0]!==latest.size[0]||size[1]!==latest.size[1])){
   view=previous=null;trail=[]
  }
  latest={src,bounds,size,fallback}
  if(timer)return
  const remaining=period-(performance.now()-drawn)
  if(remaining<=0)draw()
  else timer=setTimeout(draw,remaining)
 }
 return {show,clear,toggle,repaint:paint}
})()
