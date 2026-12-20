'use strict'

// One session, even when the settings page closes during a download.
function createUpdateUI(send){
 let state,action='',error='',percent=null,started=false,timer=0,cancelling=false
 const progress=value=>{
  if(!['download','startup','scheduled'].includes(action))return
  const first=percent===null
  percent=clamp(Math.round(value),0,100)
  if(first)render()
  else if(!cancelling&&$('#updateProgress'))$('#updateProgress').textContent='正在下载 · '+percent+'%'
 }
 function render(){
  document.documentElement.classList.toggle('hasUpdate',!!state?.latest)
  const pane=$('#updatePane')
  if(!pane)return
  if(!state){pane.textContent=error||'正在读取版本…';return}
  const {latest,version,source,mode,custom,installed,prepared,checkedFeed,size}=state
  const operation=prepared?'restart':latest?'download':'check'
  const label=prepared?'重启更新':latest?'下载更新':'检查更新'
  const info=!installed?'开发版本':prepared?'版本 '+latest+' 已就绪':
   latest?'可更新至 '+latest+' · 完整包 '+Math.ceil(size/1048576)+' MiB':
   !source?'请选择可信的更新文件夹':checkedFeed?'已是最新版本':''
  const button=(cmd,text,kind='chip')=>'<button class="'+kind+'" data-update="'+cmd+'"'+(action?' disabled':'')+'>'+text+'</button>'
  const text=cancelling?'正在取消…':percent!==null?'正在下载 · '+percent+'%':
   ['check','startup','scheduled'].includes(action)?'正在检查…':info
  let html='<div class="prefrow visual"><div>PhotoMind '+esc(version)+'<small role="status" id="updateProgress">'+
   esc(text)+'</small></div>'+
   (percent!==null?'<button class="chip" data-update="cancel" '+(cancelling?'disabled':'')+'>取消下载</button>':
    installed&&(source||prepared)?'<div class="row">'+
     (latest&&!prepared?button('check','重新检查'):'')+button(operation,label,latest?'primary':'chip')+'</div>':'')+'</div>'
  if(installed){
   const modes={notify:'自动检查，提醒我下载',download:'自动下载，提醒我重启',manual:'仅手动检查'}
   if(source)html+='<div class="prefrow visual"><div>更新方式<small>安装前会等待你确认重启。</small></div>'+
    '<select aria-label="更新方式" id="updateMode" '+(action?'disabled':'')+'>'+
    Object.entries(modes).map(([k,v])=>'<option value="'+k+'" '+(mode===k?'selected':'')+'>'+v+'</option>').join('')+'</select></div>'
   if(!prepared)html+='<div class="prefrow visual"><div>更新位置<small title="'+esc(source||'')+'">'+esc(state.official?'GitHub Releases':source||'尚未设置')+'</small></div><div class="row">'+
    (state.offerPublisher?button('official','切换到 GitHub'):'')+
    (custom?button('reset','恢复默认'):'')+button('folder',source?'更改文件夹':'选择文件夹')+'</div></div>'
  }
  pane.innerHTML=html+(error?'<p role="alert">'+esc(error)+'</p>':'')
  pane.onclick=e=>{
   const cmd=e.target.closest('[data-update]')?.dataset.update
   if(cmd==='cancel'&&!cancelling){
    cancelling=true;render()
    send('updates',null,{action:'cancel'}).catch(e=>{cancelling=false;error=e.message;render()})
   }else if(cmd)run(cmd)
  }
  if($('#updateMode'))$('#updateMode').onchange=e=>run('mode',{mode:e.target.value})
 }
 function schedule(){
  clearTimeout(timer)
  if(state?.installed&&state.source&&state.automatic&&!state.latest)
   timer=setTimeout(()=>{if(!action)run('scheduled')},12*60*60*1000)
 }
 async function run(cmd,args={}){
  if(action)return
  action=cmd;error='';percent=null;render()
  try{
   if(!state&&cmd==='startup'){
    state=await send('updates',null,{action:'status'})
    render()
   }
   const doc=cmd==='restart'?tabs.find(t=>t.id===current.returnTo):null
   state=await send('updates',doc,{action:cmd,...args})
  }catch(e){
   error=e.message
   // A disconnected feed must leave the location and retry controls available.
   state=await send('updates',null,{action:'status'}).catch(()=>state)
  }
  finally{action='';percent=null;cancelling=false;render();schedule()}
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
   dirty(p)||p.live||p.replaying||p.openingView||p.running||p.writer||p.checking||p.preparing||p.cmd?.trim()||
   (isSession(p)&&p.draft?.trim())||(p.kind==='settings'&&p.guide!==read('guide',baseGuide)))
 }
 return {open,start,progress,canRestart}
}
