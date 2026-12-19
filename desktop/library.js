'use strict'

globalThis.createLibrary=({send,updateRecent})=>{
 let chosen=null
 const visible=path=>tabs.find(t=>t.path?.toLowerCase()===path.toLowerCase())
 const action=(name,row=chosen)=>send('library',null,{action:name,path:row.path,
  name:name==='rename'?$('#projectName').value.trim():undefined})
 function moveCover(oldPath,newPath,copy){
  try{
   const covers=JSON.parse(read('nativeCovers','{}'))
   if(!covers[oldPath])return
   if(newPath)covers[newPath]=covers[oldPath]
   if(!copy)delete covers[oldPath]
   save('nativeCovers',JSON.stringify(Object.fromEntries(Object.entries(covers).slice(-10))))
  }catch{}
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
    moveCover(row.path,null,false)
    toast('已从目录移除，磁盘文件已保留')
   }
   if(result.path){
    moveCover(row.path,result.path,name==='copy')
    if(name==='rename'||name==='locate'){
     desktop.views.move(row.path,result.path)
     desktop.workspace.move(row.path,result.path)
    }
    if(name==='copy')toast('已创建副本 · '+result.path.split(/[\\/]/).pop())
   }
   await updateRecent()
  }catch(e){
   if(dialog.open&&$('#manageError'))$('#manageError').textContent=e.message
   else modal('工程操作未完成','<div class="readPath">'+esc(e.message)+'</div>',ok('libraryRetry:'+name,'重试'))
  }finally{row.busy=false}
 }
 function options(el,row){
  chosen=row
  menu(el,item('manage:'+(row.pinned?'unpin':'pin'),'pin',row.pinned?'取消固定':'固定到目录顶部')+
    (row.missing?item('manage:locate','folder','重新定位…'):
    item('manage:rename','edit','重命名…')+item('manage:copy','copy','创建副本')+
    item('manage:folder','folder','打开所在位置'))+
    '<hr>'+item('manage:remove','close','从目录移除'),true)
 }
 function handle(a,arg,el){
  if(a==='libraryRetry'){dialog.close();apply(arg);return true}
  if(a==='manageConfirm'){apply(arg);return true}
  if(a!=='manage'||!chosen)return false
  if(arg==='rename'){
   if(visible(chosen.path)?.native)toast('请先关闭这幅工程，再重命名。')
   else{
    modal('重命名工程',input('projectName','文件名',chosen.title,'text','autofocus maxlength="150"')+
     '<p>仅更改原生工程文件名，已导出的文件保持不变。</p><p role="alert" id="manageError"></p>',ok('manageConfirm:rename','重命名'))
    $('#projectName').select()
   }
  }else if(arg==='remove'){
   modal('从工程目录移除？','<div class="readPath">'+esc(chosen.path)+'</div><p>文件仍在磁盘上，下次手动打开会重新收录。</p><p role="alert" id="manageError"></p>',ok('manageConfirm:remove','移除记录'))
  }else apply(arg)
  return true
 }
 function bind(region,rows){
  region.querySelectorAll('.projectEntry').forEach((card,index)=>{
   const row=rows[index],button=card.querySelector('.entryMenu')
   if(!button)return
   button.onclick=()=>options(button,row)
   card.oncontextmenu=e=>{e.preventDefault();options(button,row)}
   if(row.missing)card.querySelector('.sample').onclick=e=>{
    e.stopPropagation()
    chosen=row;apply('locate')
   }
  })
 }
 return {bind,handle}
}
