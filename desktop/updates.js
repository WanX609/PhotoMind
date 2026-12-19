'use strict'

// One session, even when the settings page closes during a download.
function createUpdateUI(send){
 let state,action='',error='',percent=0,started=false
 const progress=value=>{
  percent=clamp(Math.round(value),0,100)
  if($('#updateProgress'))$('#updateProgress').textContent='正在下载 · '+percent+'%'
 }
 function render(){
  document.documentElement.classList.toggle('hasUpdate',!!state?.latest)
  const pane=$('#updatePane')
  if(!pane)return
  if(!state){pane.textContent=error||'正在读取版本…';return}
  const {latest,version,source,automatic,custom,installed,prepared,checkedFeed,size}=state
  const operation=prepared?'restart':latest?'download':'check'
  const label=prepared?'重启更新':latest?'下载更新':'检查更新'
  const info=!installed?'开发版本':prepared?'版本 '+latest+' 已就绪':
   latest?'可更新至 '+latest+' · 完整包 '+Math.ceil(size/1048576)+' MB':
   !source?'请选择可信的更新文件夹':checkedFeed?'已是最新版本':''
  const button=(cmd,text,kind='chip')=>'<button class="'+kind+'" data-update="'+cmd+'"'+(action?' disabled':'')+'>'+text+'</button>'
  let html='<div class="prefrow visual"><div>PhotoMind '+esc(version)+'<small role="status" id="updateProgress">'+
   esc(action==='check'||action==='startup'?'正在检查…':info)+'</small></div>'+
   (installed&&(source||prepared)?button(operation,label,latest?'primary':'chip'):'')+'</div>'
  if(installed&&!prepared){
   if(source)html+='<label class="prefrow">启动时检查更新<input type="checkbox" id="autoUpdates" '+(automatic?'checked ':'')+(action?'disabled':'')+'></label>'
   html+='<div class="prefrow visual"><div>更新位置<small>'+esc(source||'尚未设置')+'</small></div><div class="row">'+
    (custom?button('reset','恢复默认'):'')+button('folder',source?'更改文件夹':'选择文件夹')+'</div></div>'
  }
  pane.innerHTML=html+(error?'<p role="alert">'+esc(error)+'</p>':'')
  if(action==='download')progress(percent)
  pane.onclick=e=>{
   const cmd=e.target.closest('[data-update]')?.dataset.update
   if(cmd)run(cmd)
  }
  if($('#autoUpdates'))$('#autoUpdates').onchange=e=>run('automatic',{enabled:e.target.checked})
 }
 async function run(cmd,args={}){
  if(action)return
  action=cmd;error='';percent=0;render()
  try{
   const doc=cmd==='restart'?tabs.find(t=>t.id===current.returnTo):null
   state=await send('updates',doc,{action:cmd,...args})
  }catch(e){
   error=e.message
   // A disconnected feed must leave the location and retry controls available.
   if(!state||cmd==='download')state=await send('updates',null,{action:'status'}).catch(()=>state)
  }
  finally{action='';render()}
 }
 function open(){
  if(!started&&!action)start()
  else if(action||state)render()
  else run('status')
 }
 function start(){
  if(started||action||state?.checkedFeed)return
  started=true;run('startup')
 }
 function canRestart(){
  return !dialog.open&&!gesture&&!desktop.inFlight()&&!tabs.some(p=>
   dirty(p)||p.live||p.replaying||p.openingView||p.running||p.cmd?.trim()||
   (isSession(p)&&p.draft?.trim())||(p.kind==='settings'&&p.guide!==read('guide',baseGuide)))
 }
 return {open,start,progress,canRestart}
}
