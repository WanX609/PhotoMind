// Loaded only when the plugin preferences page is opened.
export function createManager(command,use){
 let state,catalog=[],preview=null,remove='',busy=false
 const button=(op,title,id='',style='chip')=>`<button type="button" class="${style}" data-plugin="${op}" data-id="${esc(id)}">${esc(title)}</button>`
 const permissions={'live.read':tr('读取实时绘制进度'),'live.layers':tr('查看图层名称与状态'),
  'live.stop':tr('请求停止本轮绘画'),'project.copy':tr('创建保存版副本'),'project.open':tr('打开同步后的原稿'),
  'shortcuts.configure':tr('查看快捷键，提议修改，需你确认')}
 const slots={'live.workspace':tr('实时画布'),'live.status':tr('实时状态栏'),'settings.shortcuts':tr('快捷键设置')}
 const capabilities=p=>p.languages?tr('语言包')+' · '+p.languages.map(uiLanguage.displayName).join(', '):[p.liveEditor?tr('需升级'):slots[p.view],p.swatches?.length?tr('{0} 个色样',p.swatches.length):'',p.canvases?.length?tr('{0} 个画布预设',p.canvases.length):'',
    p.commands?.length?tr('{0} 条指令模板',p.commands.length):'',p.tools?.length?tr('{0} 个绘画工具',p.tools.length):''].filter(Boolean).join(' · ')
 function info(pack,source,review=false,id='',state=''){
  const details=[...(pack.canvases||[]).map(c=>esc(c.name)+'　'+c.width+' × '+c.height),
    ...(pack.commands||[]).map(c=>esc(c.name)+'　'+esc(c.text)),...(pack.tools||[]).map(esc)]
  const grants=pack.permissions?.map(p=>permissions[p]).join(' · ')
  const publisher=pack.id.startsWith('photomind.')&&!pack.liveEditor
  return `<div class="packName">${esc(publisher?tr(pack.name):pack.name)} <small>v${esc(pack.version)}</small>${state}
   ${publisher?`<small class="verified">${tr('PhotoMind 已签名')}</small>`:''}</div>
   <p>${esc(publisher?tr(pack.description):pack.description)}</p>
   <details ${review?'open':''}><summary>${esc(capabilities(pack))}</summary>
   ${grants?'<p class="packGrants">'+esc(grants)+'</p>':`<p>${tr('仅含数据，不运行插件脚本')}</p>`}
   ${pack.swatches?'<div class="packColors">'+pack.swatches.map(c=>`<span title="${esc(c)}" style="background:${esc(c)}"></span>`).join('')+'</div>':''}
   <div class="packSource">${esc(pack.id)}　·　${esc(source)}</div>${details.map(x=>'<p>'+x+'</p>').join('')}
   ${id?button('file',tr('从文件更新'),id):''}</details>`
 }
 function installed(row){
  const {pack,source,previous,enabled,upgrade}=row,id=pack.id
  const buttons=id===remove?button('back',tr('取消'))+button('remove',tr('确认移除'),id,'primary'):
   (enabled&&pack.view==='settings.shortcuts'?`<button class="chip" data-act="help">${tr('配置快捷键')}</button>`:'')+
   (enabled&&pack.languages?`<button class="chip" data-act="settings">${tr('显示语言')}</button>`:'')+
   (upgrade?button('check',tr('升级'),id,'primary'):button('check',tr('检查更新'),id))+
   (previous?button('rollback',tr('回退到 {0}',previous),id):'')+button('ask',tr('移除'),id)+
   (upgrade?'':button(enabled?'disable':'enable',enabled?tr('停用'):tr('启用'),id,enabled?'chip':'primary'))
  const state=`<small class="packState ${enabled?'on':''}">${upgrade?tr('待升级'):enabled?tr('已启用'):tr('已停用')}</small>`
  return `<div class="prefrow pack" data-pack="${esc(id)}"><div>${info(pack,source,false,id,state)}
   ${upgrade?`<p>${tr('已改为独立插件，升级后可继续使用。')}</p>`:''}
   ${remove===id?`<p>${tr('将移除插件和它的旧版本，保留作品及已另存的工具。')}</p>`:''}</div>
   <div class="row">${buttons}</div></div>`
 }
 function render(node,message=''){
  if(!node.isConnected)return
  const start=catalog.filter(({id})=>!state.installed.some(x=>x.pack.id===id)).map(({id,name,description,local})=>
   `<div class="prefrow pack" data-pack="${esc(id)}">
   <div><div class="packName">${esc(tr(name))}<small class="packState">${tr('未安装')}</small></div>
   <p>${esc(tr(description))}</p></div><div class="row">
   ${button('official',local?tr('获取插件'):tr('下载'),id,'primary')}</div></div>`).join('')
  const install=preview?.resume?tr('升级并启用'):preview?.update?tr('更新'):tr('安装')
  node.innerHTML=`<div class="prefTitle row"><h2>${esc(node.getAttribute('aria-label'))}</h2>
    <div class="row sources">${button('file',tr('从文件安装'))}${button('link',tr('从网址安装'))}</div></div>
   <div id="packUrl" class="row" hidden><input class="field" type="url" placeholder="https://…/example.pmpack" aria-label="${tr('插件下载地址')}">
    ${button('url',tr('下载'),'','primary')}${button('back',tr('取消'))}</div>
   <div id="packMessage" role="status"></div>
   ${preview?`<h3>${preview.update?tr('确认更新'):tr('确认安装')}</h3><div class="prefrow pack">
    <div>${info(preview.pack,preview.source,true)}
    ${preview.moved?`<p>${tr('插件来源已更换，更新后需重新启用。')}</p>`:preview.expanded&&!preview.resume?`<p>${tr('插件权限已变化，更新后需重新启用。')}</p>`:''}
    ${preview.pack.view&&!preview.pack.id.startsWith('photomind.')?`<p>${tr('含社区脚本，仅安装你信任的来源。')}</p>`:''}</div>
    <div class="row">${button('back',tr('取消'))}${button('install',install,'','primary')}</div></div>`:''}
   ${state.installed.length?`<h3>${tr('已安装')}</h3>`+state.installed.map(installed).join(''):''}
   ${start&&!preview?`<h3>${tr('可用插件')}</h3>`+start:''}`
  node.querySelector('#packMessage').textContent=message||state.error||''
  node.onclick=e=>{
   const btn=e.target.closest('[data-plugin]')
   if(!btn||busy)return
   const {plugin:op,id}=btn.dataset
   if(op==='link'){
    node.querySelector('#packUrl').hidden=false
    node.querySelector('#packUrl input').focus()
   }else if(op==='back'){
    if(preview)command({op:'cancel'}).catch(()=>{})
    preview=null;remove='';render(node)
   }else if(op==='ask'){preview=null;remove=id;render(node)}
   else run(node,{op,id,url:op==='url'?node.querySelector('#packUrl input').value:undefined,
     ticket:op==='install'?preview.ticket:undefined,resume:op==='install'&&!!preview?.resume})
  }
 }
 async function run(node,args){
  if(busy)return
  busy=true
  const op=args.op,status=node.querySelector('#packMessage'),pending=preview
  for(const b of node.querySelectorAll('button'))b.disabled=true
  if(status&&['check','url','official'].includes(op)){
   status.textContent=op==='check'?tr('正在检查…'):tr('正在读取…')
   const cancel=document.createElement('button')
   cancel.textContent=tr('取消');cancel.onclick=()=>command({op:'cancel'}).catch(()=>{})
   status.append(cancel)
  }
  let message=''
  try{
   const data=await command(args)
   if(data.catalog)catalog=data.catalog
   if(data.state){
    const languageChange=pending?.pack.languages||state?.installed.find(x=>x.pack.id===args.id)?.pack.languages
    state=data.state;use(state.active,state.bindings);preview=null;remove=''
    if(op==='install'){
     const enabled=state.installed.some(x=>x.pack.id===pending.pack.id&&x.enabled)
     message=args.resume?tr('已升级并启用'):pending.update?tr('已更新'):tr('已安装')
     if(!enabled)message+=tr('，启用后生效')
    }
    if(op==='rollback')message=tr('已恢复上一版本')
    if(languageChange&&uiLanguage.notice())message=uiLanguage.notice()
   }else if(data.current){preview=null;message=data.older?tr('已安装的版本更新，保留当前版本。'):tr('已是最新版本')}
   else if(data.pack){preview=data;remove=''}
  }catch(e){
   message=e.message
   preview=null
  }finally{
   busy=false
   if(!node.isConnected){
    if($('#pluginPane'))open()
   }else if(state)render(node,message)
   else node.textContent=message
  }
 }
 function open(){
  const node=$('#pluginPane')
  node.textContent=tr('正在读取插件…')
  preview=null;remove=''
  run(node,{op:'list'})
 }
 return {open}
}
