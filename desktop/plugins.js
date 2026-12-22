'use strict'

// No executable code is loaded until its matching view is visible.
function createPluginUI(send){
 let active=[],views=[],palettes=[],manager,shortcuts,editor,tools=[]
 const regions=new Map()
 const slots=new Map()
 const failures=new Map()
 // Populated only when a view actually starts. No document data or log files.
 const activity=new Map()
 const command=args=>send('plugins',null,args)
 // Retire a faulty view for this session, never the package's data or a
 // neighbour. Navigating tabs must not create a launch/crash loop.
 function failed(pack,reason){
  if(!active.some(p=>p.id===pack.id&&p.version===pack.version))return
  failures.set(pack.id,{version:pack.version,reason})
  slots.set(pack.view,slots.get(pack.view)?.filter(p=>p.id!==pack.id)||[])
  views=views.filter(p=>p.id!==pack.id)
 }
 function use(packs,bindings,changed){
  active=packs||[]
  if($('#pop [data-act^="use:"]'))closeMenu()
  for(const [id,entry] of failures){
   if(changed===id||!active.some(p=>p.id===id&&p.version===entry.version))failures.delete(id)
  }
  for(const [id,entry] of activity){
   if(!active.some(p=>p.id===id&&p.version===entry.version))activity.delete(id)
  }
  uiLanguage.update(active)
  const hadTools=tools.length>0
  tools=active.flatMap(p=>(p.tools||[]).map(name=>({name,plugin:p.id,version:p.version,label:p.name})))
  if(hadTools||tools.length){
   if($('#pop .pluginTool'))closeMenu()
   const keep=pen=>!pen?.plugin||active.some(p=>p.id===pen.plugin&&p.version===pen.version&&p.tools?.includes(pen.name))
   for(const tab of tabs){
    if(tab.pens)tab.pens=tab.pens.filter(keep)
    if(!keep(tab.pen)){
     tab.pen=null
    }
   }
   if(current?.native&&$('#art'))renderOptions()
  }
  slots.clear()
  for(const pack of active){
   if(!pack.view||failures.has(pack.id))continue
   if(!slots.has(pack.view))slots.set(pack.view,[])
   slots.get(pack.view).push(pack)
  }
  const previous=palettes
  palettes=active.filter(p=>p.swatches?.length)
  if((previous.length||palettes.length||slots.has('editor.panel')||regions.has('editor.panel'))&&
    $('#colors .tabs2')&&!current?.live){
   if($('#pop .pluginPalette'))closeMenu()
   renderColors()
  }
  views=active.filter(p=>p.view?.startsWith('live.')&&!failures.has(p.id))
  for(const [slot,region] of regions){
   if(!slots.get(slot)?.length)unmount(slot)
   else region.mounted?.sync(slots.get(slot),changed)
  }
  if(slots.has('editor.status')&&!regions.has('editor.status')&&current?.native&&$('#docStatus'))renderStatus()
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
    manager??=createManager(command,use,failures,activity)
   }
   if(node.isConnected)manager.open()
  }catch{if(node.isConnected)node.textContent=tr('无法加载插件管理页面。请重新打开设置。')}
 }
 function unmount(slot){
  regions.get(slot)?.mounted?.dispose()
  regions.delete(slot)
 }
 function leaveEditor(){for(const slot of regions.keys())unmount(slot)}
 function mount(slot,p,node){
  if(!node||!slots.get(slot)?.length){unmount(slot);return}
  const last=regions.get(slot)
  if(last?.node===node&&last.p===p){last.mounted?.update();return}
  unmount(slot)
  const instance={node,p}
  regions.set(slot,instance)
  import('./view-worker.js').then(({mountEditorViews})=>{
   if(regions.get(slot)!==instance||current!==p||!node.isConnected)return
   instance.mounted=mountEditorViews(slots.get(slot),p,node)
   instance.mounted.update()
  }).catch(()=>{if(regions.get(slot)===instance){unmount(slot);toast(tr('插件视图未能加载'))}})
 }
 function editorStatus(p,bar){
  if(slots.has('editor.status'))mount('editor.status',p,bar)
  regions.get('editor.panel')?.mounted?.update()
 }
 function properties(p,host){
  const slot='editor.panel'
  if(!host||!slots.get(slot)?.length){unmount(slot);return}
  // The properties form is regenerated on selection changes. Reparent its
  // extension area intact so scrolling, disclosures and workers survive.
  const area=regions.get(slot)?.node||document.createElement('div')
  area.className='pluginPanels'
  host.append(area)
  mount(slot,p,area)
 }
 function toolMenu(el){
  if(!tools.length)return
  menu(el,tools.map(({name,plugin,version,label})=>
   `<button class="pluginTool" data-act="toolShelf:${esc(plugin+'/'+version+'/'+name)}">
    ${icon('box',15)}<span class="cut">${esc(name)}</span><small class="cut">${esc(label)}</small></button>`).join(''))
 }
 function toolEntry(key){
  const tool=tools.find(t=>t.plugin+'/'+t.version+'/'+t.name===key)
  return tool?'pack:'+tool.plugin+':'+tool.name:null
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
 return {open,use,editShortcuts,leaveSettings,get views(){return views},command,failed,activity,editorStatus,leaveEditor,
  get hasPalettes(){return palettes.length>0},paletteMenu,
  get hasTools(){return tools.length>0},properties,toolMenu,toolEntry,
  tools:()=>tools,
  canvases:()=>active.flatMap(p=>(p.canvases||[]).map(c=>[c.name,c.width,c.height])),
  commands:()=>active.flatMap(({id,version,commands})=>(commands||[]).map((name,i)=>
   [name,()=>command({op:'template',id,version,index:String(i)})]))}
}
