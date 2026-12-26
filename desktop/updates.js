'use strict'

// One session, even when the settings page closes during a download.
function createUpdateUI(send){
 let retryAttempt=0,state,action='',error='',percent=null,started=false,timer=0,cancelling=false,retries=0
 // The desktop bridge is constructed before studio.js defines the preference helpers.
 let shown
 function message(){
  if(!state?.official||!state.latest)return ''
  const lines=state.notice?.split('\n')
  if(lines?.length!==3||lines[0]!=='PhotoMind:important')return ''
  return lines[document.documentElement.lang==='zh-CN'?1:2].trim()
 }
 function announce(){
  const text=message()
  if(!text||!state.automatic||action||!isSession(current)||current.draft||current.running||
     dialog.open||gesture||!$('#head .updateNotice'))return
  shown??=read('updateNotice')
  if(shown===state.latest)return
  if(document.hidden){
   document.addEventListener('visibilitychange',announce,{once:true})
   return
  }
  const card=document.createElement('aside')
  card.className='updateCard'
  card.innerHTML='<strong>'+tr('软件更新')+' · '+esc(state.latest)+'</strong>'+
   '<p role="status">'+esc(text)+'</p><div class="row"><button class="chip">'+tr('关闭')+
   '</button><button>GitHub ↗</button><button class="primary">'+
   (state.prepared?tr('软件更新'):tr('下载更新'))+'</button></div>'
  const [close,github,update]=card.querySelectorAll('button')
  close.onclick=()=>card.remove()
  github.onclick=()=>{card.remove();connection('updates');run('release')}
  update.onclick=()=>{
   card.remove()
   connection('updates')
   if(!state.prepared)run('download')
  }
  $('#head').append(card)
  shown=state.latest
  save('updateNotice',shown)
 }
 function notice(){
  const button=$('#head .updateNotice')
  if(!button)return
  button.hidden=!state?.latest
  if(button.hidden)return
  const label=state.prepared?tr('版本 {0} 已就绪',state.latest):tr('软件更新')+' · '+state.latest
  button.title=label
  button.setAttribute('aria-label',label)
  button.querySelector('span').textContent=label
  announce()
 }
 const retry=attempt=>{
  if(!action||cancelling)return
  retryAttempt=attempt
  render()
 }
 const progress=value=>{
  if(!['download','startup','scheduled'].includes(action))return
  const first=percent===null||retryAttempt>0
  retryAttempt=0
  percent=clamp(Math.round(value),0,100)
  if(first)render()
  else if(!cancelling&&$('#updateProgress'))$('#updateProgress').textContent=tr('正在下载 ·')+' '+percent+'%'
 }
 function render(){
  notice()
  document.documentElement.classList.toggle('hasUpdate',!!state?.latest)
  const pane=$('#updatePane')
  if(!pane)return
  if(!state){pane.textContent=error||tr('正在读取版本…');return}
  const {latest,version,source,mode,custom,installed,prepared,checkedFeed,size}=state
  const operation=prepared?'restart':latest?'download':'check'
  const label=prepared?tr('重启更新'):latest?(error?tr('重试下载'):tr('下载更新')):tr('检查更新')
  const info=!installed?tr('开发版本'):prepared?tr('版本 {0} 已就绪',latest):
   latest?tr('可更新至 {0} · 完整包 {1} MiB',latest,Math.ceil(size/1048576)):
   !source?tr('请选择可信的更新文件夹'):checkedFeed?tr('已是最新版本'):''
  const button=(cmd,text,kind='chip')=>'<button class="'+kind+'" data-update="'+cmd+'"'+(action?' disabled':'')+'>'+text+'</button>'
  const checking=['check','startup','scheduled'].includes(action)
  const canCancel=percent!==null||(checking&&installed&&/^https:\/\//i.test(source))
  const text=cancelling?tr('正在取消…'):retryAttempt?tr('网络连接中断，正在重试（{0}/2）…',retryAttempt):percent!==null?tr('正在下载 ·')+' '+percent+'%':
   checking?tr('正在检查…'):info
  let html='<div class="prefrow visual"><div>PhotoMind '+esc(version)+'<small role="status" id="updateProgress">'+
   esc(text)+'</small></div>'+
   (canCancel?'<button class="chip" data-update="cancel" '+(cancelling?'disabled':'')+`>${percent===null?tr('取消'):tr('取消下载')}</button>`:
    installed&&(source||prepared)?'<div class="row">'+
     (latest&&!prepared?button('check',tr('重新检查')):'')+button(operation,label,latest?'primary':'chip')+'</div>':'')+'</div>'
  if(installed){
   const modes={notify:tr('自动检查，提醒我下载'),download:tr('自动下载，提醒我重启'),manual:tr('仅手动检查')}
   if(source)html+=`<div class="prefrow visual"><div>${tr('更新方式')}<small>${tr('安装前会等待你确认重启。')}</small></div>`+
    `<select aria-label="${tr('更新方式')}" id="updateMode" `+(action?'disabled':'')+'>'+
    Object.entries(modes).map(([k,v])=>'<option value="'+k+'" '+(mode===k?'selected':'')+'>'+v+'</option>').join('')+'</select></div>'
   if(!prepared)html+=`<div class="prefrow visual"><div>${tr('更新位置')}<small title="`+esc(source||'')+'">'+esc(state.official?'GitHub Releases':source||tr('尚未设置'))+'</small></div><div class="row">'+
    (state.offerPublisher?button('official',tr('切换到 GitHub')):'')+
    (custom?button('reset',tr('恢复默认')):'')+button('folder',source?tr('更改文件夹'):tr('选择文件夹'))+'</div></div>'
  }
  if(message())html+='<div class="prefrow visual"><div>'+esc(message())+'</div>'+button('release','GitHub ↗')+'</div>'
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
 function schedule(retry){
  clearTimeout(timer)
  if(!retry)retries=0
  if(!state?.installed||!state.source||!state.automatic||state.latest)return
  // Only retry a failed feed check. Never loop on a cancelled or failed package.
  const delay=retry&&retries<2?[5,30][retries++]:12*60
  timer=setTimeout(()=>run('scheduled'),delay*60000)
 }
 async function run(cmd,args={}){
  if(action)return
  clearTimeout(timer)
  let followUp
  action=cmd;error='';percent=null;render()
  try{
   if(!state&&cmd==='startup'){
    state=await send('updates',null,{action:'status'})
    render()
   }
   const doc=cmd==='restart'?tabs.find(t=>t.id===current.returnTo):null
   const previous=state
   state=await send('updates',doc,{action:cmd,...args})
   // Changing policy used to leave a previously discovered offer idle indefinitely.
   const changed=cmd==='mode'&&state.mode!==previous?.mode||
    ['official','folder','reset'].includes(cmd)&&state.source!==previous?.source
   if(changed&&state.automatic&&state.source&&!state.prepared){
    if(state.latest&&state.mode==='download')followUp='download'
    else if(!state.latest&&!state.checkedFeed)followUp='scheduled'
   }
  }catch(e){
   error=e.message
   // A disconnected feed must leave the location and retry controls available.
   state=await send('updates',null,{action:'status'}).catch(()=>state)
  }
  finally{
   const retry=error&&!cancelling&&percent===null&&['startup','scheduled','check'].includes(cmd)
   retryAttempt=0;action='';percent=null;cancelling=false
   if(!followUp){render();schedule(retry)}
  }
  if(followUp)await run(followUp)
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
 return {open,start,retry,progress,canRestart,notice}
}
