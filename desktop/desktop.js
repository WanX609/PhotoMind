'use strict'

// All editor records are owned by the engine. The WebView holds one composite
// per open tab, tiny layer previews and any pen gestures still in flight.
globalThis.photoMind=(()=>{
 const port=window.chrome.webview, waiting=new Map()
 let counter=0,releasedFrame=0,host={},opening=0,busyCount=0
 const pendingOps=new Set(),openingPaths=new Set()
 const tips=desktopTips
 // The transient trail is a cheap pointer preview only. Match by brush ID,
 // independent of the order or translated text of the preset menu.
 const trails={round:'硬边圆笔',soft:'柔边圆笔',flat:'扁头笔',pencil:'铅笔',fan:'排刷',
  palette_knife:'扁头笔',dry_knife:'扁头笔',eraser:'硬边圆笔',ink:'硬边圆笔',airbrush:'柔边圆笔'}
 const basename=path=>path.split(/[\\/]/).at(-1).replace(/\.(photomind|impasto)$/i,'')
 const folder=p=>p?.path?p.path.slice(0,p.path.lastIndexOf('\\')+1):host.workspace
 const clip=p=>p.rect&&[p.rect[0],p.rect[1],p.rect[0]+p.rect[2],p.rect[1]+p.rect[3]]
 const names=['PNG','PSD','ORA','JPEG','WebP','TIFF']
 const formats=['png','psd','ora','jpg','webp','tiff']
 const printError=e=>toast(e.message||String(e))
 const idle=p=>!p.pending&&!p.checking&&!p.replaying&&!gesture
 function send(cmd,p,body={},file=null,pixelTarget=null){
  if(p&&['edit','adopt','navigate','paste','copyRegion','versionCopy'].includes(cmd))body={title:p.name,...body}
  const id=++counter,packet={id,cmd,doc:p?.id||0,body:{base:p?.revision,...body}}
  if(cmd==='frame')packet.released=releasedFrame
  return new Promise((resolve,reject)=>{
   waiting.set(id,{resolve,reject,pixelTarget})
   try{
    if(file)port.postMessageWithAdditionalObjects(packet,[file])
    else port.postMessage(packet)
   }catch(e){waiting.delete(id);reject(e)}
  })
 }
 let accepting=false,activations=Promise.resolve()
 function activateLaunches(){
  if(!accepting)return
  activations=activations.then(async()=>{
   for(;;){
    const launch=await send('nextLaunch')
    if(!launch)return
    // A new tab must never discard an in-progress dialog or a brush gesture.
    while(dialog.open||gesture)await new Promise(resolve=>setTimeout(resolve,100))
    if(launch.kind==='watch')liveUI.handle('liveNext','resume')
    else if(launch.kind==='session')newTab()
    else await open('initial',{},{path:launch.path})
   }
  }).catch(printError)
 }
 function frameButtons(){
  const bar=document.createElement('div')
  bar.className='frameButtons'
  for(const [cmd,label,glyph] of [['minimize','最小化','&#xE921;'],['maximize','最大化','&#xE922;'],['close','关闭窗口','&#xE8BB;']]){
   const button=document.createElement('button')
   button.title=label;button.setAttribute('aria-label',label)
   button.dataset.frame=cmd;button.innerHTML=glyph
   button.onclick=()=>port.postMessage(cmd)
   bar.append(button)
  }
  document.body.append(bar)
 }
 function frameState(maximized){
  const b=document.querySelector('[data-frame="maximize"]')
  if(!b)return
  b.title=maximized?'还原':'最大化';b.setAttribute('aria-label',b.title)
  b.innerHTML=maximized?'&#xE923;':'&#xE922;'
 }
 port.addEventListener('message',e=>{
  if('maximized' in e.data)frameState(e.data.maximized)
  else if('updateProgress' in e.data)updates.progress(e.data.updateProgress)
  else if(e.data.directoryChanged)refreshRecents()
  else if(e.data.liveChanged)liveUI.changed()
  else if(e.data.activation)activateLaunches()
  else resolvePacket(e.data)
 })
 const queuedPixels=Symbol('replay')
 port.addEventListener('sharedbufferreceived',e=>{
  const buffer=e.getBuffer(),packet=e.additionalData
  try{
   // Only current replay or live frames can reuse a canvas. Copy the shared
   // memory synchronously before releasing it, and skip superseded requests.
   const data=packet.result.data,[w,h]=data.image
   const target=waiting.get(packet.id)?.pixelTarget?.(data)
   if(target===false)data.image=null
   else if(target===queuedPixels)data.words=new Uint32Array(buffer.slice(0))
   else{
    const canvas=target||surface(w,h)
    if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
    canvas.getContext('2d').putImageData(new ImageData(new Uint8ClampedArray(buffer),w,h),0,0)
    data.image=canvas
   }
  }catch(error){packet.result={ok:false,error:error.message}}
  // Acknowledge only after putImageData and release, even for a stale
  // slider target. The next frame carries the receipt without an extra trip.
  finally{port.releaseBuffer(buffer);releasedFrame=packet.id}
  resolvePacket(packet)
 })
 function resolvePacket({id,result}){
  const entry=waiting.get(id)
  if(!entry)return
  waiting.delete(id)
  if(result.ok)entry.resolve(result.data)
  else entry.reject(Object.assign(new Error(result.error),{type:result.type}))
 }
 function during(label,task){
  const op=Promise.resolve().then(task)
  pendingOps.add(op)
  let note=null
  const delay=setTimeout(()=>{
   if(!label||typeof label==='function'&&!(label=label()))return
   note=document.createElement('div');note.className='progressNote'
   note.setAttribute('role','status');note.textContent=label
   document.body.append(note);busyCount++
  },240)
  return op.finally(()=>{pendingOps.delete(op);clearTimeout(delay);if(note){note.remove();busyCount--}})
 }
 const shelf={items:[],paths:new Map(),next:0}
 async function updateRecent(mode='changes'){
  if(shelf.pending){
   if(!shelf.again||mode==='scan'||mode==='focus'&&shelf.again!=='scan')shelf.again=mode
   return shelf.pending
  }
  shelf.pending=desktop.send('recent',null,{stamp:shelf.stamp,mode}).then(data=>{
   if(!data.items&&!data.updates)return
   if(data.items){shelf.paths.clear();library.clearExports()}
   for(const path of data.removed||[]){shelf.paths.delete(path.toLowerCase());library.forgetExport(path)}
   for(const row of data.items||data.updates){
    const key=row.path.toLowerCase()
    library.forgetExport(key)
    row.index=shelf.paths.get(key)?.index??shelf.next++
    shelf.paths.set(key,row)
   }
   shelf.items=Array.from(shelf.paths.values()).sort((a,b)=>b.time-a.time||a.path.localeCompare(b.path))
   shelf.stamp=data.stamp
   if(isSession(current)||current.kind==='directory')renderGallery()
  }).finally(()=>{
   shelf.pending=null
   const next=shelf.again
   if(next){shelf.again=null;return updateRecent(next)}
  })
  return shelf.pending
 }
 function refreshRecents(mode='changes'){
  if(host.python&&!document.hidden&&(isSession(current)||current.kind==='directory'))return updateRecent(mode).catch(printError)
 }
 async function refreshDirectory(button){
  button.disabled=true
  try{
   await during('正在查找工程…',()=>updateRecent('scan'))
   if(current.kind==='directory')toast('已刷新工程目录')
  }catch(e){printError(e)}
  finally{button.disabled=false}
 }
 function recents(){
  return shelf.items.map(({index,name,path,time,fileStamp,cover,pinned,missing})=>{
   const saved=library.preview(path,fileStamp)
   return {act:'disk:'+index,title:name,path,time,cover:!saved&&cover,pinned,missing,
    thumb:saved?.thumb||'',size:saved?.size||[],pos:50}
  })
 }
 // Display the native buffer directly on idle tabs. A stroke or temporary
 // comparison gets its own display surface, so it cannot change saved pixels.
 function mountFrame(view,frame){
  if(view!==frame){
   frame.id='art';frame.className=view.className;frame.style.cssText=view.style.cssText
   view.removeAttribute('id');view.replaceWith(frame)
  }
  return frame
 }
 function draw(p,c){
  if(c.id==='art'&&p.frame){
   const overlay=p.liveFrame&&!p.showOriginal||p.trial&&p.showTrial||p.ink.length||
    gesture?.native&&gesture.p===p&&gesture.t!=='move'
   if(!overlay){mountFrame(c,p.frame);return}
   if(c===p.frame)c=mountFrame(c,document.createElement('canvas'))
  }
  if(c.width!==p.w||c.height!==p.h){c.width=p.w;c.height=p.h}
  const ctx=c.getContext('2d')
  ctx.clearRect(0,0,p.w,p.h)
  if(p.liveFrame&&!p.showOriginal){ctx.drawImage(p.liveFrame,0,0,p.w,p.h);return}
  ctx.drawImage(p.trial&&p.showTrial?p.trial.image:p.frame,0,0)
  for(const stroke of p.ink)trace(ctx,stroke)
  if(gesture?.native&&gesture.p===p&&gesture.t!=='move')trace(ctx,gesture)
 }
 function releaseFrame(canvas){
  if(canvas instanceof HTMLCanvasElement){canvas.width=1;canvas.height=1}
 }
 function updatePixels(p,image,box){
  const [x,y]=box||[0,0],ctx=p.frame.getContext('2d')
  ctx.clearRect(x,y,image.width,image.height)
  ctx.drawImage(image,x,y)
 }
 async function display(p,data,preview=null,choice=p.layerChoice){
  const [w,h]=data.size
  const previous=new Map((p.layers||[]).map(l=>[l.ref,l]))
  const sample=data.cached?samples[p.sample]:null
  const layerImages=data.layers.map((l,i)=>{
   if(sample&&!l.adjustment)return pic(`${sample.key}/${i}.webp`)
   if(l.thumb)return pic(l.thumb)
   return previous.get(l.id)?.c||surface(1,1)
  })
  const full=sample?pic(sample.key+'/art.webp'):data.image||preview
  const [pixels,images]=await Promise.all([full,Promise.all(layerImages)])
  if(p.closed){releaseFrame(pixels);return}
  const resized=!p.frame||w!==p.w||h!==p.h
  if(resized){p.fit=true;p.rect=null;p.dx=p.dy=0}
  if(pixels!==p.frame){
   const replace=pixels instanceof HTMLCanvasElement&&!data.box
   if(resized||replace){
    releaseFrame(p.frame)
    p.frame=replace?pixels:surface(w,h)
   }
   if(pixels&&!replace)updatePixels(p,pixels,data.box)
  }
  const depths=new Map()
  const layers=data.layers.map((l,i)=>{
   const depth=l.parent?(depths.get(l.parent)||0)+1:0
   depths.set(l.id,depth)
   const old=previous.get(l.id)
   return {id:old?.id||++seq,ref:l.id,parent:l.parent,depth,c:images[i],name:l.name,
    visible:l.visible,mode:l.mode==='normal'?'source-over':l.mode,locked:l.locked,
    alpha:Math.round(l.opacity*100),count:l.count,group:l.group,adjustment:l.adjustment,
    masked:l.mask,clip:l.clip,pen:l.pen,x:0,y:0}
  })
  const selected=(choice===p.layerChoice&&layers.find(l=>l.ref===data.select))||layers.find(l=>l.id===p.sel)||
     layers.find(l=>l.ref===data.active)||layers.at(-1)
  if(data.append){
   if(p.history[p.index].revision!==data.append.parent)throw Error('正在同步完整历史记录')
   // A new edit after undo drops only the redo branch in the visible history.
   p.history.length=p.index+1
   p.history.push({label:data.append.label,revision:data.revision})
   data.index=p.index+1
   data.history=p.history
  }
  Object.assign(p,{w,h,ppi:data.ppi||72,layers,sel:selected.id,path:data.path,index:data.index,history:data.history,
   revision:data.revision,saved:data.saved,fileStamp:data.fileStamp,initial:data.initial,versionCount:data.versionCount})
  protection.check(p)
 }
 function repaint(p){
  if(p===current&&$('#art')){refresh();if(topPane==='props')renderColors()}
 }
 async function open(cmd,body={},options={}){
  const key=options.path?.toLowerCase()
  if(key){
   const prior=tabs.find(q=>q.path?.toLowerCase()===key)
   if(prior&&prior!==options.sleeping){
    if(prior.sleeping)return workspace.wake(prior)
    activate(prior)
    if(cmd==='liveOpen'&&prior.native)await poll(true)
    return prior
   }
   if(openingPaths.has(key))return
   openingPaths.add(key)
  }
  const owner=current
  const p={id:++seq,kind:'project',returnTo:owner.id,native:true,rect:null,zoom:1,dx:0,dy:0,fit:true,
    ink:[],pending:0,queue:Promise.resolve(),layerChoice:0,sample:options.sample,cmd:options.brief||'',brief:options.brief||''}
  p.name=options.title
  opening++
  const background=['recentOpen','open','initial','drop','liveOpen','liveFork','recoveryOpen'].includes(cmd)
  const retry=()=>{
   if(cmd==='recoveryOpen')return protection.handle('rescue',body.id)
   if(cmd==='liveFork'||cmd==='liveOpen')return open(cmd,body,{path:options.path})
   if(cmd==='recentOpen')return open(cmd,body,{path:options.path,brief:options.brief})
   return open('open',{},{brief:options.brief})
  }
  const begin=(path,title)=>{
   const id=path?.toLowerCase()
   const item=id&&shelf.items.find(row=>row.path.toLowerCase()===id)
   const cover=item&&!item.missing&&library.preview(path,item.fileStamp)?.thumb
   return createOpeningTab(p,path,owner,{...options,title:options.title||title,cover},{
    send,releaseFrame,retry,manual:!['recentOpen','liveOpen','liveFork','recoveryOpen'].includes(cmd),
    rescue:cmd==='recoveryOpen'
   })
  }
  let stage
  try{
   if(background&&!body.replace&&options.path&&/\.(photomind|impasto)$/i.test(options.path))stage=begin(options.path)
   const data=await during(()=>stage?null:'正在打开画布…',async()=>{
    if(p.closed)return null
    let result=await send(cmd,p,background?{...body,backgroundOpen:true}:body,options.file)
    if(!result&&stage&&!p.closed)throw Error('工程已离开，请重新选择。')
    if(!result||p.closed){releaseFrame(result?.image);return null}
    const prior=result.path&&tabs.find(q=>q!==stage?.tab&&q.path?.toLowerCase()===result.path.toLowerCase())
    if(prior&&prior!==options.sleeping){
     if(stage)stage.tab.openingView.cancel()
     else await send('close',p)
     if(prior.sleeping)await workspace.wake(prior);else activate(prior)
     return null
    }
    if(result.opening){
     stage??=begin(result.path,result.name)
     result=await stage.load()
     if(!result||p.closed)return null
    }
    p.name=options.title||result.name||'未命名工程'
    await display(p,result)
    if(p.closed)return null
    if(cmd==='recoveryOpen')await send('recoveryReady',p,{id:body.id})
    return result
   })
   if(!data||p.closed)return
   p.cover=options.sample!=null?samples[options.sample].thumb:''
   views.restore(p)
   const place=stage?.tab||options.sleeping
   const index=tabs.indexOf(place)
   stage?.done(p.frame)
   if(index>=0){
    p.returnTo=place.returnTo||owner.id
    tabs.splice(index,1,p)
   }else tabs.push(p)
   if(stage?current===place:current===owner||!tabs.includes(owner)){pane='layers';activate(p)}
   thumbnail(p);renderHead()
   if(p.path){library.remember(p);updateRecent().catch(printError)}
   if(data.cached)send('warm',p).catch(printError)
   if(p.cmd&&options.submit)creation.offer(p)
   else if(p.cmd)toast('指令已保留，可在画布下方发送。')
   return p
  }catch(e){
   if(p.closed)return
   if(!tabs.includes(p)){
    clearTimeout(p.protectTimer)
    releaseFrame(p.frame)
    send('close',p,{failedOpen:cmd==='recoveryOpen'}).catch(()=>{})
    if(stage){stage.fail(e);return}
   }
   printError(e)
  }finally{
   if(key)openingPaths.delete(key)
   opening--
  }
 }
 function create(name,w,h,color,brief,ppi=72){
  return open('new',{width:w,height:h,ppi,background:color==='透明'?null:color==='白色'?'white':'black'},{title:name,brief,submit:!!brief})
 }
 function openSample(i,brief=''){
  const prior=tabs.find(q=>q.sample===i)
  if(prior){
   activate(prior)
   if(brief){
    if(prior.cmd||prior.running)toast('画布里已有指令，新的要求保留在原会话。')
    else{prior.cmd=brief;$('#cmd').value=brief;creation.offer(prior)}
   }
   return Promise.resolve(prior)
  }
  const s=samples[i]
  return open('sample',{name:s.key},{title:s.title,sample:i,brief,submit:!!brief})
 }
 async function files(list){
  for(const file of list){
   if(file.type.startsWith('image/')&&!file.webkitRelativePath&&file.name==='image.png'){
    try{
     const data=await createImageBitmap(file)
     if(!valid(data.width,data.height))throw Error('图像过大')
     const pixels=surface(data.width,data.height,data).toDataURL();data.close()
     await open('paste',{image:pixels},{title:'粘贴图像',brief:current.draft});continue
    }catch(e){printError(e);continue}
   }
   await open('drop',{},{file,brief:current.draft})
  }
 }

 // Keep changes ordered per document. A slow render must not drop the next pen stroke.
 function enqueue(p,job,quiet=false){
  p.pending++
  // A quick pen-down should neither steal input focus nor rebuild the tabs.
  const slow=quiet?setTimeout(()=>{if(!p.closed&&p===current)renderStatus()},150):0
  if(!quiet&&p===current){renderHead();renderStatus()}
  const work=p.queue.then(job).catch(e=>{
   if(p===current)printError(e)
   console.warn(e)
   return null
  }).finally(()=>{
   clearTimeout(slow)
   p.pending--
   if(!p.closed){
    if(!quiet&&p===current)renderHead()
    else document.querySelector('[data-tab="'+p.id+'"]')?.classList.toggle('dirty',dirty(p))
    if(p!==current)return
    if(!p.pending)renderStatus()
   }
  })
  p.queue=work
  return work
 }
 function mutate(p,cmd,body,stroke=null){
  if(p.checking){toast('正在同步工程');return}
  if(p.running||p.preparing||p.writer){toast('请先停止本轮创作。');return}
  if(p.panel){toast('请先采用或取消当前试画');return}
  const choice=p.layerChoice
  return enqueue(p,async()=>{
   // Relative history commands follow every preceding stroke in this document.
   let received=false,region
   try{
    const request=typeof body==='function'?body():body
    if(!request)return
    const result=await send(cmd,p,request)
    received=true
    await display(p,result,null,choice)
    region=result.box
    return result
   }catch(e){
    if(received||e.type==='ConflictError')await display(p,await send('sync',p))
    throw e
   }finally{
    if(stroke)p.ink=p.ink.filter(item=>item!==stroke)
    if(stroke&&region&&p===current&&$('#art'))finishDisplay(p,stroke,region)
    else repaint(p)
   }
  },cmd==='edit'||cmd==='navigate')
 }
 function finishDisplay(p,stroke,region){
  const canvas=$('#art')
  if(canvas!==p.frame){
   // Clear the union of the engine's exact bounds and the temporary preview.
   // On some presets the lightweight trail is wider than the final bristles.
   const [x0,y0,x1,y1]=stroke.bounds
   const l=Math.max(0,Math.floor(Math.min(x0,region[0]))),t=Math.max(0,Math.floor(Math.min(y0,region[1])))
   const r=Math.max(x1,region[2]),b=Math.max(y1,region[3])
   const w=Math.min(p.w,Math.ceil(r))-l,h=Math.min(p.h,Math.ceil(b))-t
   const ctx=canvas.getContext('2d')
   ctx.clearRect(l,t,w,h)
   ctx.drawImage(p.frame,l,t,w,h,l,t,w,h)
   // Outside this patch the canvas still contains the pending previews.
   if(p.ink.length||gesture?.p===p){
    ctx.save()
    ctx.beginPath();ctx.rect(l,t,w,h);ctx.clip()
    for(const next of p.ink){
     const [x0,y0,x1,y1]=next.bounds
     if(x1>=l&&y1>=t&&x0<l+w&&y0<t+h)trace(ctx,next)
    }
    if(gesture?.p===p&&gesture.t!=='move')trace(ctx,gesture)
    ctx.restore()
   }
  }
  const layer=p.layers.find(a=>a.ref===stroke.l.ref)
  const thumb=layer&&document.querySelector('[data-layer="'+layer.id+'"] canvas')
  if(!thumb||pane==='history')renderLayers()
  else{
   drawThumb(thumb,layer,p)
   if(topPane==='props')renderColors()
  }
  const undo=$('.options [data-act="undo"]'),redo=$('.options [data-act="redo"]')
  if(undo)undo.disabled=p.index===0
  if(redo)redo.disabled=p.index+1===p.history.length
 }
 function edit(p,l,kind,label,args={},extra={},stroke=null){
  // A pointer can land before the new layer's native ID has arrived.
  const pending=stroke?stroke.destination:l.id===p.sel?p.nextLayer:null
  const creates=['add','duplicate','text','remove'].includes(kind)
  const job=mutate(p,'edit',()=>{
   const layer=pending?pending.ref:l.ref
   if(!layer)throw Error('目标图层未创建，未修改原图层')
   if(stroke)stroke.l=p.layers.find(a=>a.ref===layer)||l
   return {label,kind,layer,args,...extra}
  },stroke)
  if(creates&&job){
   const destination=p.nextLayer={blank:kind==='add'}
   job.then(result=>{
    destination.ref=result?.select
    if(p.nextLayer===destination)p.nextLayer=null
   })
  }
  return job
 }
 function toggleLayer(p,target,key,on,off){
  return mutate(p,'edit',()=>{
   const layer=p.layers.find(a=>a.ref===target.ref)
   if(!layer)return
   return {kind:'configure',label:layer[key]?off:on,layer:layer.ref,args:{[key]:!layer[key]}}
  })
 }
 function jump(p,index,delta=0){
  const target=p.history[index]
  return mutate(p,'navigate',()=>{
   const record=delta?p.history[p.index+delta]:target
   if(!record||record.revision===p.revision)return
   p.rect=null
   return {revision:record.revision,partial:true}
  })
 }
 function reorder(p,l,target){
  const siblings=p.layers.filter(n=>n.parent===target.parent)
  return edit(p,l,'reorder','调整图层顺序',{parent:target.parent,index:siblings.indexOf(target)})
 }
 function property(n,p,l){
  if(n.id==='opacity'){
   edit(p,l,'configure','图层不透明度',{opacity:clamp(+n.value,0,100)/100})
   return true
  }
  if(n.id==='mode'){
   edit(p,l,'configure','混合模式',{mode:n.value==='source-over'?'normal':n.value})
   return true
  }
  return false
 }
 function trace(ctx,g,from=0){
  ctx.save()
  if(g.clip){ctx.beginPath();ctx.rect(...g.clip);ctx.clip()}
  ctx.globalAlpha=g.opacity
  const id=g.recipe?'round':tips[g.tip],style=trails[id]||'干刷'
  if(g.t==='eraser'||id==='eraser')ctx.globalCompositeOperation='destination-out'
  for(let i=from;i<g.path.length;i++){
   const [x,y,weight]=g.path[i],prev=g.path[i-1]||[x+.01,y]
   brushSegment(ctx,style,g.width*weight,g.color,prev[0],prev[1],x,y)
  }
  ctx.restore()
 }
 const pressure=e=>e.pointerType==='pen'?Math.max(.02,e.pressure):1
 function begin(e,p,l,t,x,y){
  const tracing=p.panel&&p.collectPath&&t==='pen'
  if(p.panel&&!tracing||p.checking||p.replaying){toast(p.panel?'请先结束试画':'正在读取工程');return}
  if(!p.nextLayer?.blank&&(l.group||l.adjustment)){toast('请选择一个绘画图层');return}
  const g=gesture={native:true,id:e.pointerId,tracing,p,l,t,x,y,dx:0,dy:0,path:[[x,y,pressure(e)]],destination:p.nextLayer,
   width:brush,opacity:alpha/100,tip,color:fg,clip:p.rect?.slice(),recipe:t==='pen'?p.pen:null}
  if(t!=='move'){
   const view=$('#art')
   if(view===p.frame)draw(p,view)
   else trace(view.getContext('2d'),g)
  }
 }
 function move(e,g,x,y){
  if(g.t==='move'){
   g.dx=Math.round(x-g.x);g.dy=Math.round(y-g.y)
   $('#xy').textContent=`移动  ${g.dx} , ${g.dy} px`
   return
  }
  const prev=g.path.at(-1)
  if(Math.hypot(x-prev[0],y-prev[1])<.2)return
  g.path.push([x,y,e.type==='pointerup'?prev[2]:pressure(e)])
  trace($('#art').getContext('2d'),g,g.path.length-1)
 }
 function finish(g){
  gesture=null
  const {p,l,t,dx,dy,clip}=g
  if(t==='move'){
   if(dx||dy)edit(p,l,'move','移动图层',{translate:[dx,dy]})
   return
  }
  const path=g.path.every(q=>q[2]===1)?g.path.map(q=>q.slice(0,2)):g.path
  if(g.tracing){
   p.collectPath=false
   draw(p,$('#art'))
   const field=$('#techBody [data-path]')
   if(!field||!p.panel)return
   field.value=JSON.stringify(g.path.map(([x,y])=>[Math.round(x*10)/10,Math.round(y*10)/10]))
   field.dataset.type='json'
   field.dispatchEvent(new Event('input',{bubbles:true}))
   return trial(p)
  }
  const pad=g.width+3
  let left=g.x,right=g.x,top=g.y,bottom=g.y
  for(const [x,y] of g.path){
   left=Math.min(left,x);right=Math.max(right,x);top=Math.min(top,y);bottom=Math.max(bottom,y)
  }
  g.bounds=[left-pad,top-pad,right+pad,bottom+pad]
  p.ink.push(g)
  const selection=clip?[clip[0],clip[1],clip[0]+clip[2],clip[1]+clip[3]]:null
  if(g.recipe){
   const {name,controls,spec,tail}=g.recipe
   const params={[controls.path]:path,[controls.size]:g.width,[controls.color]:g.color+tail}
   return edit(p,l,'toolStroke',name,{spec,params,opacity:g.opacity},{selection},g)
  }
  const args={path,brush:tips[g.tip],size:g.width,opacity:g.opacity,color:g.color}
  return edit(p,l,t==='eraser'?'erase':'stroke',t==='eraser'?'橡皮擦':g.tip,args,{selection},g)
 }
 async function saveProject(p,as=false,agent=null){
  if(p.running||p.checking)return
  if(p.panel||gesture){toast('请先结束当前绘制或试画');return}
  return enqueue(p,async()=>{
   const result=await send(agent?'agentSave':as?'saveAs':'save',p,{name:p.name,agent})
   if(!result)return
   Object.assign(p,{unlisted:false,saved:result.saved,path:result.path,fileStamp:result.fileStamp,name:basename(result.path),external:false})
   protection.check(p)
   if(p===current){thumbnail(p);document.title=p.name+' · PhotoMind'}
   library.remember(p)
   updateRecent().catch(printError)
   if(p===current)toast('已保存 · '+result.path.split(/[\\/]/).at(-1))
   return true
  })
 }
 function close(p,force){
  if(output.owner(p)){toast('请先取消图片导出，或等待完成');return}
  if(movieJob?.project===p){toast('请先取消视频导出，或等待导出完成');return}
  if(p.running||p.preparing){activate(p);toast('请先停止本轮创作，再关闭工程。');return}
  if(p.pending||p.checking){toast('编辑仍在处理，完成后即可关闭');return}
  if(!force&&p.panel&&(p.trial||p.calculating)){
   if(current!==p)activate(p)
   toast('请先采用或取消试画')
   return
  }
  if(dirty(p)&&!force){
   modal('保存「'+p.name+'」的修改？','<p>关闭后仍可从原生工程恢复已保存的图层、笔迹和历史记录。</p>',
    `<button data-act="discard:${p.id}">不保存</button>`+ok('saveClose:'+p.id,'保存并关闭'))
   return
  }
  if(p.panel)hidePanel(p)
  const at=tabs.indexOf(p)
  views.keep(p)
  workspace.removed(p)
  clearTimeout(p.protectTimer)
  p.closed=true;removeTabAt(at)
  if(opened.includes(p))opened.splice(opened.indexOf(p),1)
  send('close',p).catch(printError)
  if(current===p)activate(tabs.find(q=>q.id===p.returnTo)||tabs[Math.min(at,tabs.length-1)])
  else{renderHead();if(isSession(current)||current.kind==='directory')renderGallery()}
  releaseFrame(p.frame);p.frame=null;p.layers=null
 }
 function leaving(p){
  views.keep(p)
  if(!p.panel)return
  // Keep just the form, not the previous editor DOM, while this tab is hidden.
  p.panel.scrollOffset=p.panel.querySelector('#techBody').scrollTop
  p.panel.remove()
 }
 function mountPanel(p){
  page.classList.remove('hideSide');page.classList.add('usingTech')
  $('#side').append(p.panel)
  p.panel.querySelector('#techBody').scrollTop=p.panel.scrollOffset||0
 }
 function exportFile(p,format,approval,options={}){
  dialog.close()
  const bundle=format==='bundle',compact=format==='psd8',fmt=bundle||compact?'psd':format
  const psd_depth=compact?8:undefined
  return enqueue(p,async()=>{
   if(approval&&approval!==p.revision)throw Error('画面已变化，请重新导出。')
   if(!approval&&(fmt==='psd'||fmt==='ora')){
    const report=await send('preflight',p,{format:fmt,psd_depth})
    if(current!==p||p.closed)return
    if(!report.ready){
     modal('无法导出 '+fmt.toUpperCase(),report.issues.map(i=>`<p>${esc(i.name||'')} ${esc(i.reason)}</p>`).join(''))
     return
    }
    if(report.merged_layers.length){
     const groups=report.merged_layers.map(g=>`<li>${g.affected.map(l=>esc(l.name)).join('、')}</li>`).join('')
     const result=report.flattened?'将合并为一张平面图。':`导出后保留 ${report.layer_count} 个图层及组。`
     modal(report.flattened?'合并为单层后导出？':'导出时合并部分图层？',`<p>${fmt.toUpperCase()} 无法单独保留下列图层的合成效果。${result}原生工程不受影响。</p><ol class="mergeList">${groups}</ol>`,
      ok('confirmMerge:'+format,'合并并导出'))
     dialog.dataset.revision=p.revision
     p.exportOptions=options
     return
    }
   }
   const {longEdge,quick}=options
   const scale=longEdge/Math.max(p.w,p.h)
   const output_size=options.output_size||(scale?[Math.max(1,Math.round(p.w*scale)),Math.max(1,Math.round(p.h*scale))]:undefined)
   const body={base:p.revision,name:p.name+(compact?'-8bit':''),format:fmt,psd_depth,policy:approval?'merge':'strict',
    asyncJob:true,quick:!!quick,bundle,output_size}
   p.exportTask=output.runJob(p,[p],()=>send(bundle?'deliver':'export',p,body)).then(data=>{
    if(!data)return
    output.remember(format,{longEdge})
    if(!bundle||current!==p||dialog.open||quick){output.complete(data.receipt,p);return}
    modal('Photoshop 文件已导出',`<p class="deliveryPath">${esc(data.folder)}</p>
     <p>16 位 PSD · ${data.count} 个图层及组<br>PNG · 核对原画颜色<br>原生工程 · 保留笔迹和历史</p>
     <div class="row">${output.actions(data.receipt)}</div>
     ${host.photoshop?'<div class="actions">'+ok('openPSD','在 Photoshop 中打开')+'</div>':''}`)
    output.bind(dialog,data.receipt,p)
   }).catch(printError)
  })
 }
 function showExport(p){
  const details=['透明背景','16 位 · 线性 sRGB','分层工程','白色背景','透明背景','合成图像']
  modal('导出「'+p.name+'」',`${output.panel(p)}<p>${p.w} × ${p.h} px · sRGB</p>
   <button class="menuitem" data-act="deliver:bundle">${icon('folder')}交付 Photoshop<i class="spacer"></i><small>PSD、PNG 和原生工程</small></button>
   <button class="menuitem" data-act="videoOptions">${icon('play')}绘画过程视频…<i class="spacer"></i><small>MP4 · 延时回放</small></button>
   <button class="menuitem" data-act="deliver:psd8" title="用于不支持嵌入色彩配置的应用。重新混合半透明图层时颜色可能不同。">${icon('layers')}PSD 兼容版<i class="spacer"></i><small>8 位 · sRGB</small></button><hr><div class="exportFormats">`+
   names.map((n,i)=>`<button class="menuitem" data-act="deliver:${formats[i]}">${icon(i===1||i===2?'layers':'image')}${n}<i class="spacer"></i><small>${details[i]}</small></button>`).join('')+'</div>')
  output.destination(p)
 }

 let movieJob=null
 async function videoOptions(p){
  if(movieJob){dialog.close();toast('已有视频正在导出');return}
  modal('导出绘画过程','<p id="videoWait">正在读取绘画历史…</p>')
  const wait=$('#videoWait')
  try{
   await p.queue
   if(!wait.isConnected||!dialog.open||p.closed)return
   const info=await send('videoInfo',p)
   if(!wait.isConnected||!dialog.open||current!==p)return
   const base=info.elapsedFrames||30*info.fps
   const speeds=info.speeds.map(([n,frames])=>[
    n===1?'auto':n+'x',n===1?(info.elapsedFrames?'原速':'1×'):n+'×',timeLabel(frames/info.fps)
   ])
   const lengths=[['15','15 秒'],['30','30 秒'],['60','60 秒'],['0','完整回放',timeLabel(info.fullFrames/info.fps)]]
   const choices=[[720,'高清'],[1080,'全高清'],[2160,'4K']]
   if(p.w<=3840&&p.h<=3840&&Math.min(p.w,p.h)<=2160)choices.unshift([0,'原画尺寸'])
   const sizes=choices.map(([key,name])=>`<option value="${key}" ${key===1080?'selected':''}>${name}　${info.sizes[key].join(' × ')}</option>`).join('')
   modal('导出绘画过程',`<div class="moviePreview"><canvas></canvas></div>
    <div class="movieCaption"><span>MP4 · H.264 · ${info.fps} fps</span><span>${info.count.toLocaleString()} 步</span></div>
    <div class="movieOptions">
     <label>倍速或时长<button type="button" id="movieDuration" popovertarget="movieRate" aria-haspopup="dialog"></button></label>
     <label>分辨率<select id="movieSize">${sizes}</select></label>
    </div>
    <div id="movieRate" role="dialog" aria-label="视频倍速或时长" popover></div>
    <label class="movieMatte"><input type="color" id="movieColor" value="#ffffff">透明区域底色</label>
    <p id="movieNote" class="note"></p>`,ok('videoStart','导出视频…'))
   const canvas=$('.moviePreview canvas'),matte=$('#movieColor')
   const previous=output.video()
   const size=$('#movieSize')
   if([...size.options].some(o=>o.value===String(previous.resolution)))size.value=previous.resolution
   if(/^#[0-9a-f]{6}$/i.test(previous.background))matte.value=previous.background
   const scale=Math.min(820/p.w,300/p.h)
   canvas.width=Math.max(1,Math.round(p.w*scale));canvas.height=Math.max(1,Math.round(p.h*scale))
   canvas.getContext('2d').drawImage(p.frame,0,0,canvas.width,canvas.height)
   matte.oninput=()=>{canvas.style.backgroundColor=matte.value}
   matte.oninput()
   const length=$('#movieDuration')
   const describe=bindRatePicker(length,$('#movieRate'),['倍速','时长'])
   const saved=previous.speed===1?'auto':previous.speed?previous.speed+'x':String(previous.duration)
   const found=[...speeds,...lengths].some(s=>s[0]===saved)
   describe(speeds.length?[speeds,lengths]:[lengths],found?saved:info.creationFrames?'auto':'30')
   length.onchange=()=>{
    describe()
    const speed=speeds.find(row=>row[0]===length.value)
    if(speed){
     const basis=info.elapsedFrames?'创作用时 '+timeLabel(base/info.fps):'无计时，按 30 秒估算'
     $('#movieNote').textContent=basis+' · 成片 '+speed[2]+'，按顺序均匀播放笔触。'
     return
    }
    const seconds=+length.value
    const detail=seconds?
     info.count>(seconds-2)*info.fps?'按顺序压缩绘画过程。':'按时长均匀展示每一步。':
     info.marks?'每笔一帧，复合编辑按一步播放。':'每次编辑一帧。'
    $('#movieNote').textContent=detail+'片尾展示成稿 2 秒。'
   }
   length.onchange()
   dialog.dataset.revision=info.revision
  }catch(err){if(wait.isConnected)wait.textContent=err.message}
 }
 async function videoStart(p,quick=null){
  if(movieJob){toast('已有视频正在导出');return}
  if(!quick&&!$('#movieDuration'))return
  const duration=quick?null:$('#movieDuration').value
  const options=quick?{duration:quick.duration,speed:quick.speed,resolution:quick.resolution,background:quick.background}:
   {...(duration==='auto'?{speed:1}:duration.endsWith('x')?{speed:parseFloat(duration)}:{duration:+duration}),
    resolution:+$('#movieSize').value,background:$('#movieColor').value}
  const body={format:'mp4',name:p.name+'-绘画过程',...options,quick:!!quick}
  const base=quick?p.revision:dialog.dataset.revision
  const job=movieJob={project:p}
  dialog.close()
  try{
   if(p.revision!==base||p.closed||p.pending)throw Error('画布已变化，请重新导出。')
   const state=await send('export',p,body)
   if(!state){movieJob=null;return}
   $('#movieProgress')?.remove()
   const box=document.createElement('aside')
   box.id='movieProgress'
   box.innerHTML=`<div class="row"><span class="cut"></span><i class="spacer"></i><button>取消</button></div><progress max="100" value="0" aria-label="导出视频"></progress>`
   document.body.append(box)
   const cancel=box.querySelector('button'),label=box.querySelector('span'),progress=box.querySelector('progress')
   cancel.onclick=async()=>{
    if(movieJob!==job)return
    cancel.disabled=true;cancel.textContent='正在取消…'
    try{await send('videoCancel',p)}catch(err){printError(err)}
   }
   const update=async result=>{
    if(movieJob!==job)return
    if(result.status==='running'){
     progress.value=result.percent
     label.textContent='导出视频 · '+result.percent+'%　'+p.name
     setTimeout(()=>send('videoStatus',p).then(update).catch(err=>update({status:'error',message:err.message})),250)
     return
    }
    movieJob=null
    if(result.status==='cancelled'){box.remove();toast('已取消视频导出');return}
    if(result.status==='done'){output.remember('mp4',options);box.remove();output.complete(result.receipt,p,'movieProgress');return}
    box.innerHTML=`<div class="row" role="status"><span class="movieError"></span><i class="spacer"></i><button class="square" aria-label="关闭">${icon('close',14)}</button></div>`
    box.querySelector('span').textContent=result.message
    box.querySelector('.square').onclick=()=>box.remove()
    const retry=document.createElement('button')
    retry.textContent='重试';retry.onclick=()=>{box.remove();videoOptions(p)}
    box.querySelector('.row').append(retry)
   }
   update(state)
  }catch(err){movieJob=null;printError(err)}
 }
 async function play(p,edits=false){
  if(p.checking||p.panel||p.replaying||$('#replay'))return
  p.replaying=true
  try{
   await p.queue
   const original=await during('正在读取笔迹…',async()=>{
    // A sample may have been saved, edited by an Agent and reloaded in place.
    // Only the exact bundled revision can use its precomputed mark stream.
    const tape=replays.find(row=>row.revision===p.revision)
    if(tape){
     const response=await fetch(tape.url)
     if(!response.ok)throw Error('原始回放文件未能读取')
     return await response.json()
    }
    const track=await send('timeline',p)
    return track.count?{...track,native:true}:null
   })
   if(p===current&&!p.closed)replay(edits,original)
   else if(original?.native)endReplay(p)
  }catch(e){printError(e)}
  finally{p.replaying=false}
 }
 const endReplay=p=>{if(!p.closed)send('endReplay',p).catch(()=>{})}
 // Native renders share the editing worker. Drop intermediate slider targets
 // before they enter its queue, even while switching tracks or closing the player.
 const pendingFrames=new WeakMap()
 async function showFrame(cmd,p,canvas,args,valid){
  const pending=pendingFrames.get(canvas)
  if(pending)await pending.catch(()=>{})
  if(!valid())return
  const displayed=!!(args.viewport&&p.frame&&!p.ink.length&&!p.trial)
  const task=send(cmd,p,{...args,displayed},null,()=>valid()?canvas:false)
  pendingFrames.set(canvas,task)
  let data
  try{data=await task}
  finally{if(pendingFrames.get(canvas)===task)pendingFrames.delete(canvas)}
  if(!valid())return
  return finishFrame(p,canvas,data)
 }
 function finishFrame(p,canvas,data){
  if(data.displayed){
   // Scale only after the editable image has been composited at full resolution.
   const scale=Math.min(1,1152/Math.max(p.w,p.h))
   canvas.width=Math.max(1,Math.round(p.w*scale))
   canvas.height=Math.max(1,Math.round(p.h*scale))
   canvas.getContext('2d').drawImage(p.frame,0,0,canvas.width,canvas.height)
  }
  canvas.mark=data.focus;canvas.extent=data.size;return data.label
 }
 function galleryPlayer(tape,canvas){
  const worker=new Worker('replay-worker.js')
  let seq=0,request
  worker.postMessage({tape})
  worker.onmessage=({data:{id,label,frame,error,loaded,mark}})=>{
   try{
    if(request?.id!==id||!request.valid())return
    if(error){request.reject(Error(error));return}
    if(loaded!=null)canvas.dataset.loaded=loaded
    canvas.mark=mark
    if(canvas.width!==frame.width||canvas.height!==frame.height){
     canvas.width=frame.width;canvas.height=frame.height
    }
    const ctx=canvas.getContext('2d')
    ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(frame,0,0)
    request.resolve(label)
   }finally{frame?.close()}
  }
  worker.onerror=e=>request?.reject(Error(e.message))
  const seek=(index,valid)=>new Promise((resolve,reject)=>{
   request?.resolve()
   request={id:++seq,resolve,reject,valid}
   worker.postMessage({index,id:request.id})
  })
  seek.dispose=()=>{request?.resolve();request=null;worker.terminate()}
  return seek
 }
 // Forward playback owns a short queue. Each block starts with a complete
 // viewport and can be discarded independently on seek, pause or tab change.
 function showMark(p,canvas,tape){
  const direct=(index,valid)=>showFrame('frame',p,canvas,{index,resume:true,viewport:true},valid)
  if(!tape?.ahead)return direct
  const blocks=[]
  let epoch=0,pending=null,first=0,through=0,bytes=0,retryAt=0
  function clear(){
   epoch++;first=through=bytes=retryAt=blocks.length=0
   pending=null
  }
  function discardBefore(index){
   while(blocks.length&&blocks[0].end<index)bytes-=blocks.shift().words?.byteLength||0
  }
  function fill(){
   // One speculative read at a time. Leave room for the largest possible
   // keyframe and patch payload, even for projects with very large marks.
   const last=blocks.at(-1)
   const index=last?last.end+1:first
   if(pending||index>through||index<retryAt||blocks.length>=6||bytes>=20*1024*1024)return
   const version=epoch,ahead=Math.min(2048,through-first,tape.count-index)
   const displayed=!!(p.frame&&!p.ink.length&&!p.trial)
   const read=send('frame',p,{index,resume:true,viewport:true,displayed,ahead},null,
    ()=>epoch===version?queuedPixels:false)
   pending=read.then(data=>{
    if(version!==epoch)return
    pending=null
    const end=index+(data.steps?.length||0)
    if(end>=first){
     blocks.push({data,at:index,end,offset:0,words:data.words})
     bytes+=data.words?.byteLength||0
    }
    // Do not speculate through an unindexed/unsupported layer one frame at a time.
    if(data.steps?.length)fill()
    else if(ahead)retryAt=index+Math.min(64,ahead)
   }).catch(()=>{if(epoch===version)pending=null})
  }
  async function show(index,valid){
   discardBefore(index)
   if(!blocks.length&&pending&&index>=first&&index<=through)await pending
   if(!valid())return
   discardBefore(index)
   const block=blocks[0]
   if(!block||index<block.at||index>block.end){
    if(block||pending)clear()
    return direct(index,valid)
   }
   const {data,words}=block
   if(data.displayed)return finishFrame(p,canvas,data)
   const [w,h]=data.image
   const full=!block.image||canvas.width!==w||canvas.height!==h
   if(!block.image){
    block.image=new ImageData(new Uint8ClampedArray(words.buffer,0,w*h*4),w,h)
    block.offset=w*h
   }
   // Absolute runs replace pixels in an unpremultiplied ImageData, never
   // read back the screen. A delayed tick applies every intervening stroke.
   let pos=block.offset,left=w,right=0,top=h,bottom=0
   while(block.at<index){
    const end=pos+1+words[pos]
    pos++
    if(end>words.length)throw Error('回放数据不完整')
    while(pos<end){
     const dest=words[pos++],n=words[pos++]
     if(!n||pos+n>end||dest+n>w*h)throw Error('无效的回放区域')
     words.copyWithin(dest,pos,pos+n)
     pos+=n
     if(!full){
      const row=Math.floor(dest/w),last=Math.floor((dest+n-1)/w)
      top=Math.min(top,row);bottom=Math.max(bottom,last+1)
      left=Math.min(left,row===last?dest%w:0)
      right=Math.max(right,row===last?dest%w+n:w)
     }
    }
    block.at++
   }
   block.offset=pos
   if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h}
   const ctx=canvas.getContext('2d')
   if(full)ctx.putImageData(block.image,0,0)
   else if(bottom>top)ctx.putImageData(block.image,0,0,left,top,right-left,bottom-top)
   const item=data.steps?.[data.steps.length-1-(block.end-index)]
   canvas.mark=item?item[1]:data.focus
   canvas.extent=data.size
   return item?item[0]:data.label
  }
  show.prepare=(index,ahead)=>{
   first=index;through=Math.min(tape.count,index+ahead)
   discardBefore(index);fill()
  }
  show.clear=clear
  return show
 }
 const historyFrame=(p,c,revision,valid)=>showFrame('historyFrame',p,c,{revision,viewport:!!c.closest('#replay')},valid)
 function status(p){
  if(p.refreshTask){
   const percent=p.refreshTask.percent
   return `<button data-act="cancelReload" title="取消读取，保留当前画面">${icon('lock',13)}正在同步${typeof percent==='number'?' '+percent+'%':''}　取消</button>`
  }
  if(p.checking)return icon('lock',13)+'已锁定'
  if(p.writer)return `<button data-act="follow:${p.writer}" title="切换到实时画布">${icon('lock',13)}已锁定</button>`
  if(p.running){
   if(!p.liveFrame)return '等待画面更新'
   const label=p.showOriginal?'原稿 · 返回实时预览':p.liveCount.toLocaleString('zh-CN')+' 个绘制动作 · 对比原稿'
   return `<button data-act="agentCompare" title="切换原稿与实时预览  \\" aria-pressed="${!!p.showOriginal}">${label}</button>`
  }
  if(p.external)return '<button class="external" data-act="resolve">磁盘版本已变化</button>'
  if(p.pending)return '正在处理…'
  return `${protection.status(p)}${p.layers.reduce((n,l)=>n+l.count,0).toLocaleString('zh-CN')} 个绘制动作　·　${p.index+1} / ${p.history.length} 版本`
 }
 function reportExternal(p){
  modal('磁盘上的工程有变化',dirty(p)?
   '<p>本地仍有修改。另存一份副本后，可重新打开原工程查看其他人的修改。</p>':
   '<p>磁盘上的版本已变化，重新读取会保留文件里的原生笔迹和历史。</p>',
   ok(dirty(p)?'saveAs':'reload',dirty(p)?'另存本地副本':'读取磁盘版本'))
 }
 async function reload(p){
  if(!idle(p)||p.panel||dirty(p)||p.writer)return
  p.checking=true
  const task=p.refreshTask={cancel:false}
  liveUI.syncLock(p)
  try{
   let data=await send('reload',p,{backgroundOpen:true})
   while(data.opening){
    if(task.cancel){
     await send('reloadCancel',p)
     p.external=true
     p.deferRefresh=true
     return
    }
    task.percent=data.percent
    if(current===p)renderStatus()
    await new Promise(done=>setTimeout(done,current===p?55:200))
    if(!task.cancel)data=await send('reloadPoll',p)
   }
   if(data.revision!==p.revision&&data.history.some(h=>h.revision===p.revision))
    p.lastAgentChange=[p.revision,data.revision]
   try{await display(p,data)}
   catch{await display(p,await send('sync',p))}
   p.external=false;p.rect=null;p.deferRefresh=false
   repaint(p)
   thumbnail(p);library.remember(p)
   if(p===current)toast('已同步磁盘版本 · '+p.history[p.index].label)
  }catch(e){
   p.external=true;p.deferRefresh=true
   throw e
  }finally{
   p.checking=false;p.refreshTask=null
   liveUI.syncLock(p)
   if(p===current)renderStatus()
  }
 }
 function poll(handover=false){
  const p=current
  if(p?.pollTask)return p.pollTask
  if(p.running||p.preparing||p.writer||document.hidden||!p.native||!p.path||p.panel||!idle(p)||$('#replay')||dialog.open)return
  // Lock the transition only when a real writer is handing the file back.
  // An unchanged file check on the regular timer must never interrupt a pen.
  if(handover===true){p.checking=true;p.deferRefresh=false;liveUI.syncLock(p)}
  return p.pollTask=(async()=>{
   try{
    const state=await send('status',p)
    if(p.refreshTask)return
    p.checking=false
    if(current!==p||p.closed||p.writer||!idle(p)||p.panel||$('#replay')||dialog.open)return
    if(state.changed&&!state.conflict&&!state.missing&&!dirty(p)&&!p.deferRefresh){
     await reload(p)
    }else if(!!p.external!==state.changed){
     p.external=state.changed
     if(!p.external)p.deferRefresh=false
     renderStatus()
    }
   }catch(e){
    if(p===current){p.external=true;renderStatus();if(handover===true)printError(e)}
   }finally{
    p.pollTask=null
    if(!p.refreshTask)p.checking=false
    if(handover===true){liveUI.syncLock(p);if(current===p)renderStatus()}
   }
  })()
 }
 const config=p=>({mcpServers:{photomind:{command:host.python,
  args:['-I','-B','-X','utf8','-m','impasto','mcp','--root',folder(p)]}}})
 const clientNames={codex:'Codex',claude:'Claude Code',agy:'Google Antigravity'}
 const canLaunch=name=>(host.clients||[]).some(key=>clientNames[key]===name&&(key!=='agy'||method==='cli'))
 function cliBrief(p){
  const quote=s=>"'"+s.replaceAll("'","''")+"'"
  const cmd='& '+quote(host.python)+' -I -B -X utf8 -m impasto '
  const project=p?.path
  return '# '+(project?'修改前核对工程版本 revision。':'用 PhotoMind 绘画。new 作品名 宽 高 --agent 客户端名 可自动分目录，沿用返回的 project。')+'\n'+
   cmd+(project?'info '+quote(project):'--help')
 }
 function configText(p,client){
  const cfg=config(p)
  if(client==='codex'){
   const {command,args}=cfg.mcpServers.photomind
   return '[mcp_servers.photomind]\ncommand = '+JSON.stringify(command)+'\nargs = '+JSON.stringify(args)
  }
  return JSON.stringify(cfg,null,2)
 }
 async function openClient(p,client,el){
  if(!idle(p)||p.external||dirty(p)){dialog.close();toast('请先同步或保存当前工程');return}
  el.disabled=true
  try{
   await send('openClient',p,{client,model:agentModel(clientNames[client]),mcp:$('#shareMethod').value==='mcp',brief:$('#copyText').value})
   dialog.close()
   toast('已复制交接指令，在 '+clientNames[client]+' 中粘贴后确认发送')
  }catch(e){el.disabled=false;$('#shareNote').textContent=e.message}
 }
 function handoff(p){
  if(!idle(p)){toast('请等当前编辑完成后再交接');return}
  if(p.external){reportExternal(p);return}
  if(!p.path||dirty(p)){
   const group=agents.includes(provider)?provider:'其他 Agent'
   modal('交给 Agent',p.path?'<p>保存当前版本后继续交接。</p>':
    '<p>新工程位置</p><div class="readPath">'+esc(host.workspace+'\\'+group)+'</div>',
    (p.path?'':'<button data-act="saveShare:pick">选择位置…</button>')+ok('saveShare','保存并继续'))
   return
  }
  const title=p.path.split(/[\\/]/).at(-1)
  const layer=p.layers.find(l=>l.id===p.sel)
  const view={project:title,revision:p.revision,size:[p.w,p.h]}
  if(p.history[p.index]?.label)view.version=p.history[p.index].label.slice(0,80)
  if(p.rect)view.box=clip(p)
  const guide=read('guide',baseGuide).trim()
  const context=['PhotoMind '+JSON.stringify(view),
   layer&&'选中层 '+JSON.stringify(layer.name.slice(0,48))+' · '+layer.ref,
   p.rect&&'仅改选区时，apply 的 within 取上述 box。'].filter(Boolean).join('\n')
  const summary=[title,layer&&layer.name,p.rect&&`选区 ${p.rect[2]} × ${p.rect[3]} px`].filter(Boolean).join(' · ')
  const supported=(host.clients||[]).filter(k=>clientNames[k])
  const target=provider?supported.find(k=>clientNames[k]===provider):supported.find(k=>k==='codex')??supported[0]
  const agent=provider==='Codex'||(!provider&&target==='codex')?'codex':'json'
  const launch=target?ok('openClient:'+target,'复制并打开 '+clientNames[target]):''
  modal('交给 Agent',`<p>工作目录 · ${esc(folder(p))}</p>
   <label class="row">接入方式<select id="shareMethod"><option value="cli">CLI</option><option value="mcp">MCP</option></select></label>
   <div class="briefHead"><label for="briefTask">编辑任务</label><i class="spacer"></i>${guide?'<button data-act="appendGuide" aria-pressed="false">附加工程约定</button>':''}</div>
   <textarea class="field handoff" id="briefTask" placeholder="希望 Agent 修改哪些地方？">${esc(p.cmd||'')}</textarea>
   <details class="mcp" id="shareOriginal"><summary>交接原文 <span title="${esc(summary)}">${esc(summary)}</span></summary>
    <textarea id="copyText" class="field" readonly aria-label="将复制的完整交接指令"></textarea>
   </details>
   <details class="mcp" id="shareMcp"><summary>本机 MCP 配置</summary>
   <label class="row">格式<select id="clientFormat"><option value="json">通用 JSON</option><option value="codex">Codex · TOML</option></select></label>
   <textarea class="field" id="config" readonly>${esc(configText(p,agent))}</textarea>
   <button data-act="copyConfig" class="chip">复制配置</button></details>
   <p id="shareNote"></p>`,
   launch?'<button data-act="copyText">仅复制指令</button>'+launch:ok('copyText','复制交接指令'))
  const task=$('#briefTask'),add=$('[data-act="appendGuide"]')
  const transport=$('#shareMethod')
  transport.value=method
  const update=()=>{
   const full=add?.getAttribute('aria-pressed')==='true'
   const cli=transport.value==='cli'
   const allowLaunch=!!target&&(cli||target!=='agy')
   const launchButton=dialog.querySelector('[data-act^="openClient:"]')
   if(launchButton)launchButton.hidden=!allowLaunch
   const copy=dialog.querySelector('[data-act="copyText"]')
   copy.classList.toggle('primary',!allowLaunch)
   copy.textContent=allowLaunch?'仅复制指令':'复制交接指令'
   $('#shareMcp').hidden=cli
   const model=allowLaunch&&agentModel(clientNames[target])
   $('#shareNote').textContent=(model?'模型 · '+model+'。':'')+(cli?'指令包含本机绘画命令。':allowLaunch?'本次启动会附带 MCP 配置。':'先在客户端配置 MCP。')+
    '复制后粘贴到'+(provider||' Agent ')+'，确认后发送。'
   $('#copyText').value=[task.value.trim(),context,cli&&cliBrief(p),full&&guide].filter(Boolean).join('\n')
  }
  transport.onchange=update
  task.oninput=update
  if(add)add.onclick=()=>{
   const include=add.getAttribute('aria-pressed')==='false'
   add.setAttribute('aria-pressed',String(include))
   add.textContent=include?'✓ 已附加工程约定':'附加工程约定'
   update()
  }
  update()
  if(!task.value)task.focus()
  $('#clientFormat').value=agent
  $('#clientFormat').onchange=e=>{$('#config').value=configText(p,e.target.value)}
 }
 function options(){
  return `<i class="line"></i><button data-act="paintPanel" class="paintButton">${icon('strokes',16)}自动铺笔</button>
   <button data-act="toolShelf" title="${esc(keymap.title('toolShelf','工具库'))}">工具库</button>`
 }
 function sizeItems(){
  return item('resize:image','image','图像大小…',keymap.hint('resize:image'))+
   item('resize:canvas','canvas','画布大小…',keymap.hint('resize:canvas'))
 }
 function resizeDialog(p,mode){
  if(!idle(p)||p.running||p.preparing)return toast('请等本次编辑完成后再调整尺寸。')
  const scale=mode==='image',title=scale?'图像大小':'画布大小'
  const anchors=['top-left','top','top-right','left','center','right','bottom-left','bottom','bottom-right']
  const directions=['左上','上','右上','左','中心','右','左下','下','右下']
  const numeric=(id,name,value,max=8192)=>input(id,name,value,'number',`min="1" max="${max}" step="1" required`)
  modal(title,`<section class="resizeForm">
   <div class="resizePreview"><canvas width="840" height="234"></canvas></div>
   <div class="resizeSummary"><span>原图　${p.w} × ${p.h} px</span><span id="paperSize"></span></div>
   <div class="row">${numeric('resizeW','宽度 · px',p.w)}${numeric('resizeH','高度 · px',p.h)}</div>`+
   (scale?`<label class="lockRatio"><input type="checkbox" id="resizeLock" checked>保持宽高比</label>
    ${numeric('resizePpi','打印分辨率 · 像素/英寸',p.ppi,12000)}`:
    `<div class="resizeAlign"><div><strong>定位</strong><p>选择保持不动的位置</p></div>
     <div class="anchors" role="group" aria-label="画布定位">${anchors.map((a,i)=>`<button type="button" data-anchor="${a}" title="${directions[i]}" aria-label="${directions[i]}" aria-pressed="${i===4}"></button>`).join('')}</div>
    </div>`)+
   '<p id="resizeNote" aria-live="polite"></p></section>',ok('applySize','应用'))
  dialog.dataset.base=p.revision
  const w=$('#resizeW'),h=$('#resizeH'),ppi=$('#resizePpi'),note=$('#resizeNote')
  const apply=dialog.querySelector('[data-act=applySize]'),pad=$$('.anchors [data-anchor]')
  const preview=dialog.querySelector('canvas'),ctx=preview.getContext('2d')
  let anchor=4
  function sync(e){
   if(scale&&$('#resizeLock').checked){
    if(e?.target===h&&+h.value>0)w.value=Math.max(1,Math.round(+h.value*p.w/p.h))
    else if((e?.target===w||e?.target===$('#resizeLock'))&&+w.value>0)h.value=Math.max(1,Math.round(+w.value*p.h/p.w))
   }
   const width=+w.value,height=+h.value,dpi=scale?+ppi.value:p.ppi
   const same=width===p.w&&height===p.h
   const sizeOK=valid(width,height),ppiOK=Number.isInteger(dpi)&&dpi>=1&&dpi<=12000
   apply.disabled=!sizeOK||!ppiOK||same&&dpi===p.ppi
   apply.values={mode,width,height,anchor:anchors[anchor],ppi:dpi}
   note.classList.toggle('warning',!sizeOK||!ppiOK||(!scale&&(width<p.w||height<p.h)))
   note.textContent=!sizeOK?'单边 1–8192 整数像素，总计不超过 1600 万像素。':!ppiOK?'打印分辨率需为 1–12000 整数。':
    scale?(same?'只改打印分辨率会保留原图像素。':'按新尺寸重绘笔迹，保留图层和蒙版。'):(width<p.w||height<p.h?'边界外的笔迹将被隐藏，可撤销。':'原画不缩放，空白区域保持透明。')
   $('#paperSize').textContent=sizeOK&&ppiOK?`${(width*25.4/dpi).toFixed(1)} × ${(height*25.4/dpi).toFixed(1)} mm`:''
   if(!sizeOK)return
   const ax=anchor%3,ay=Math.floor(anchor/3)
   pad.forEach((button,i)=>{
    const col=i%3-ax,row=Math.floor(i/3)-ay
    button.setAttribute('aria-pressed',i===anchor)
    button.textContent=Math.max(Math.abs(col),Math.abs(row))>1?'':['↖','↑','↗','←','●','→','↙','↓','↘'][4+col+row*3]
   })
   const oldW=scale?width:p.w,oldH=scale?height:p.h
   const dx=Math.trunc((width-oldW)*ax/2),dy=Math.trunc((height-oldH)*ay/2)
   const a=Math.min(0,dx),b=Math.min(0,dy)
   const spanW=Math.max(width,dx+oldW)-a,spanH=Math.max(height,dy+oldH)-b
   const z=Math.min((preview.width-32)/spanW,(preview.height-28)/spanH)
   const x=(preview.width-spanW*z)/2-a*z,y=(preview.height-spanH*z)/2-b*z
   ctx.clearRect(0,0,preview.width,preview.height)
   ctx.globalAlpha=.22
   ctx.drawImage(p.frame,x+dx*z,y+dy*z,oldW*z,oldH*z)
   ctx.globalAlpha=1
   ctx.save();ctx.beginPath();ctx.rect(x,y,width*z,height*z);ctx.clip()
   ctx.clearRect(x,y,width*z,height*z)
   ctx.drawImage(p.frame,x+dx*z,y+dy*z,oldW*z,oldH*z)
   ctx.restore()
   ctx.lineWidth=3;ctx.strokeStyle=getComputedStyle(dialog).getPropertyValue('--accent')
   ctx.strokeRect(x,y,width*z,height*z)
  }
  w.oninput=h.oninput=sync
  if(ppi){ppi.oninput=sync;$('#resizeLock').onchange=sync}
  pad.forEach((button,i)=>button.onclick=()=>{anchor=i;sync()})
  sync();w.select()
 }
 function menuItems(){
  return item('save','save','保存工程',keymap.hint('save'))+item('saveAs','copy','另存为…',keymap.hint('saveAs'))+
   item('handoff','link','交给 Agent')+'<hr>'+sizeItems()+'<hr>'
 }
 const layerTitle=l=>`<span style="padding-left:${Math.min(l.depth,4)*10}px">${l.group?icon('folder',14):l.clip?'↳ ':''}${esc(l.name)}</span>`
 const properties=l=>`<div class="row">${l.group?'图层组':l.adjustment?'调整图层':'绘制动作'}<span>${l.group||l.adjustment?'':l.count.toLocaleString('zh-CN')}</span></div>
  <div class="row">图层蒙版 <span>${l.masked?'已启用':'无'}</span></div>`

 const oilTips={'loaded_oil':'厚涂油彩','filbert':'榛形笔','wet_oil':'湿油彩','dry_knife':'干刮刀','gouache':'水粉','dry':'干刷','wash':'水彩','charcoal':'炭笔','flat':'扁头笔'}
 function defaultParams(p){
  const short=Math.min(p.w,p.h)
  const sizes=[Math.max(12,Math.round(short*.055)),Math.max(6,Math.round(short*.024)),Math.max(2,Math.round(short*.011))]
  return {sizes,brush:'loaded_oil',threshold:8,budget:clamp(Math.round(p.w*p.h/20000)*100,500,8000),protect:.65,variation:.055,direction:0,seed:17}
 }
 function autoFields(p){
  const values=p.oil||defaultParams(p)
  const number=(id,name,min,max,step=1)=>input(id,name,values[id],'number',`min="${min}" max="${max}" step="${step}" required`)
  return `<label>画笔<select id="oilTip">${Object.entries(oilTips).map(([key,name])=>`<option value="${key}" ${values.brush===key?'selected':''}>${name}</option>`).join('')}</select></label>
   <fieldset><legend>笔径 · px</legend><div class="row">${values.sizes.map((n,i)=>input('diameter'+i,['粗','中','细'][i],n,'number','min="1" max="512" required')).join('')}</div></fieldset>
   <div class="row">${number('budget','笔数上限',1,100000)}${number('threshold','补笔阈值',0,255)}</div>
   <p>先铺大色块，再用细笔补色差和空隙。阈值越高，补笔越少。</p>
   <label>作用范围<select id="area">
   <option value="whole">整幅画布</option>
   <option value="box" ${p.rect?'selected':'disabled'}>仅选区</option>
   <option value="focus" ${p.rect?'':'disabled'}>最细一档仅画选区</option></select></label>
   ${p.rect?'':'<p>先用矩形选区工具框选，可限制铺笔范围。</p>'}
   <details><summary>更多选项</summary>
   <div class="row">${number('protect','细节保护',0,1,.01)}${number('variation','颜色变化',0,1,.005)}</div>
   <div class="row">${number('direction','平坦处角度 °',-360,360)}${number('seed','随机种子',0,4294967295)}</div>
   </details><button type="button" data-act="savePreset" class="storeRecipe">${icon('save',15)}存为工具…</button>`
 }
 function autoParams(p){
  for(const el of $$('#techBody input[type=number]'))if(!el.reportValidity())throw Error('请检查参数范围')
  const sizes=[0,1,2].map(i=>+$('#diameter'+i).value)
  if(!(sizes[0]>sizes[1]&&sizes[1]>sizes[2]))throw Error('请让粗、中、细三档笔径依次变小')
  const oil={brush:$('#oilTip').value,sizes}
  for(const id of ['budget','threshold','protect','variation','direction','seed'])oil[id]=+$('#'+id).value
  p.oil=oil
  const scope=$('#area').value
  return scope==='whole'?oil:{...oil,[scope]:clip(p)}
 }
 function resetTrial(p,redraw=true){
  if(!p.trial)return
  const trial=p.trial
  p.trial=null;p.showTrial=false
  if(trial.image!==p.frame)releaseFrame(trial.image)
  send('discard',p,{ticket:trial.ticket}).catch(()=>{})
  if(redraw&&current===p)draw(p,$('#art'))
 }
 function refreshButtons(p,notice=''){
  const node=p.panel
  if(!node)return
  node.querySelector('#techMessage').textContent=notice
  node.querySelector('#techCompare').hidden=!p.trial
  node.querySelector('#techCompare input').checked=!!p.showTrial
  node.querySelector('#applyTrial').disabled=!p.trial||p.calculating
  const rerun=node.querySelector('#tryTrial')
  rerun.disabled=!!p.calculating
  rerun.textContent=p.calculating?'试画中…':p.trial?'重新试画':'试画'
 }
 function hidePanel(p){
  if(!p.panel||p.accepting)return
  p.panel.remove()
  p.panel=null;p.recipe=null;p.collectPath=false;p.panelSeq++;p.calculating=false
  resetTrial(p,false)
  if(p===current){
   page.classList.remove('usingTech')
   page.classList.toggle('hideSide',!showSide)
   refresh()
  }
 }
 function showPanel(p,entry=null){
  if(!idle(p)){toast('正在处理当前编辑');return}
  if(p.panel)hidePanel(p)
  if(focus){focus=false;page.classList.remove('focus')}
  p.panelSeq=(p.panelSeq||0)+1
  const panel=p.panel=document.createElement('section')
  panel.id='techPanel'
  panel.innerHTML=`<div class="tabs2">
   <button data-act="toolShelf">${icon('back',15)} 工具库</button>
   <button class="${active(!entry)}" data-act="paintPanel">自动铺笔</button>
   <i class="spacer"></i>${btn('cancelTrial','close','关闭试画  Esc','square',16)}</div>
   <div id="techBody">${entry?'':autoFields(p)}</div>
   <div class="techFoot"><p id="techMessage" role="status"></p><label id="techCompare" hidden><input type="checkbox" checked>预览效果<kbd>\\</kbd></label>
   <div class="row"><button data-act="cancelTrial">取消</button><i class="spacer"></i>
   <button id="tryTrial" data-act="tryTrial">试画</button><button class="primary" id="applyTrial" data-act="applyTrial" disabled>采用</button></div></div>`
  mountPanel(p)
  panel.oninput=e=>{
   if(e.target.closest('#techCompare')){
    p.showTrial=e.target.checked;draw(p,$('#art'));return
   }
   if(e.target.closest('#techBody')){
    if(p.recipe)photoMindTools.syncSwatch(e.target)
    p.panelSeq++;p.calculating=false;resetTrial(p);refreshButtons(p)
   }
  }
  if(entry)showTool(p,entry)
  refreshButtons(p);layout()
 }
 function isPen(r){
  const keys=r?.penControls
  return !!keys&&r.required.every(k=>k===keys.path)&&Number.isFinite(r.defaults[keys.size])&&
   /^#[a-f0-9]{6}([a-f0-9]{2})?$/i.test(r.defaults[keys.color])
 }
 function brushPicker(el,p){
  const selected=p.pen&&tool==='pen'?null:tip
  const groups=new Map()
  desktopBrushes.forEach(([name,key,group],i)=>{
   if(!groups.has(group))groups.set(group,[])
   const picked=name===selected
   groups.get(group).push(`<button data-act="brush:${i}" data-keyword="${esc(key)}" class="${active(picked)}" aria-pressed="${picked}" title="${esc(key)}">
    <span>${esc(name)}</span><img decoding="async" src="brushes/${encodeURIComponent(key)}.webp" width="152" height="37" alt="">${picked?icon('check',15):''}
   </button>`)
  })
  const sections=[...groups].map(([label,rows])=>`<section><h4>${esc(label)}</h4>${rows.join('')}</section>`)
  menu(el,`<div class="brushMenu">
   <label class="brushSearch"><input type="search" placeholder="搜索画笔" aria-label="搜索画笔" autocomplete="off"><small>${brush} px</small></label>
   <div class="brushList">${tool==='pen'?recentPens(p):''}${sections.join('')}<p hidden>没有匹配的画笔</p></div></div>`)
  const list=$('.brushList'),input=$('.brushSearch input')
  const rows=[...list.querySelectorAll('button:not(.penLibrary)')]
  const search=rows.map(row=>(row.textContent+' '+(row.dataset.keyword||'').replaceAll('_',' ')).toLowerCase())
  input.oninput=()=>{
   const query=input.value.trim().toLowerCase().replaceAll('_',' ').split(/\s+/)
   rows.forEach((row,i)=>row.hidden=!query.every(q=>search[i].includes(q)))
   for(const section of list.querySelectorAll('section'))section.hidden=!section.querySelector('button:not([hidden])')
   list.querySelector('p').hidden=rows.some(row=>!row.hidden)
   list.scrollTop=0
  }
  input.onkeydown=e=>{
   if(e.isComposing)return
   const first=rows.find(row=>!row.hidden)
   if(e.key==='Enter'){e.preventDefault();first?.click()}
   else if(e.key==='ArrowDown'){e.preventDefault();first?.focus()}
  }
  list.onkeydown=e=>{
   if(!['ArrowUp','ArrowDown'].includes(e.key))return
   e.preventDefault()
   const visible=rows.filter(row=>!row.hidden)
   const index=visible.indexOf(e.target)+(e.key==='ArrowDown'?1:-1)
   if(index<0)input.focus()
   else visible[index]?.focus()
  }
  input.focus({preventScroll:true})
  list.querySelector('.active')?.scrollIntoView({block:'nearest'})
 }
 function recentPens(p){
  const link='<button class="penLibrary" data-act="library">'+icon('folder',15)+'<span>从已保存的工具选择…</span></button>'
  return (p.pens||[]).map((r,i)=>{
   const picked=p.pen===r
   return '<button class="savedPen '+active(picked)+'" data-act="pickSaved:'+i+'" aria-pressed="'+picked+'">'+
    '<i style="background:'+r.color+'"></i><span>'+esc(r.name)+'</span>'+
    (picked?icon('check',15):'')+'</button>'
  }).join('')+link+'<hr>'
 }
 function takeBrush(p,r=p.recipe,params){
  if(!isPen(r))return
  const controls=r.penControls
  const defaults={...r.defaults,...params}
  delete defaults[controls.path]
  const color=defaults[controls.color],width=defaults[controls.size]
  if(!/^#[a-f0-9]{6}([a-f0-9]{2})?$/i.test(color)||!Number.isFinite(width)||width<1||width>500)
   throw Error('请选择色板中的颜色和 1 到 500 像素的笔径。')
  const raw=r.actions.length===1?r.actions[0].opacity:1
  const opacity=String(raw).startsWith('@')?defaults[raw.slice(1)]:raw
  const pen={name:r.name,id:r.id,spec:{actions:r.actions,defaults},controls,color:color.slice(0,7),tail:color.slice(7),
    plugin:r.plugin,version:r.version,width,amount:clamp(Math.round(100*(Number.isFinite(opacity)?opacity:1)),1,100)}
  selectPen(p,pen)
 }
 function selectPen(p,pen){
  p.pen=pen
  p.pens=[pen,...(p.pens||[]).filter(item=>item.id!==pen.id)].slice(0,4)
  if(p.panel)hidePanel(p)
  brush=pen.width;alpha=pen.amount;tool='pen';setFG(pen.color);renderOptions()
  toast('已选中「'+pen.name+'」，在画布上落笔即可')
 }
 function showTool(p,r){
  p.recipe=r
  const path=photoMindTools.pathField(r)
  $('#techBody').innerHTML=`
   <h3>${esc(r.name)}</h3>${r.description?`<p>${esc(r.description)}</p>`:''}
   ${r.portable!==false?'<button data-act="savePreset" class="storeRecipe">'+icon('save',15)+(r.scope&&!r.spec?'另存为…':'存为工具…')+'</button>':''}
     ${isPen(r)&&(!r.spec||r.plugin)?'<button class="primary usePen" data-act="takeBrush">用作画笔</button>':''}
   ${path?`<button class="tracePath" data-act="tracePath">${icon('pen',15)}在画布上重画路径</button>`:''}
   <div class="recipeFields">${photoMindTools.form(p,r)}</div>
   ${r.actions?`<details><summary>查看 ${r.actions.length} 个动作</summary><pre>${esc(JSON.stringify(r.actions,null,2))}</pre></details>`:''}`
  $('#techBody').scrollTop=0;refreshButtons(p)
 }
 async function trial(p){
  if(!p.panel||p.calculating)return
  const ticket=++p.panelSeq
  try{
   const body=p.recipe?photoMindTools.request(p,p.recipe,photoMindTools.values($('.recipeFields'))):{options:autoParams(p)}
   // Keep a single speculative full-size preview, even with many open projects.
   // In-flight adoptions own their pixels until the authoritative reply arrives.
   for(const other of tabs){
    if(other===p||other.accepting||!other.panel||!(other.trial||other.calculating))continue
    other.panelSeq++;other.calculating=false;resetTrial(other)
    refreshButtons(other,'参数已保留，可重新试画。')
   }
   p.collectPath=false;resetTrial(p);p.calculating=true;refreshButtons(p,'正在试画…')
   $('#viewport').updateCursor()
   const valid=()=>p.panelSeq===ticket&&p.panel&&!p.closed
   const result=await send('preview',p,body,null,()=>valid()?null:false)
   const image=result.image
   if(!valid()){
    releaseFrame(image)
    if(!p.closed)send('discard',p,{ticket:result.ticket}).catch(()=>{})
    return
   }
   p.trial={ticket:result.ticket,image};p.showTrial=true;p.calculating=false
   if(p===current)draw(p,$('#art'))
   refreshButtons(p,p.recipe?.portable===false?'已预览，采用后可撤销。':`${result.marks.toLocaleString('zh-CN')} 个绘画动作 · 已预览`)
  }catch(e){
   if(p.panelSeq===ticket){
    p.calculating=false
    const reason=p.recipe?.op==='restore_marks'&&e.message.includes('unknown operation')?
     '这个版本还没有所选笔迹。请换一个版本，或在上方选择移除当时还不存在的笔迹。':e.message
    refreshButtons(p,reason)
   }
  }
 }
 async function applyTrial(p){
  if(!p.trial||p.pending||p.calculating)return
  const candidate=p.trial
  p.panel.inert=p.accepting=p.calculating=true
  refreshButtons(p,'正在采用…')
  await enqueue(p,async()=>{
   const data=await send('adopt',p,{ticket:candidate.ticket})
   await display(p,data,candidate.image)
   p.trial=null;p.showTrial=false;p.rect=null
   if(p===current)pane='layers'
  })
  p.panel.inert=p.accepting=p.calculating=false
  if(p.trial){refreshButtons(p,'未能采用，请重新试画。');return}
  hidePanel(p)
  if(p===current){renderHead();toast('已采用'+(keymap.show('undo')?' · 可用 '+keymap.show('undo')+' 撤销':''))}
 }
 async function browseTools(p,options={}){
  try{
   if(!globalThis.photoMindTools)await import('./tools.js')
   if(p!==current||dialog.open)return
   if(options.preset){
    const r=p.recipe
    const params=r?photoMindTools.values($('.recipeFields')):autoParams(p)
    const name=r?(r.draftName||r.name+(r.scope?'-副本':'')):oilTips[params.brush]+'-'+params.sizes.join('-')
    options.editor={name,scope:r?.scope,description:r?.description,spec:photoMindTools.draftSpec(r||{op:'overpaint'},params)}
   }
   photoMindTools.open(p,options)
  }catch(e){printError(e)}
 }
 function handle(a,arg,el,p,l){
  if((p.writer||p.checking)&&['handoff','agentStart','submit','resize','sizeMenu','applySize','save','mirror','gray','paintPanel','toolShelf','cut','adopt'].includes(a)){toast('已锁定');return true}
  if(a==='refreshDirectory'){refreshDirectory(el);return true}
  if(a==='projectFolder'){send('projectFolder',arg==='current'?p:null).catch(printError);return true}
  if(workspace.handle(a,arg)||output.handle(a,p)||library.handle(a,arg,el)||protection.handle(a,arg,p)||creation.handle(a,p))return true
  if(a==='toolShelf'){
   if(!idle(p)||p.calculating){toast('正在处理当前编辑');return true}
   browseTools(p,{initial:p.recipe?.id})
   return true
  }
  if(a==='open'||a==='attach'){open('open',{},{brief:p.draft});return true}
  if(a==='disk'){
   const entry=shelf.items.find(r=>r.index===+arg)
   if(entry)open('recentOpen',{path:entry.path},{path:entry.path})
   return true
  }
  if(a==='saveClose'){
   const tab=tabs.find(t=>t.id===+arg)
   dialog.close()
   if(tab){
    if(tab.panel&&!tab.trial&&!tab.calculating)hidePanel(tab)
    saveProject(tab).then(ok=>{if(ok&&!dirty(tab))close(tab,true)})
   }
   return true
  }
  if(!p.native)return false
  if(a==='versions'||a==='compareAgent'){
   if(!idle(p)||p.panel||p.running||p.preparing){toast('请先结束当前操作');return true}
   import('./versions.js').then(({browse})=>{
    if(p===current&&!p.closed)browse(p,{send,historyFrame,mutate,open,releaseFrame},arg,a==='compareAgent')
   }).catch(printError)
   return true
  }
  if(p.accepting&&!['scale','fit','in','out'].includes(a))return true
  if(a==='cancelTrial'){hidePanel(p);return true}
  if(p.panel&&['side','focus','clear'].includes(a)){hidePanel(p);return true}
  if(p.panel&&['sizeMenu','resize','applySize','undo','redo','play','export','save','saveAs','handoff','tool','mirror','gray','add','cut','placeText','duplicate','delete','name'].includes(a)){
   toast('请先采用或取消试画');return true
  }
  const target=arg&&p.layers.find(x=>x.id===+arg)
  switch(a){
   case 'undo':case 'redo':jump(p,null,a==='undo'?-1:1);break
   case 'sizeMenu':menu(el,sizeItems());break
   case 'resize':resizeDialog(p,arg);break
   case 'applySize':{
    const btn=dialog.querySelector('[data-act=applySize]')
    if(btn?.disabled||!btn?.values)break
    if(p.revision!==dialog.dataset.base){dialog.close();toast('画面已变化，请重新调整尺寸');break}
    const opt=btn.values
    dialog.close()
    edit(p,l,'resize',opt.width===p.w&&opt.height===p.h?'打印分辨率':opt.mode==='canvas'?'画布大小':'图像大小',opt)
    break
   }
   case 'paintPanel':showPanel(p);break
   case 'library':browseTools(p,{filter:'saved'});break
   case 'tracePath':
    if(!p.recipe||p.calculating)break
    if(!editable(l)||l.group||l.adjustment)break
    resetTrial(p);p.collectPath=true;setTool('pen')
    refreshButtons(p,'在画布上画一笔，松开后预览。')
    break
   case 'tryTrial':trial(p);break
   case 'applyTrial':applyTrial(p);break
   case 'savePreset':browseTools(p,{preset:true});break
   case 'takeBrush':
    try{takeBrush(p,p.recipe,photoMindTools.values($('.recipeFields')))}catch(e){refreshButtons(p,e.message)}
    break
   case 'pickSaved':selectPen(p,p.pens[+arg]);break
   case 'handoff':creation.offer(p);break
   case 'copyText':{
    const original=$('#shareOriginal')
    if(!original)return false
    const expanded=original.open
    original.open=true
    $('#copyText').select()
    if(document.execCommand('copy')){
     original.open=expanded;el.focus();el.textContent='已复制'
    }else el.textContent='请按 Ctrl C'
    break
   }
   case 'openClient':openClient(p,arg,el);break
   case 'saveShare':dialog.close();saveProject(p,false,p.path||arg==='pick'?null:provider||'other').then(ok=>{if(ok&&current===p&&!dirty(p))handoff(p)});break
   case 'save':case 'saveAs':dialog.close();saveProject(p,a==='saveAs');break
   case 'cancelReload':if(p.refreshTask)p.refreshTask.cancel=true;break
   case 'resolve':reportExternal(p);break
   case 'reload':dialog.close();reload(p).catch(printError);break
   case 'play':play(p,arg==='edits');break
   case 'export':showExport(p);break
   case 'videoOptions':videoOptions(p);break
   case 'videoStart':videoStart(p);break
   case 'deliver':exportFile(p,arg);break
   case 'confirmMerge':exportFile(p,arg,dialog.dataset.revision,p.exportOptions);break
   case 'openBundle':case 'openPSD':send(a,p).then(()=>dialog.close()).catch(printError);break
   case 'add':pane='layers';edit(p,l,'add','新建图层',{name:'图层 '+(p.layers.length+1)});break
   case 'duplicate':edit(p,l,'duplicate','复制图层');break
   case 'delete':
    if(l.locked||p.layers.length<2)toast(l.locked?'请先解锁图层':'至少保留一个图层')
    else edit(p,l,'remove','删除图层')
    break
   case 'eye':toggleLayer(p,target,'visible','显示图层','隐藏图层');break
   case 'lock':toggleLayer(p,target,'locked','锁定图层','解锁图层');break
   case 'name':{
    if(arg!=='renameLayer')return false
    const value=$('#newName').value.trim()
    if(value){dialog.close();edit(p,l,'configure','图层命名',{name:value})}break
   }
   case 'placeText':{
    const text=$('#words').value.trim()
    if(!text)break
    const [x,y]=JSON.parse(dialog.dataset.at),image=surface(p.w,p.h),ctx=image.getContext('2d')
    ctx.font=fontSize+'px "Microsoft YaHei UI",sans-serif';ctx.fillStyle=fg;ctx.textBaseline='top';ctx.fillText(text,x,y)
    dialog.close();edit(p,l,'text','添加文字',{name:text.slice(0,24),image:image.toDataURL()});break
   }
   case 'gray':edit(p,l,'gray','图层去色');break
   case 'cut':case 'mirror':
    if(a==='cut'&&!p.rect)break
    open('copyRegion',{source:p.id,base:p.revision,box:a==='cut'?clip(p):null,mirror:a==='mirror'},
     {title:p.name+(a==='cut'?' · 裁剪副本':' · 镜像副本')})
    toast('已从合成图新建副本，源工程保持不变');break
   default:return false
  }
  return true
 }
 window.addEventListener('DOMContentLoaded',async()=>{
  document.documentElement.classList.add('desktop')
  frameButtons()
  brushes.splice(0,brushes.length,...Object.keys(tips))
  Object.assign(blend,{soft_light:'柔光',add:'线性减淡'})
  try{
   host=await send('hello')
   plugins.use(host.plugins,host.bindings)
   frameState(host.maximized)
   if(isSession(current))home()
   window.addEventListener('focus',()=>refreshRecents('focus'))
   document.addEventListener('visibilitychange',()=>refreshRecents('focus'))
   if(host.file)await open('initial')
   await protection.init().catch(printError)
   await workspace.init(host).catch(printError)
   accepting=true;activateLaunches()
   setInterval(poll,1800)
   setTimeout(updates.start,7000)
   document.addEventListener('visibilitychange',poll)
  }catch(e){printError(e)}
 })
 const updates=createUpdateUI(send)
 const plugins=createPluginUI(send)
 function locationSettings(project){
  const pane=$('#locationPane')
  let state,busy=false
  const button=(action,text,kind='chip')=>`<button type="button" class="${kind}" data-location="${action}">${text}</button>`
  const pathRow=(name,path,label)=>`<div class="folderPath">
   <button class="square" data-location="open${name}" aria-label="${label}" title="${label}">${icon('folder',16)}</button>
   <span dir="ltr" id="${name}Path">${esc(path).replaceAll('\\','\\<wbr>')}</span></div>`
  function render(){
   const {projects,exports:dest,customProjects,fixedExports,saved,locationError}=state
   pane.innerHTML=`<div class="locationGroup">
     <div class="prefrow visual"><div>新工程位置</div>
      <div class="row">${customProjects||locationError?button('resetProjects','恢复默认','quiet'):''}${button('chooseProjects','更改文件夹')}</div></div>
     ${pathRow('Projects',projects,'打开作品文件夹')}
     <p>按 Agent 和作品名分文件夹，已有工程保留在原处。</p>
    </div>
    <div class="locationGroup">
     <div class="prefrow visual"><div>导出位置</div>
      <div class="row">${fixedExports?button('chooseExports','更改文件夹'):''}
       <select id="exportLocation" aria-label="导出位置">
        <option value="follow" ${fixedExports?'':'selected'}>跟随工程</option>
        <option value="fixed" ${fixedExports?'selected':''}>固定文件夹</option>
       </select></div></div>
     ${pathRow('Exports',dest,'打开导出文件夹')}
     <p>${fixedExports?'图片、视频和交付包都存到这里，同名文件自动编号。':
       saved?'图片、视频和交付包存到当前工程旁的「导出」文件夹。':'保存工程后，导出位置会跟随工程。'}</p>
    </div>
    <p role="alert">${locationError?'无法读取之前的保存位置，请恢复默认或重新选择文件夹。':''}</p>`
   $('#exportLocation').onchange=e=>run(e.target.value==='fixed'?'chooseExports':'resetExports','exportLocation')
  }
  async function run(action,focus){
   if(busy)return
   busy=true
   pane.setAttribute('aria-busy','true')
   pane.querySelectorAll('button,select').forEach(el=>el.disabled=true)
   try{
    if(action==='openProjects')await send('projectFolder')
    else if(action==='openExports')await send('locations',project,{action})
    else{
     state=await send('locations',project,{action})
     host.workspace=state.projects
    }
    if(pane.isConnected)render()
   }catch(e){
    if(!pane.isConnected)return
    if(!state)pane.innerHTML='<p role="alert"></p>'+button('status','重试')
    else render()
    pane.querySelector('[role=alert]').textContent=e.message
   }finally{
    pane.removeAttribute('aria-busy')
    busy=false
    if(focus&&pane.isConnected){
     const control=focus==='exportLocation'?'#exportLocation':'[data-location="'+(focus==='resetProjects'?'chooseProjects':focus)+'"]'
     pane.querySelector(control)?.focus({preventScroll:true})
    }
   }
  }
  pane.onclick=e=>{
   const action=e.target.closest('[data-location]')?.dataset.location
   if(action)run(action,action)
  }
  run('status')
 }
 const library=createLibrary({send,updateRecent,setIdle:value=>port.postMessage(value?'browsingIdle':'browsingActive')})
 const creation=createPaintingUI({send,saveProject,display,repaint,releaseFrame,clip,rememberPreview:library.remember,handoff})
 const protection=createProtection({send,open,saveProject,hidePanel,port,busy:()=>desktop.inFlight()})
 const output=createExportUI({send,formatExport:exportFile,videoStart,getItems:()=>shelf.items})
 const views=createViews()
 const workspace=createDeskTabs({open,send,updateRecent,getItems:()=>shelf.items})
 return {creation,updates,plugins,protection,library,output,views,workspace,locationSettings,send,open,openSample,create,files,draw,edit,jump,play,saveProject,close,leaving,mountPanel,begin,move,finish,
  options,brushPicker,layerTitle,properties,reorder,property,menu:menuItems,status,galleryPlayer,showMark,historyFrame,endReplay,recents,refreshRecents,
  config,configText,cliBrief,canLaunch,handoff,handle,showPanel,isPen,takeBrush,trial,applyTrial,poll,folder,enginePath:()=>host.python,
  frameColor:color=>port.postMessage('frame:'+color),
  get exportingVideo(){return !!movieJob},
  inFlight:()=>!!(movieJob||output.busy()||creation.busy()||opening||busyCount||pendingOps.size||tabs.some(p=>p.pending||p.calculating||p.trial))}
})()
