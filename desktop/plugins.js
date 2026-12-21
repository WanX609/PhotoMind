'use strict'

// No executable code is loaded until its matching view is visible.
function createPluginUI(send){
 let active=[],views=[],palettes=[],manager,shortcuts,editor,status,statusPacks=[]
 const failures=new Map()
 const command=args=>send('plugins',null,args)
 // Retire a faulty view for this session, never the package's data or a
 // neighbour. Navigating tabs must not create a launch/crash loop.
 function failed(pack,reason){
  if(!active.some(p=>p.id===pack.id&&p.version===pack.version))return
  failures.set(pack.id,{version:pack.version,reason})
  views=views.filter(p=>p.id!==pack.id)
  statusPacks=statusPacks.filter(p=>p.id!==pack.id)
 }
 function use(packs,bindings,changed){
  const old=active
  active=packs||[]
  for(const [id,entry] of failures){
   if(changed===id||!active.some(p=>p.id===id&&p.version===entry.version))failures.delete(id)
  }
  uiLanguage.update(active)
  if(old.some(p=>p.tools?.length)){
   const keep=pen=>!pen?.plugin||active.some(p=>p.id===pen.plugin&&p.version===pen.version&&p.tools?.includes(pen.name))
   for(const tab of tabs){
    if(tab.pens)tab.pens=tab.pens.filter(keep)
    if(!keep(tab.pen)){
     tab.pen=null
     if(tab===current&&$('#art'))renderOptions()
    }
   }
  }
  const previous=palettes
  palettes=active.filter(p=>p.swatches?.length)
  if((previous.length||palettes.length)&&$('#colors .tabs2')&&!current?.live){
   if($('#pop .pluginPalette'))closeMenu()
   renderColors()
  }
  views=active.filter(p=>p.view?.startsWith('live.')&&!failures.has(p.id))
  statusPacks=active.filter(p=>p.view==='editor.status'&&!failures.has(p.id))
  if(!statusPacks.length)leaveEditor()
  else if(status?.mounted)status.mounted.sync(statusPacks,changed)
  else if(current?.native&&$('#docStatus'))renderStatus()
  const pack=active.find(p=>p.view==='settings.shortcuts')
  if(shortcuts&&(pack?.id!==shortcuts.id||pack?.version!==shortcuts.version))closeShortcuts()
  if(pack||shortcuts){
   try{keymap.apply(pack?bindings?.values||{}:{})}catch{keymap.apply({})}
   if(current)renderHead()
  }
  shortcuts=pack
  if(current?.live)globalThis.photoMindLive?.extensionsChanged(changed)
 }
 async function open(){
  const node=$('#pluginPane')
  try{
   if(!manager){
    const {createManager}=await import('./plugin-manager.js')
    manager??=createManager(command,use,failures)
   }
   if(node.isConnected)manager.open()
  }catch{if(node.isConnected)node.textContent=tr('无法加载插件管理页面。请重新打开设置。')}
 }
 function leaveEditor(){
  status?.mounted?.dispose()
  status=null
 }
 function editorStatus(p,bar){
  if(!statusPacks.length)return
  if(status?.bar===bar){status.mounted?.update();return}
  leaveEditor()
  const instance=status={bar}
  import('./view-worker.js').then(({mountEditorViews})=>{
   if(status!==instance||current!==p||!bar.isConnected)return
   instance.mounted=mountEditorViews(statusPacks,p,bar)
   instance.mounted.update()
  }).catch(()=>{if(status===instance)toast(tr('插件视图未能加载'))})
 }
 function closeShortcuts(){
  editor?.dispose()
  editor=null
 }
 function leaveSettings(){
  closeShortcuts()
  manager?.close()
 }
 async function editShortcuts(){
  const node=$('#keysPane')
  const fallback=(message,repair)=>{
   node.innerHTML='<div class="prefrow"><span>'+esc(message)+'</span>'+
    (repair?`<button class="chip" id="bindingRepair">${tr('备份并恢复默认')}</button>`:`<button class="chip" data-act="plugins">${tr('管理插件')}</button>`)+
    '</div>'+keymap.reference()
   if(repair)node.querySelector('#bindingRepair').onclick=repair
  }
  if(!shortcuts){fallback(tr('启用「自定义快捷键」可以更改按键'));return}
  if(failures.has(shortcuts.id)){fallback(failures.get(shortcuts.id).reason);return}
  try{
   const {openEditor}=await import('./shortcut-editor.js')
   if(node.isConnected&&shortcuts)editor=openEditor(node,shortcuts,command,fallback)
  }catch{if(node.isConnected)fallback(tr('快捷键编辑器加载失败'))}
 }
 function paletteMenu(el){
  if(!palettes.length)return
  menu(el,palettes.map(p=>`<div class="pluginPalette" role="group" aria-label="${esc(p.name)}">
   <span class="cut" title="${esc(p.id)}">${esc(p.name)}</span>
   <div class="packColors">${p.swatches.map(c=>
    `<button class="swatch" style="--swatch:${c}" data-act="swatch:${c}" title="${c}"
      aria-label="${tr('前景色 {0}',c)}" aria-pressed="${c.toLowerCase()===fg.toLowerCase()}"></button>`).join('')}</div>
   </div>`).join(''),true)
 }
 return {open,use,editShortcuts,leaveSettings,get views(){return views},command,failed,editorStatus,leaveEditor,
  get hasPalettes(){return palettes.length>0},paletteMenu,
  get hasTools(){return active.some(p=>p.tools?.length)},
  tools:()=>active.flatMap(p=>(p.tools||[]).map(name=>({name,plugin:p.id,version:p.version,label:p.name}))),
  canvases:()=>active.flatMap(p=>(p.canvases||[]).map(c=>[c.name,c.width,c.height])),
  commands:()=>active.flatMap(p=>(p.commands||[]).map(c=>[c.name,c.text]))}
}
