// Loaded only when the plugin preferences page is opened.
export function createManager(command,use){
 let state,catalog=[],preview=null,remove='',busy=false
 const button=(op,title,id='',style='chip')=>`<button type="button" class="${style}" data-plugin="${op}" data-id="${esc(id)}">${esc(title)}</button>`
 const permissions={'live.read':'读取实时绘制进度','live.layers':'查看图层名称与状态',
  'live.stop':'请求停止本轮绘画','project.copy':'创建保存版副本','project.open':'打开同步后的原稿',
  'shortcuts.configure':'查看快捷键，提议修改，需你确认'}
 const slots={'live.workspace':'实时画布','live.status':'实时状态栏','settings.shortcuts':'快捷键设置'}
 const capabilities=p=>[p.liveEditor?'需升级':slots[p.view],p.swatches?.length?p.swatches.length+' 个色样':'',p.canvases?.length?p.canvases.length+' 个画布预设':'',
    p.commands?.length?p.commands.length+' 条指令模板':'',p.tools?.length?p.tools.length+' 个绘画工具':''].filter(Boolean).join(' · ')
 function info(pack,source,review=false,id='',state=''){
  const details=[...(pack.canvases||[]).map(c=>esc(c.name)+'　'+c.width+' × '+c.height),
    ...(pack.commands||[]).map(c=>esc(c.name)+'　'+esc(c.text)),...(pack.tools||[]).map(esc)]
  const grants=pack.permissions?.map(p=>permissions[p]).join('、')
  const publisher=pack.id.startsWith('photomind.')&&!pack.liveEditor
  return `<div class="packName">${esc(pack.name)} <small>v${esc(pack.version)}</small>${state}
   ${publisher?'<small class="verified">PhotoMind 已签名</small>':''}</div>
   <p>${esc(pack.description)}</p>
   <details ${review?'open':''}><summary>${esc(capabilities(pack))}</summary>
   ${grants?'<p class="packGrants">'+esc(grants)+'</p>':'<p>仅含数据，不运行插件脚本</p>'}
   ${pack.swatches?'<div class="packColors">'+pack.swatches.map(c=>`<span title="${esc(c)}" style="background:${esc(c)}"></span>`).join('')+'</div>':''}
   <div class="packSource">${esc(pack.id)}　·　${esc(source)}</div>${details.map(x=>'<p>'+x+'</p>').join('')}
   ${id?button('file','从文件更新',id):''}</details>`
 }
 function installed(row){
  const {pack,source,previous,enabled,upgrade}=row,id=pack.id
  const buttons=id===remove?button('back','取消')+button('remove','确认移除',id,'primary'):
   (enabled&&pack.view==='settings.shortcuts'?'<button class="chip" data-act="help">配置快捷键</button>':'')+
   (upgrade?button('check','升级',id,'primary'):button('check','检查更新',id))+
   (previous?button('rollback','回退到 '+previous,id):'')+button('ask','移除',id)+
   (upgrade?'':button(enabled?'disable':'enable',enabled?'停用':'启用',id,enabled?'chip':'primary'))
  const state=`<small class="packState ${enabled?'on':''}">${upgrade?'待升级':enabled?'已启用':'已停用'}</small>`
  return `<div class="prefrow pack" data-pack="${esc(id)}"><div>${info(pack,source,false,id,state)}
   ${upgrade?'<p>已改为独立插件，升级后可继续使用。</p>':''}
   ${remove===id?'<p>将移除插件和它的旧版本，保留作品及已另存的工具。</p>':''}</div>
   <div class="row">${buttons}</div></div>`
 }
 function render(node,message=''){
  if(!node.isConnected)return
  const start=catalog.filter(({id})=>!state.installed.some(x=>x.pack.id===id)).map(({id,name,description,local})=>
   `<div class="prefrow pack" data-pack="${esc(id)}">
   <div><div class="packName">${esc(name)}<small class="packState">未安装</small></div>
   <p>${esc(description)}</p></div><div class="row">
   ${button('official',local?'获取插件':'下载',id,'primary')}</div></div>`).join('')
  const install=preview?.resume?'升级并启用':preview?.update?'更新':'安装'
  node.innerHTML=`<div class="prefTitle row"><h2>${esc(node.getAttribute('aria-label'))}</h2>
    <div class="row sources">${button('file','从文件安装')}${button('link','从网址安装')}</div></div>
   <div id="packUrl" class="row" hidden><input class="field" type="url" placeholder="https://…/example.pmpack" aria-label="插件下载地址">
    ${button('url','下载','','primary')}${button('back','取消')}</div>
   <div id="packMessage" role="status"></div>
   ${preview?`<h3>${preview.update?'确认更新':'确认安装'}</h3><div class="prefrow pack">
    <div>${info(preview.pack,preview.source,true)}
    ${preview.moved?'<p>插件来源已更换，更新后需重新启用。</p>':preview.expanded&&!preview.resume?'<p>插件权限已变化，更新后需重新启用。</p>':''}
    ${preview.pack.view&&!preview.pack.id.startsWith('photomind.')?'<p>含社区脚本，仅安装你信任的来源。</p>':''}</div>
    <div class="row">${button('back','取消')}${button('install',install,'','primary')}</div></div>`:''}
   ${state.installed.length?'<h3>已安装</h3>'+state.installed.map(installed).join(''):''}
   ${start&&!preview?'<h3>可用插件</h3>'+start:''}`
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
   status.textContent=op==='check'?'正在检查…':'正在读取…'
   const cancel=document.createElement('button')
   cancel.textContent='取消';cancel.onclick=()=>command({op:'cancel'}).catch(()=>{})
   status.append(cancel)
  }
  let message=''
  try{
   const data=await command(args)
   if(data.catalog)catalog=data.catalog
   if(data.state){
    state=data.state;use(state.active,state.bindings);preview=null;remove=''
    if(op==='install'){
     const enabled=state.installed.some(x=>x.pack.id===pending.pack.id&&x.enabled)
     message=args.resume?'已升级并启用':pending.update?'已更新':'已安装'
     if(!enabled)message+='，启用后生效'
    }
    if(op==='rollback')message='已恢复上一版本'
   }else if(data.current){preview=null;message=data.older?'已安装的版本更新，保留当前版本。':'已是最新版本'}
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
  node.textContent='正在读取插件…'
  preview=null;remove=''
  run(node,{op:'list'})
 }
 return {open}
}
