'use strict'

globalThis.createLibrary=({send,updateRecent,setIdle})=>{
 // A single quiet-period transition per visit/scroll. Never suspend the page:
 // saves, recovery, update notices and Agent connections must keep working.
 let idleTimer,quiet=false
 function activity(){
  if(quiet){quiet=false;setIdle(false)}
  clearTimeout(idleTimer)
  if(!current||current.kind!=='directory'&&!isSession(current))return
  idleTimer=setTimeout(()=>{
   if(loadingCovers||pendingCovers.size||desktop.inFlight()||dialog.open){activity();return}
   quiet=true;setIdle(true)
  },3500)
 }
 for(const event of ['wheel','pointerdown','keydown','resize','scroll'])
  addEventListener(event,activity,{passive:true,capture:true})
 let chosen=null
 const visible=path=>tabs.find(t=>t.path?.toLowerCase()===path.toLowerCase())
 const action=(name,row=chosen)=>send('library',null,{action:name,path:row.path,
  name:name==='rename'?$('#projectName').value.trim():undefined})
 // Covers are disposable. Never let a stale export or an older draft take
 // precedence over a thumbnail captured from this exact saved file.
 const previews=new Map()
 const limit=1536*1024
 const key=path=>path.toLowerCase()
 // One byte-bounded LRU for exported PNG thumbnails, shared by the home
 // screen, gallery and opening preview. Object URLs keep the JPEG compressed
 // across DOM recycling without re-reading the export or crossing IPC again.
 const exports=new Map(),inProgress=new Map()
 let exportBytes=0
 function evict(id){
  const item=exports.get(id)
  if(!item)return
  URL.revokeObjectURL(item.thumb)
  exportBytes-=item.bytes
  exports.delete(id)
 }
 function forgetExport(path){
  const id=key(path)
  inProgress.delete(id)
  evict(id)
 }
 function clearExports(){
  inProgress.clear()
  for(const id of exports.keys())evict(id)
 }
 async function cover(path){
  const id=key(path),cached=exports.get(id)
  if(cached){exports.delete(id);exports.set(id,cached);return cached}
  if(inProgress.has(id))return inProgress.get(id)
  const request=desktop.send('recentCover',null,{path}).then(data=>{
   // A file watcher can invalidate one path while an unrelated cover loads.
   if(!data?.jpeg||inProgress.get(id)!==request)return null
   return cacheExport(id,data)
  }).finally(()=>{if(inProgress.get(id)===request)inProgress.delete(id)})
  inProgress.set(id,request)
  return request
 }
 function cacheExport(id,data){
  const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(data.jpeg):Uint8Array.from(atob(data.jpeg),c=>c.charCodeAt(0))
  while(exports.size&&(exportBytes+bytes.length>4*1024*1024||exports.size>=512))
   evict(exports.keys().next().value)
  const thumb=URL.createObjectURL(new Blob([bytes],{type:'image/jpeg'}))
  const item={thumb,bytes:bytes.length,size:data.size}
  exports.set(id,item)
  exportBytes+=item.bytes
  return item
 }
 try{
  for(const [path,item] of Object.entries(JSON.parse(read('nativeCovers','{}')))){
   if(typeof item?.stamp==='string'&&/^data:image\/(webp|png);base64,[\w+/=]+$/.test(item.thumb)&&
      item.size?.length===2&&item.size.every?.(Number.isSafeInteger))previews.set(key(path),item)
  }
 }catch{}
 let pendingWrite=0
 function persist(immediate=false){
  let remaining=limit
  for(const [id,entry] of [...previews].reverse()){
   remaining-=id.length+entry.thumb.length+150
   if(remaining<0)previews.delete(id)
  }
  while(previews.size>160)previews.delete(previews.keys().next().value)
  if(immediate){flush();return}
  if(!pendingWrite)pendingWrite=requestIdleCallback(flush,{timeout:700})
 }
 function flush(){
  if(pendingWrite)cancelIdleCallback(pendingWrite)
  pendingWrite=0
  save('nativeCovers',JSON.stringify(Object.fromEntries(previews)))
 }
 addEventListener('pagehide',()=>{if(pendingWrite)flush()})
 function cache(path,entry){
  previews.delete(key(path))
  previews.set(key(path),entry)
  persist()
 }
 function preview(path,stamp){
  const entry=previews.get(key(path))
  return entry&&stamp===entry.stamp?entry:null
 }
 function remember(p,path=p.path,stamp=p.fileStamp,revision=p.saved){
  if(!path||!stamp||!revision||p.revision!==revision||p.closed||!p.frame)return
  const existing=preview(path,stamp)
  if(existing?.revision===revision&&[...previews.keys()].at(-1)===key(path))return
  thumbnail(p)
  if(!p.cover?.startsWith('data:image/')||p.coverRevision!==revision)return
  cache(path,{thumb:p.cover,size:[p.w,p.h],revision,stamp})
 }
 function rememberShot(p){
  const {id,path,fileStamp:stamp,size,status,saved,revision}=p.shot
  if(id<=0||status!=='saved'||!saved||!stamp||!path||preview(path,stamp))return
  const version=p.version
  requestIdleCallback(()=>{
   // The player reuses its canvas. A new packet may already have replaced it.
   if(p.version!==version||!p.image||p.closed||preview(path,stamp))return
   cache(path,{thumb:frameCover(p.image,...size),size,revision,stamp})
  },{timeout:700})
 }
 function moveCover(row,result,copy){
  const old=previews.get(key(row.path)),owner=visible(row.path)
  if(!copy)previews.delete(key(row.path))
  if(result.path&&old&&(copy?old.revision===result.revision:old.stamp===result.fileStamp)){
   cache(result.path,{...old,stamp:result.fileStamp})
  }else if(copy&&owner&&owner.revision===result.revision){
   remember(owner,result.path,result.fileStamp,result.revision)
  }else if(!copy)persist()
 }
 function clearCovers(){
  clearExports()
  previews.clear()
  persist(true)
 }
 async function apply(name){
  const row=chosen
  if(!row||row.busy)return
  row.busy=true
  try{
   const result=await action(name,row)
   if(!result||name==='folder')return
   if(dialog.open)dialog.close()
   if(name==='remove'){
    const live=visible(row.path)
    if(live)live.unlisted=true
    moveCover(row,result,false)
    toast(tr('已从目录移除，磁盘文件已保留'))
   }
   if(result.path){
    moveCover(row,result,name==='copy')
    if(name==='rename'||name==='locate'){
     desktop.views.move(row.path,result.path)
     desktop.workspace.move(row.path,result.path)
    }
    if(name==='copy')toast(tr('已创建副本 ·')+' '+result.path.split(/[\\/]/).pop())
   }
   await updateRecent()
  }catch(e){
   if(dialog.open&&$('#manageError'))$('#manageError').textContent=e.message
   else modal(tr('工程操作未完成'),'<div class="readPath">'+esc(e.message)+'</div>',ok('libraryRetry:'+name,tr('重试')))
  }finally{row.busy=false}
 }
 function options(el,row){
  chosen=row
  menu(el,item('manage:'+(row.pinned?'unpin':'pin'),'pin',row.pinned?tr('取消固定'):tr('固定到目录顶部'))+
    (row.missing?item('manage:locate','folder',tr('重新定位…')):
    item('manage:rename','edit',tr('重命名…'))+item('manage:copy','copy',tr('创建副本'))+
    item('manage:folder','folder',tr('打开所在位置')))+
    '<hr>'+item('manage:remove','close',tr('从目录移除')),true)
 }
 function handle(a,arg,el){
  if(a==='libraryRetry'){dialog.close();apply(arg);return true}
  if(a==='manageConfirm'){apply(arg);return true}
  if(a!=='manage'||!chosen)return false
  if(arg==='rename'){
   if(visible(chosen.path)?.native)toast(tr('请先关闭这幅工程，再重命名。'))
   else{
    modal(tr('重命名工程'),input('projectName',tr('文件名'),chosen.title,'text','autofocus maxlength="150"')+
     `<p>${tr('仅更改原生工程文件名，已导出的文件保持不变。')}</p><p role="alert" id="manageError"></p>`,ok('manageConfirm:rename',tr('重命名')))
    $('#projectName').select()
   }
  }else if(arg==='remove'){
   modal(tr('从工程目录移除？'),'<div class="readPath">'+esc(chosen.path)+`</div><p>${tr('文件仍在磁盘上，下次手动打开会重新收录。')}</p><p role="alert" id="manageError"></p>`,ok('manageConfirm:remove',tr('移除记录')))
  }else apply(arg)
  return true
 }
 function bind(region,rows){
  region.onclick=region.oncontextmenu=e=>{
   const card=e.target.closest('.projectEntry')
   if(!card)return
   const row=rows[card.dataset.row],button=card.querySelector('.entryMenu')
   if(!button)return
   if(e.type==='contextmenu'||button.contains(e.target)){
    e.preventDefault();options(button,row)
   }else if(row.missing&&e.target.closest('.sample')){
    e.stopPropagation()
    chosen=row;apply('locate')
   }
  }
 }
 return {bind,handle,remember,rememberShot,preview,clearCovers,activity,cover,forgetExport,clearExports}
}
