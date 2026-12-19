'use strict'

// The drawing client and its headless API have no dependency on this registry.
function createPluginUI(send){
 const official='photomind.collaboration'
 let active=[],state,remote=false,preview=null,remove='',busy=false
 const command=args=>send('plugins',null,args)
 const use=packs=>{active=packs||[]}
 const button=(op,title,id='',style='chip')=>`<button type="button" class="${style}" data-plugin="${op}" data-id="${esc(id)}">${esc(title)}</button>`
 const capabilities=p=>[p.liveEditor?'实时画布与交接':'',p.canvases?.length?p.canvases.length+' 个画布预设':'',
    p.commands?.length?p.commands.length+' 条指令模板':''].filter(Boolean).join(' · ')
 function info(pack,source){
  const details=[...(pack.canvases||[]).map(c=>esc(c.name)+'　'+c.width+' × '+c.height),
    ...(pack.commands||[]).map(c=>esc(c.name)+'　'+esc(c.text))]
  return `<div class="packName">${esc(pack.name)} <small>v${esc(pack.version)}</small></div>
   <p>${esc(pack.description)}</p><details><summary>${esc(capabilities(pack))}</summary>
   <div class="packSource">${esc(pack.id)}　·　${esc(source)}</div>${details.map(x=>'<p>'+x+'</p>').join('')}</details>`
 }
 function installed(row){
  const {pack,source,previous,enabled}=row,id=pack.id
  const buttons=id===remove?button('back','取消')+button('remove','确认移除',id,'primary'):
   button('check','检查更新',id)+(previous?button('rollback','回退到 '+previous,id):'')+
   button('ask','移除',id)+button(enabled?'disable':'enable',enabled?'停用':'启用',id,enabled?'chip':'primary')
  return `<div class="prefrow pack" data-pack="${id}"><div>${info(pack,source)}
   ${remove===id?'<p>移除后将停用插件，已有工程会保留。</p>':''}</div>
   <div class="row">${buttons}</div></div>`
 }
 function render(node,message=''){
  if(!node.isConnected)return
  const available=!state?.installed?.some(x=>x.pack.id===official)
  const start=`<div class="prefrow pack" data-pack="${official}">
   <div><div class="packName">人机协作</div>
   <p>用编辑器观看实时绘画，同步后在同一幅画上接手。</p></div><div class="row">
   ${remote?button('offline','离线安装'):''}${button('official',remote?'下载':'获取插件','','primary')}</div></div>`
  node.innerHTML=`<div class="row sources">${button('file','从文件安装')}${button('link','从网址安装')}</div>
   <div id="packUrl" class="row" hidden><input class="field" type="url" placeholder="https://…/example.pmpack" aria-label="插件下载地址">
    ${button('url','下载','','primary')}${button('back','取消')}</div>
   <div id="packMessage" role="status"></div>
   ${preview?`<h3>${preview.update?'确认更新':'确认安装'}</h3><div class="prefrow pack">
    <div>${info(preview.pack,preview.source)}</div><div class="row">${button('back','取消')}${button('install',preview.update?'更新':'安装','','primary')}</div></div>`:''}
   ${state.installed.length?'<h3>已安装</h3>'+state.installed.map(installed).join(''):''}
   ${available&&!preview?'<h3>可用插件</h3>'+start:''}
   <p class="packHint">支持 .pmpack 插件。首次安装后需手动启用。</p>`
  node.querySelector('#packMessage').textContent=message||state.error||''
  node.onclick=e=>{
   const btn=e.target.closest('[data-plugin]')
   if(!btn||busy)return
   const {plugin:op,id}=btn.dataset
   if(op==='link'){
    node.querySelector('#packUrl').hidden=false
    node.querySelector('#packUrl input').focus()
   }else if(op==='back'){preview=null;remove='';render(node)}
   else if(op==='ask'){preview=null;remove=id;render(node)}
   else run(node,{op,id,url:op==='url'?node.querySelector('#packUrl input').value:undefined,ticket:op==='install'?preview.ticket:undefined})
  }
 }
 async function run(node,args){
  if(busy)return
  busy=true
  const op=args.op,status=node.querySelector('#packMessage')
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
   if('remote' in data)remote=data.remote
   if(data.state){
    state=data.state;use(state.active);preview=null;remove=''
    if(op==='install')message='已安装'
    if(op==='rollback')message='已恢复上一版本'
   }else if(data.current)message='已是最新版本'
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
 return {open,use,get collaboration(){return active.some(p=>p.id===official&&p.liveEditor)},
  canvases:()=>active.flatMap(p=>(p.canvases||[]).map(c=>[c.name,c.width,c.height])),
  commands:()=>active.flatMap(p=>(p.commands||[]).map(c=>[c.name,c.text]))}
}
