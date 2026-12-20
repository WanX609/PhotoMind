'use strict'

// UI strings stay out of protocol keys, logs, filenames and history labels.
// A missing locale always falls back to the complete bundled vocabulary.
const deskText={
  startup:tr('启动'),resume:tr('恢复上次打开的工程标签'),lazy:tr('切换到画布时加载，不自动连接 Agent。'),
  closed:tr('重新打开关闭的工程'),storage:tr('存储'),cache:tr('画布预览缓存'),clear:tr('清理'),empty:tr('无缓存'),
  working:tr('计算中…'),logs:tr('打开日志'),report:tr('问题反馈'),privacy:tr('内容仅供复制，不自动发送。'),
  support:tr('诊断与反馈'),copy:tr('复制反馈'),copied:tr('已复制'),select:tr('请按 Ctrl C 复制'),retry:tr('重试'),
  observe:tr('遇到的问题'),steps:tr('复现步骤'),partial:tr('部分预览正被使用，请稍后重试。'),
  safe:tr('仅清理可重新生成的画布预览和缩略图。'),reset:tr('恢复默认'),done:tr('已清理预览缓存')
}

function workspaceOptions(pane,send,restore,change){
 const t=deskText
 const row=(label,note,button)=>'<div class="prefrow visual"><div>'+label+
  (note?'<small>'+note+'</small>':'')+'</div>'+button+'</div>'
 const act=(id,name)=>'<button id="'+id+'" class="chip">'+name+'</button>'
 pane.innerHTML='<h3>'+t.startup+'</h3><label class="prefrow visual"><div>'+t.resume+
  '<small>'+t.lazy+'</small></div><input id="prefTabs" type="checkbox" '+(restore?'checked':'')+'></label>'+
  row(t.closed,'',keymap.hint('reopenTab'))+
  '<h3>'+t.storage+'</h3><section id="diskInfo" aria-live="polite">'+t.working+'</section>'+
  '<h3>'+t.support+'</h3><section id="diagnostics"></section><p role="alert"></p>'
 pane.querySelector('#prefTabs').onchange=e=>change(e.target.checked)
 const error=pane.querySelector('[role=alert]'),disk=pane.querySelector('#diskInfo')
 const local=()=>read('nativeCovers','{}')
 const formatBytes=n=>n<1024?' '+n+' B':' '+new Intl.NumberFormat(document.documentElement.lang||'zh-CN',
  {maximumFractionDigits:1}).format(n<1048576?n/1024:n/1048576)+(n<1048576?' KB':' MB')
 function feedback(data){
  const lines=[t.observe,'','',t.steps,'','','PhotoMind '+data.version+' · Windows '+data.os+' · WebView2 '+data.webview,...data.events]
  modal(t.report,'<textarea id="issueText" class="field" spellcheck="false" aria-label="'+t.report+'">'+
   esc(lines.join('\n'))+'</textarea><div class="row"><small>'+t.privacy+'</small><i class="spacer"></i>'+act('copyIssue',t.copy)+'</div>')
  $('#copyIssue').onclick=e=>{
   const field=$('#issueText')
   field.select()
   e.currentTarget.textContent=document.execCommand('copy')?t.copied:t.select
  }
 }
 async function refresh(action){
  error.textContent=''
  const clearing=action==='clear'
  if(clearing)disk.querySelector('button').disabled=true
  try{
   const data=await send('support',null,{action})
   if(clearing)desktop.library.clearCovers()
   if(!pane.isConnected)return
   const bytes=data.bytes+(local().length>2?local().length*2:0)
   disk.innerHTML=row(t.cache+' · '+(bytes?formatBytes(bytes):t.empty),t.safe,act('clearCache',t.clear))
   const clear=disk.querySelector('button')
   clear.disabled=!bytes&&!data.skipped
   clear.onclick=()=>refresh('clear')
   const info=pane.querySelector('#diagnostics')
   info.innerHTML=row('PhotoMind '+esc(data.version),'Windows '+esc(data.os)+' · WebView2 '+esc(data.webview),
    '<div class="row">'+act('openLogs',t.logs)+act('reportIssue',t.report)+'</div>')
   info.querySelector('#reportIssue').onclick=()=>feedback(data)
   info.querySelector('#openLogs').onclick=()=>send('support',null,{action:'logs'}).catch(e=>error.textContent=e.message)
   if(data.skipped)error.textContent=t.partial
   else if(clearing)toast(t.done)
  }catch(e){
   error.textContent=e.message
   disk.innerHTML=act('supportRetry',t.retry)
   disk.querySelector('button').onclick=()=>refresh('info')
  }
 }
 refresh('info')
}
