'use strict'

// Only descriptors participate in startup and menus. Executable content can
// only be requested by the live view host when a matching tab is foreground.
function createPluginUI(send){
 let active=[],views=[],manager
 const command=args=>send('plugins',null,args)
 function use(packs){
  const last=views.map(p=>p.id+'@'+p.version).join(',')
  active=packs||[]
  views=active.filter(p=>p.view)
  if(last!==views.map(p=>p.id+'@'+p.version).join(','))globalThis.photoMindLive?.extensionsChanged()
 }
 async function open(){
  const node=$('#pluginPane')
  try{
   if(!manager){
    const {createManager}=await import('./plugin-manager.js')
    manager??=createManager(command,use)
   }
   if(node.isConnected)manager.open()
  }catch{if(node.isConnected)node.textContent='无法加载插件管理页面。请重新打开设置。'}
 }
 return {open,use,get views(){return views},command,
  tools:()=>active.flatMap(p=>(p.tools||[]).map(name=>({name,plugin:p.id,version:p.version,label:p.name}))),
  canvases:()=>active.flatMap(p=>(p.canvases||[]).map(c=>[c.name,c.width,c.height])),
  commands:()=>active.flatMap(p=>(p.commands||[]).map(c=>[c.name,c.text]))}
}
