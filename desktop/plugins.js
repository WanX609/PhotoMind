'use strict'

// No executable code is loaded until its matching view is visible.
function createPluginUI(send){
 let active=[],views=[],palettes=[],manager,shortcuts,editor
 const command=args=>send('plugins',null,args)
 function use(packs,bindings){
  const last=views.map(p=>p.id+'@'+p.version).join(',')
  const old=active
  active=packs||[]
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
  }catch{if(node.isConnected)node.textContent=tr('无法加载插件管理页面。请重新打开设置。')}
 }
 function closeShortcuts(){
  editor?.dispose()
  editor=null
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
 return {open,use,editShortcuts,closeShortcuts,get views(){return views},command,
  get hasPalettes(){return palettes.length>0},paletteMenu,
  get hasTools(){return active.some(p=>p.tools?.length)},
  tools:()=>active.flatMap(p=>(p.tools||[]).map(name=>({name,plugin:p.id,version:p.version,label:p.name}))),
  canvases:()=>active.flatMap(p=>(p.canvases||[]).map(c=>[c.name,c.width,c.height])),
  commands:()=>active.flatMap(p=>(p.commands||[]).map(c=>[c.name,c.text]))}
}
