// Loaded only when the plugin preferences page is opened.
export function createManager(command,use,failures,activity,schedule){
 let state,catalog=[],preview=null,remove='',busy=false,reading=false,cancelled=false
 let directory=null,query=''
 const updates=new Map()
 const button=(op,title,id='',style='chip')=>`<button type="button" class="${style}" data-plugin="${op}" data-id="${esc(id)}">${esc(title)}</button>`
 const permissions={'live.read':tr('读取实时绘制进度'),'live.layers':tr('查看图层名称与状态'),
  'live.stop':tr('请求停止本轮绘画'),'project.copy':tr('创建保存版副本'),'project.open':tr('打开同步后的原稿'),
  'shortcuts.configure':tr('查看快捷键，提议修改，需你确认'),
  'document.read':tr('读取画布尺寸、图层数量、版本与修改状态')}
 const slots={'live.workspace':tr('实时画布'),'live.status':tr('实时状态栏'),'settings.shortcuts':tr('快捷键设置'),'editor.status':tr('编辑器状态栏'),'editor.panel':tr('编辑器属性栏')}
 const requirement=pack=>pack.minHost?esc(tr('此插件需要 PhotoMind {0} 或更高版本。',pack.minHost)):''
 const changes=preview=>preview.update?[
  preview.added?.length?tr('新增权限　{0}',preview.added.map(p=>permissions[p]).join(' · ')):'',
  preview.removed?.length?tr('移除权限　{0}',preview.removed.map(p=>permissions[p]).join(' · ')):''
 ].filter(Boolean).map(s=>'<p class="packGrants">'+esc(s)+'</p>').join(''):''
 const capabilities=p=>p.languages?tr('语言包')+' · '+p.languages.map(uiLanguage.displayName).join(', '):[p.liveEditor?tr('需升级'):slots[p.view],p.swatches?.length?tr('{0} 个色样',p.swatches.length):'',p.canvases?.length?tr('{0} 个画布预设',p.canvases.length):'',
    p.commands?.length?tr('{0} 条指令模板',p.commands.length):'',p.tools?.length?tr('{0} 个绘画工具',p.tools.length):''].filter(Boolean).join(' · ')
 function info(pack,source,review=false,id='',state=''){
  const details=[...(pack.canvases||[]).map(c=>esc(c.name)+'　'+c.width+' × '+c.height),
    ...(review?pack.commands||[]:[]).map(c=>esc(c.name)+'　'+esc(c.text)),...(pack.tools||[]).map(esc)]
  const grants=pack.permissions?.map(p=>permissions[p]).join(' · ')
  const publisher=pack.id.startsWith('photomind.')&&!pack.liveEditor
  return `<div class="packName">${esc(publisher?tr(pack.name):pack.name)} <small>v${esc(pack.version)}</small>${state}
   ${publisher?`<small class="verified">${tr('PhotoMind 已签名')}</small>`:''}</div>
   <p>${esc(publisher?tr(pack.description):pack.description)}</p>
   <details ${review?'open':'data-inspect="'+esc(id)+'"'}><summary>${esc(capabilities(pack))}</summary>
   ${grants?'<p class="packGrants">'+esc(grants)+'</p>':`<p>${tr('仅含数据，不运行插件脚本')}</p>`}
   ${pack.swatches?'<div class="packColors">'+pack.swatches.map(c=>`<span title="${esc(c)}" style="background:${esc(c)}"></span>`).join('')+'</div>':''}
   <div class="packSource">${esc(pack.id)}　·　${esc(source)}${pack.minHost?'　·　'+requirement(pack):''}</div>${details.map(x=>'<p>'+x+'</p>').join('')}
   ${id?button('file',tr('从文件更新'),id):''}</details>`
 }
 function diagnostics(pack){
  if(!pack.view)return ''
  const s=activity.get(pack.id)
  const lines=s?[
   s.running?tr('运行中'):tr('已释放'),
   tr('启动 {0} 次，收到 {1} 次响应，合并 {2} 次更新',s.starts,s.replies,s.merged),
   s.first!=null?tr('最近首次响应 {0} ms，最慢消息 {1} ms',s.first,s.peak):'',
   s.errors?tr('视图异常 {0} 次',s.errors):''
  ].filter(Boolean):[tr('尚未启动')]
  return '<details class="packActivity"><summary>'+esc(tr('本次运行'))+'</summary>'+
   lines.map(text=>'<p>'+esc(text)+'</p>').join('')+'</details>'
 }
 function updateMessage(sub){
  return sub.ready?tr('版本 {0} 将在下次启动时应用',sub.version):
   sub.failed?tr('后台检查失败，可手动重试。'):
   sub.mode==='auto'?tr('仅自动应用已签名且无需新增授权的官方更新。'):
   sub.mode==='notify'?tr('每天检查一次原下载地址，更新前由你确认。'):''
 }
 function runtimeOptions({pack,runtime},issue){
  if(!runtime)return ''
  const title=tr('脚本运行方式'),label=runtime==='worker'?tr('浏览器兼容模式'):tr('独立进程')
  return `<details class="packShare" ${issue?'open':''}><summary>${esc(title+' · '+label)}</summary>
   <p>${tr('仅对可信的旧插件使用兼容模式。浏览器线程没有独立的内存上限。')}</p>
   <label class="packMode">${title}<select data-runtime="${esc(pack.id)}" aria-label="${esc(pack.name+' · '+title)}">
    <option value="process" ${runtime==='process'?'selected':''}>${tr('独立进程')}</option>
    <option value="worker" ${runtime==='worker'?'selected':''}>${tr('浏览器兼容模式')}</option>
   </select></label></details>`
 }
 function updateOptions({pack,subscription:sub}){
  if(!sub)return ''
  const modes=[['manual',tr('手动检查')],['notify',tr('仅通知')]]
  if(sub.automatic)modes.push(['auto',tr('自动更新')])
  const message=updateMessage(sub)
  return `<label class="packMode">${tr('更新方式')}<select data-mode="${esc(pack.id)}" aria-label="${esc(pack.name+' · '+tr('更新方式'))}">
   ${sub.mode===null?`<option value="" disabled selected>${esc(tr('未知的更新方式。'))}</option>`:''}
   ${modes.map(([v,s])=>`<option value="${v}" ${v===sub.mode?'selected':''}>${esc(s)}</option>`).join('')}</select></label>
   <p class="packPolicy" role="status" ${message?'':'hidden'}>${esc(message)}</p>`
 }
 const checkLabel=(upgrade,update)=>upgrade?tr('升级'):update?.repair?tr('修复插件'):
  update?.available?tr('查看更新 {0}',update.version):tr('检查更新')
 function refresh(changes){
  if(!state)return
  const pane=$('#packResults')
  for(const {id,version,subscription} of changes){
   const row=state.installed.find(r=>r.pack.id===id)
   if(!subscription||row?.pack.version!==version||row.subscription?.mode!==subscription.mode)continue
   row.subscription=subscription
   const item=pane?.querySelector(`[data-pack="${id}"]`)
   if(!item)continue
   const note=item.querySelector('.packPolicy')
   note.textContent=updateMessage(subscription)
   note.hidden=!note.textContent
   const check=item.querySelector('[data-plugin="check"]')
   if(check&&!updates.has(id)){
    check.textContent=checkLabel(row.upgrade,{available:!!subscription.version,version:subscription.version})
    check.className=row.upgrade||subscription.version?'primary':'chip'
   }
  }
 }
 function installed(row){
  const {pack,source,previous,enabled,upgrade}=row,id=pack.id
  const issue=failures.get(id),update=updates.get(id)||
   (row.subscription?.version&&{available:true,version:row.subscription.version})
  const shared=state.shared.has(id)
  const share=shared||enabled&&(pack.tools?.length||pack.canvases?.length||pack.swatches?.length)
  const label=checkLabel(upgrade,update)
  const buttons=id===remove?button('back',tr('取消'))+button('remove',tr('确认移除'),id,'primary'):
   (enabled&&!issue&&pack.view==='settings.shortcuts'?`<button class="chip" data-act="help">${tr('配置快捷键')}</button>`:'')+
   (enabled&&pack.languages?`<button class="chip" data-act="settings">${tr('显示语言')}</button>`:'')+
   button('check',label,id,upgrade||update?.available?'primary':'chip')+
   (previous?button('rollback',tr('回退到 {0}',previous),id):'')+button('ask',tr('移除'),id)+
   (upgrade||row.compatible===false?'':button(enabled?'disable':'enable',enabled?tr('停用'):tr('启用'),id,enabled?'chip':'primary'))+
   (issue?button('retry',tr('重试'),id,'primary'):'')
  const status=`<small class="packState ${enabled&&!issue?'on':''}">${upgrade?tr('待升级'):issue?tr('视图已暂停'):enabled?tr('已启用'):tr('已停用')}</small>`
  return `<div class="prefrow pack" data-pack="${esc(id)}"><div>${info(pack,source,false,id,status)}
   ${enabled?diagnostics(pack):''}
   ${updateOptions(row)}
   ${runtimeOptions(row,issue)}
   ${share?`<details class="packShare"><summary>${shared?tr('已与本机 Agent 共享'):tr('与本机 Agent 共享')}</summary>
    <p>${tr('只共享画法、色板和画布预设。停用、更新或移除插件会停止共享。')}</p>
    ${button(shared?'unpublish':'publish',shared?tr('停止共享'):tr('允许共享'),id)}</details>`:''}
   ${issue?`<p class="packFailure" role="status">${esc(issue.reason)}</p>`:''}
   ${update?.error?`<p class="packFailure">${esc(update.error)}</p>`:''}
   ${row.compatible===false?`<p>${requirement(pack)}</p>`:''}
   ${upgrade?`<p>${tr('已改为独立插件，升级后可继续使用。')}</p>`:''}
   ${remove===id?`<p>${tr('将移除插件和它的旧版本，保留作品及已另存的工具。')}</p>`:''}</div>
   <div class="row">${buttons}</div></div>`
 }
 // Search the complete catalog in memory. Only materialize the current
 // pages and the controls a person can actually interact with.
 const pageSize=24, pages=[0,0,0]
 function listings(){
  const taken=new Set(state.installed.map(row=>row.pack.id))
  const entry=(fields,html)=>({text:fields.join(' ').toLowerCase(),html})
  const mine=state.installed.map(row=>{
   const {pack:p,source,enabled}=row
   const labels=[p.id,p.name,p.version,p.description,source,p.minHost,...(p.tools||[]),
    ...(p.commands||[]),enabled?tr('已启用'):tr('已停用')]
   if(p.id.startsWith('photomind.'))labels.push(tr(p.name),tr(p.description))
   return entry(labels,()=>installed(row))
  })
  for(const id of state.deferred||[]){
   taken.add(id)
   mine.push(entry([id],()=>`<div class="prefrow pack" data-pack="${esc(id)}"><div><div class="packName">${esc(id)}</div>
    <p>${tr('当前版本无法管理此插件。安装记录已保留，请升级 PhotoMind。')}</p></div></div>`))
  }
  const start=catalog.filter(({id})=>!taken.has(id)).map(({id,name,description,local})=>
   entry([id,name,description,tr(name),tr(description)],()=>`<div class="prefrow pack" data-pack="${esc(id)}">
    <div><div class="packName">${esc(tr(name))}<small class="packState">${tr('未安装')}</small></div>
    <p>${esc(tr(description))}</p></div><div class="row">
    ${button('official',local?tr('获取插件'):tr('下载'),id,'primary')}</div></div>`))
  const more=(directory||[]).filter(({id})=>!taken.has(id)).map(({id,name,description,repository})=>
   entry([id,name,description,repository],()=>`<div class="prefrow pack" data-pack="${esc(id)}">
    <div><div class="packName">${esc(name)}</div><p>${esc(description)}</p>
    <div class="packSource">${esc(repository)} · ${esc(id)}</div></div>
    ${button('listed',tr('下载'),id)}</div>`))
  return [
   [tr('已安装'),mine,state.installed.length>1?button('all',tr('检查全部更新')):''],
   [tr('可用插件'),start],[tr('社区插件'),more]
  ]
 }
 function search(node){
  const input=node.querySelector('#packSearch'),results=node.querySelector('#packResults')
  if(!input)return
  const groups=listings()
  // Read only the expanded item's template bodies and earlier revisions.
  // A rerender or navigation detaches the destination of an in-flight reply.
  results.addEventListener('toggle',async({target})=>{
   const id=target.dataset.inspect
   if(!target.open||!id||target.querySelector('.packExtras'))return
   const row=state?.installed.find(item=>item.pack.id===id)
   if(!row||!row.previous&&!row.pack.commands?.length)return
   const extra=document.createElement('div')
   extra.className='packExtras'
   extra.textContent=tr('正在读取…')
   target.append(extra)
   try{
    const data=await command({op:'details',id,version:row.pack.version})
    if(!extra.isConnected)return
    extra.innerHTML=data.commands.map(c=>`<p>${esc(c.name)}　${esc(c.text)}</p>`).join('')+
     (data.older.length?`<p>${tr('更早版本')}</p><div class="row">${data.older.map(version=>
      `<button class="chip" data-plugin="rollback" data-id="${esc(id)}" data-target="${esc(version)}">${esc(tr('回退到 {0}',version))}</button>`).join('')}</div>`:'')
   }catch(error){extra.remove();if(target.isConnected)node.querySelector('#packMessage').textContent=error.message}
  },true)
  function draw(){
   const term=query.trim().toLowerCase()
   results.innerHTML=groups.map(([title,all,action=''],i)=>{
    const rows=term?all.filter(r=>r.text.includes(term)):all
    const last=Math.ceil(rows.length/pageSize)-1
    if(last<0)return ''
    const page=pages[i]=Math.min(last,Math.max(0,pages[i])),first=page*pageSize
    const nav=last?`<div class="row packPages">
     <button class="chip" data-turn="-1" ${page?'':'disabled'}>${tr('上一页')}</button>
     <span aria-live="polite">${page+1} / ${last+1}</span>
     <button class="chip" data-turn="1" ${page<last?'':'disabled'}>${tr('下一页')}</button></div>`:''
    return `<section class="packGroup" data-group="${i}">
     <div class="row packSection"><h3>${esc(title)}</h3>${nav}${action}</div>
     ${rows.slice(first,first+pageSize).map(r=>r.html()).join('')}${nav}</section>`
   }).join('')
   node.querySelector('#packEmpty').hidden=!!results.childElementCount
  }
  results.onclick=e=>{
   const b=e.target.closest('[data-turn]')
   if(!b||busy)return
   const group=b.closest('[data-group]').dataset.group
   pages[group]+=Number(b.dataset.turn)
   draw()
   const current=results.querySelector(`[data-group="${group}"]`)
   current.scrollIntoView({block:'start'})
   const nav=current.querySelector('.packPages')
   const next=nav.querySelector(`[data-turn="${b.dataset.turn}"]:enabled`)||nav.querySelector(':enabled')
   next?.focus({preventScroll:true})
  }
  input.value=query
  input.oninput=()=>{query=input.value;pages.fill(0);draw()}
  draw()
 }
 function render(node,message=''){
  if(!node.isConnected)return
  const install=preview?.repair?tr('修复插件'):preview?.resume?tr('升级并启用'):preview?.update?tr('更新'):tr('安装')
  node.innerHTML=`<div class="prefTitle row"><h2>${esc(node.getAttribute('aria-label'))}</h2>
    ${preview?'':`<div class="row sources">${button('file',tr('从文件安装'))}${button('link',tr('从网址安装'))}</div>`}</div>
   <div id="packUrl" class="row" hidden><input class="field" type="url" placeholder="https://…/example.pmpack" aria-label="${tr('插件下载地址')}">
    ${button('url',tr('下载'),'','primary')}${button('back',tr('取消'))}</div>
   <div class="packControls"><div id="packMessage" role="status"></div>
    ${preview?'':`<div class="row packFind"><input id="packSearch" type="search" placeholder="${tr('搜索插件')}" aria-label="${tr('搜索插件')}">
    ${button('directory',directory?tr('刷新目录'):tr('获取更多插件'))}</div>`}</div>
   ${preview?`<h3>${preview.update?tr('确认更新'):tr('确认安装')}</h3><div class="prefrow pack">
    <div>${info(preview.pack,preview.source,true)}
    ${changes(preview)}
    ${preview.moved?`<p>${tr('插件来源已更换，更新后需重新启用。')}</p>`:preview.expanded&&!preview.resume?`<p>${tr('插件权限已变化，更新后需重新启用。')}</p>`:''}
    ${preview.pack.view&&!preview.pack.id.startsWith('photomind.')?`<p>${tr('含社区脚本，仅安装你信任的来源。')}</p>`:''}</div>
    <div class="row">${button('back',tr('取消'))}${button('install',install,'','primary')}</div></div>`:
    '<div id="packResults"></div><p id="packEmpty" role="status" hidden>'+esc(tr('没有匹配的插件'))+'</p>'}`
  search(node)
  node.querySelector('#packMessage').textContent=message||state.error||''
  node.onchange=e=>{
   const {runtime,mode}=e.target.dataset,id=runtime||mode
   if(id&&!busy)run(node,{op:runtime?'runtime':'updateMode',id,mode:e.target.value,version:state.installed.find(r=>r.pack.id===id).pack.version})
  }
  node.onclick=e=>{
   const btn=e.target.closest('[data-plugin]')
   if(!btn||busy)return
   const {plugin:op,id}=btn.dataset
   if(op==='link'){
    node.querySelector('#packUrl').hidden=false
    node.querySelector('#packUrl input').focus()
   }else if(op==='back'||op==='ask'){
    const previous=preview?.pack.id
    if(preview)command({op:'cancel'}).catch(()=>{})
    preview=null;remove=op==='ask'?id:'';render(node)
    if(previous)node.querySelector(`[data-pack="${previous}"] :is(summary,button)`)?.focus()
   }else if(op==='retry'){
    use(state.active,state.bindings,id)
    render(node,tr('下次打开对应页面时重试。'))
   }else if(op==='listed'){
    const item=directory?.find(p=>p.id===id)
    if(item)run(node,{op:'url',id,url:item.url})
   }
   else run(node,{op,id,target:btn.dataset.target,version:state.installed.find(r=>r.pack.id===id)?.pack.version,
     url:op==='url'?node.querySelector('#packUrl input').value:undefined,
     ticket:op==='install'?preview.ticket:undefined,resume:op==='install'&&!!preview?.resume})
  }
 }
 function cancelRead(){
  if(!reading||cancelled)return
  cancelled=true
  command({op:'cancel'}).catch(()=>{})
 }
 async function scan(node,status){
  updates.clear()
  let available=0,errors=0,n=0
  for(const {pack} of state.installed){
   const progress=++n+' / '+state.installed.length
   status.textContent=tr('正在检查…')+' '+progress+'　'+pack.name+'　'
   try{
    const result=await command({op:'check',id:pack.id,probe:true})
    if(cancelled||!node.isConnected)break
    if(result.available){updates.set(pack.id,result);available++}
   }catch(e){
    if(cancelled||!node.isConnected)break
    updates.set(pack.id,{error:e.message})
    errors++
   }
  }
  return cancelled?tr('已取消检查'):tr('可更新或修复 {0} 个，检查失败 {1} 个。',available,errors)
 }
 async function run(node,args){
  if(busy)return
  busy=true
  const op=args.op,status=node.querySelector('#packMessage'),pending=preview
  for(const b of node.querySelectorAll('button,select,#packSearch'))b.disabled=true
  cancelled=false
  reading=['all','check','url','official','file','directory'].includes(op)
  let progress
  if(status&&reading){
   progress=document.createElement('span')
   progress.textContent=op==='check'?tr('正在检查…'):tr('正在读取…')
   const cancel=document.createElement('button')
   cancel.textContent=tr('取消');cancel.onclick=cancelRead
   status.replaceChildren(progress,cancel)
  }
  let message='',refreshed=false
  try{
   if(op==='all'){message=await scan(node,progress);return}
   const data=await command(args)
   if(reading&&cancelled){preview=null;message=tr('已取消检查');return}
   if(data.catalog)catalog=data.catalog
   if(data.directory){
    directory=data.directory
    refreshed=true
    message=tr('目录已更新')
   }
   if(data.state){
    if(op!=='runtime'&&(data.changed||op==='updateMode'))updates.delete(data.changed||args.id)
    const languageChange=pending?.pack.languages||state?.installed.find(x=>x.pack.id===args.id)?.pack.languages
    state={...data.state,shared:new Set(data.state.shared)};schedule(state.scheduled,state.offers)
    if(!['updateMode','publish','unpublish'].includes(op))use(state.active,state.bindings,data.changed)
    preview=null;remove=''
    if(op==='install'){
     query=''
     const index=state.installed.findIndex(x=>x.pack.id===pending.pack.id)
     pages[0]=Math.floor(index/pageSize)
     const enabled=state.installed[index]?.enabled
     message=args.resume?tr('已升级并启用'):pending.update?tr('已更新'):tr('已安装')
     if(!enabled)message+=tr('，启用后生效')
    }
    if(op==='rollback')message=tr('已恢复 {0}',state.installed.find(x=>x.pack.id===args.id).pack.version)
    if(op==='updateMode'||op==='runtime')message=tr('已保存')
    if(languageChange&&uiLanguage.notice())message=uiLanguage.notice()
   }else if(data.current){updates.delete(args.id);preview=null;message=data.older?tr('已安装的版本更新，保留当前版本。'):tr('已是最新版本')}
   else if(data.pack){preview=data;remove=''}
   else if(data.cancelled)preview=null
  }catch(e){
   message=e.message
   preview=null
  }finally{
   busy=reading=false
   if(!node.isConnected){
    state=preview=null
    updates.clear()
    if($('#pluginPane'))open()
   }else if(state){
    render(node,message)
    if(op==='updateMode')node.querySelector(`[data-mode="${args.id}"]`)?.focus({preventScroll:true})
    if(op==='runtime'){
     const field=node.querySelector(`[data-runtime="${args.id}"]`)
     if(field){field.closest('details').open=true;field.focus({preventScroll:true})}
    }
    if(preview)node.querySelector('summary')?.focus()
    if(op==='install'&&pending)node.querySelector(`[data-pack="${pending.pack.id}"] summary`)?.focus()
    if(refreshed)node.querySelector('[data-pack]:not([hidden]) [data-plugin=listed]')?.closest('[data-pack]').scrollIntoView({block:'nearest'})
   }
   else node.textContent=message
  }
 }
 function open(){
  const node=$('#pluginPane')
  node.textContent=tr('正在读取插件…')
  preview=null;remove=''
  run(node,{op:'list'})
 }
 function close(){
  cancelRead()
  if(preview&&!busy)command({op:'cancel'}).catch(()=>{})
  updates.clear()
  if(!busy)state=null
  preview=null;remove='';query='';pages.fill(0)
 }
 return {open,close,refresh}
}
