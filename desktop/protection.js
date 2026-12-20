'use strict'

// An interrupted project opens detached. Only Save As may give it a destination.
globalThis.createProtection=({send,open,saveProject,hidePanel,port,busy})=>{
 let items=[],exiting=false
 const when=t=>new Date(t).toLocaleString(uiLanguage.locale,{hour12:false})
 const selectable=text=>'<div class="readPath" dir="ltr">'+esc(text)+'</div>'
 const menu=()=>item('rescues','history',tr('恢复工程…'),items.length?String(items.length):'')
 function list(){
  modal(tr('恢复工程'),items.length?
   `<p>${tr('上次未完成保存。打开后可另存为新工程，原稿会保留。')}</p><div class="rescueList">`+items.map(row=>
    '<section><div class="row"><strong>'+esc(row.title)+'</strong><i class="spacer"></i>'+
    btn('rescueFolder:'+row.id,'folder',tr('打开所在文件夹'))+btn('forgetRescue:'+row.id,'trash',tr('删除副本'))+
    '<button class="chip" data-act="rescue:'+row.id+`">${tr('打开')}</button></div><small>`+when(row.time)+'</small>'+
    selectable(row.path)+'</section>').join('')+'</div>':`<p>${tr('没有待恢复的工程。')}</p>`,
   `<button class="primary" data-act="dismiss">${tr('完成')}</button>`)
  dialog.querySelector('.actions button:first-child').remove()
 }
 async function init(){
  items=await send('recoveryList')
  if(items.length&&!dialog.open&&!current.live)list()
 }
 async function rescue(a,id){
  const row=items.find(i=>i.id===id)
  if(!row)return
  if(a==='rescueFolder'){await send('recoveryFolder',null,{id});return}
  if(a==='forgetRescue'){
   modal(tr('删除恢复副本？'),selectable(row.path)+`<p>${tr('删除后无法恢复这份副本。')}</p>`,ok('removeRescue:'+id,tr('删除副本')))
   return
  }
  if(a==='removeRescue'){
   await send('recoveryRemove',null,{id})
   items=items.filter(i=>i!==row);list();return
  }
  dialog.close()
  const p=await open('recoveryOpen',{id},{title:row.title})
  if(p){items=items.filter(i=>i!==row);check(p)}
 }
 function check(p){
  clearTimeout(p.protectTimer)
  if(p.closed||p.revision===p.saved){p.backup=null;return}
  const revision=p.revision,sequence=(p.protectEpoch||0)+1
  p.protectEpoch=sequence
  if(p.backup)p.backup.current=false
  p.protectTimer=setTimeout(async()=>{
   if(p.closed||p.protectEpoch!==sequence||p.revision!==revision||revision===p.saved)return
   try{
    const data=await send('recoveryState',p)
    if(p.closed||p.protectEpoch!==sequence||p.revision!==revision||revision===p.saved)return
    p.backup=data
    if(data.pending)check(p)
    if(p===current)renderStatus()
   }catch(e){if(!p.closed)toast(e.message)}
  },p.backup?.error?8000:1650)
 }
 function status(p){
  if(!dirty(p))return ''
  if(p.backup?.error)return `<button data-act="backupError">${tr('自动保存失败')}</button>`
  if(p.backup?.current&&p.backup.revision===p.revision)return `<span title="${tr('恢复副本')} · `+when(p.backup.time)+`">${tr('已备份')}</span>　·　`
  return ''
 }
 function pending(){
  return tabs.filter(p=>p.native&&dirty(p))
 }
 function askQuit(){
  if(exiting)return false
  if(gesture||busy()||tabs.some(p=>p.preparing||p.checking)){
   const running=tabs.find(p=>p.running)
   if(running&&!dialog.open){
    modal(tr('正在创作'),'<p>'+esc(running.name)+'</p>',ok('stopBeforeQuit',tr('停止并检查改稿')))
   }else if(desktop.exportingVideo)toast(tr('请先结束视频导出，再退出。'))
   else if(tabs.some(p=>p.trial))toast(tr('请先采用或取消试画，再退出。'))
   else toast(tr('正在处理，请完成当前操作后再退出。'))
   return false
  }
  const docs=pending()
  if(!docs.length){desktop.workspace.flush();return true}
  if(dialog.open&&$('#quitList'))return false
  modal(docs.length===1?tr('退出前保存修改？'):tr('退出前保存 {0} 个工程？',docs.length),
   '<div class="rescueList" id="quitList">'+docs.map(p=>'<section><strong>'+esc(p.name)+'</strong>'+
    selectable(p.external?tr('磁盘版本有变化，将另存为副本'):p.path||tr('尚未保存'))+'</section>').join('')+'</div><p role="alert"></p>',
   `<button data-act="quitDiscard">${tr('放弃修改')}</button>`+ok('quitSave',docs.length===1?tr('保存'):tr('全部保存')))
  return false
 }
 async function finish(save){
  if(exiting||!$('#quitList'))return
  exiting=true
  const quit=$('#quitList'),cancel=e=>e.preventDefault()
  dialog.addEventListener('cancel',cancel)
  dialog.querySelectorAll('button').forEach(b=>b.disabled=true)
  try{
   const docs=pending()
   for(const p of docs){
    if(p.panel)hidePanel(p)
    if(save){
     if(!await saveProject(p,!!p.external)||dirty(p)){
      dialog.close();activate(p);return
     }
    }
   }
   if(!save)await send('discardAll',null,{documents:docs.map(p=>({id:p.id,revision:p.revision}))})
   if(save&&pending().length)throw Error(tr('画布有新的修改，请再保存一次。'))
   desktop.workspace.flush()
   port.postMessage('quitConfirmed')
  }catch(e){
   if(quit.isConnected)dialog.querySelector('[role=alert]').textContent=e.message
  }finally{
   exiting=false
   dialog.removeEventListener('cancel',cancel)
   if(quit.isConnected)dialog.querySelectorAll('button').forEach(b=>b.disabled=false)
  }
 }
 function handle(a,arg,p){
  switch(a){
   case 'rescues':list();break
   case 'rescue':case 'rescueFolder':case 'forgetRescue':case 'removeRescue':
    rescue(a,arg).catch(e=>toast(e.message));break
   case 'backupError':modal(tr('恢复副本未保存'),selectable(p.backup?.error||'')+`<p>${tr('请检查磁盘空间，或另存一份工程。')}</p>`,ok('saveAs',tr('另存为')));break
   case 'quitSave':case 'quitDiscard':finish(a==='quitSave');break
   case 'stopBeforeQuit':{
    const project=tabs.find(q=>q.running)
    dialog.close()
    if(project){activate(project);run('agentStop')}
    break
   }
   default:return false
  }
  return true
 }
 return {init,menu,handle,askQuit,check,status}
}
