'use strict'

// No executable code is loaded until its matching view is visible.
function createPluginUI(send){
 let active=[],views=[],manager,shortcuts,editor
 const command=args=>send('plugins',null,args)
 function use(packs,bindings){
  const last=views.map(p=>p.id+'@'+p.version).join(',')
  active=packs||[]
  views=active.filter(p=>p.view?.startsWith('live.'))
  const pack=active.find(p=>p.view==='settings.shortcuts')
  if(shortcuts&&(pack?.id!==shortcuts.id||pack?.version!==shortcuts.version))closeShortcuts()
  if(pack||shortcuts){
   try{keymap.apply(pack?bindings?.values||{}:{})}catch{keymap.apply({})}
   if(current)renderHead()
  }
  shortcuts=pack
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
 function closeShortcuts(){
  editor?.dispose()
  editor=null
 }
 async function editShortcuts(){
  const node=$('#keysPane')
  const fallback=(message,repair)=>{
   node.innerHTML='<div class="prefrow"><span>'+esc(message)+'</span>'+
    (repair?'<button class="chip" id="bindingRepair">备份并恢复默认</button>':'<button class="chip" data-act="plugins">管理插件</button>')+
    '</div>'+keymap.reference()
   if(repair)node.querySelector('#bindingRepair').onclick=repair
  }
  if(!shortcuts){fallback('启用「自定义快捷键」可以更改按键');return}
  try{
   const {openEditor}=await import('./shortcut-editor.js')
   if(node.isConnected&&shortcuts)editor=openEditor(node,shortcuts,command,fallback)
  }catch{if(node.isConnected)fallback('快捷键编辑器加载失败')}
 }
 return {open,use,editShortcuts,closeShortcuts,get views(){return views},command,
  tools:()=>active.flatMap(p=>(p.tools||[]).map(name=>({name,plugin:p.id,version:p.version,label:p.name}))),
  canvases:()=>active.flatMap(p=>(p.canvases||[]).map(c=>[c.name,c.width,c.height])),
  commands:()=>active.flatMap(p=>(p.commands||[]).map(c=>[c.name,c.text]))}
}
