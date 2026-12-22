'use strict'
const desktop=globalThis.photoMind||null, liveUI=globalThis.photoMindLive||null
const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s))
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v)), pad=n=>String(n).padStart(2,'0')
const btn=(act,sym,title,cls='square',size=17)=>`<button data-act="${esc(act)}" class="${cls}" title="${esc(title)}" aria-label="${esc(title)}">${icon(sym,size)}</button>`
const item=(act,sym,label,tail='')=>`<button data-act="${esc(act)}">${icon(sym,16)}${esc(label)}<i class="spacer"></i>${tail}</button>`
const active=b=>b?'active':''
let seq=0, tabs=[], current, list=false, showSide=innerWidth>740, focus=false, topPane='color', pane='layers'
const toolList={move:[tr('移动'),'M'],select:[tr('矩形选区'),'R'],crop:[tr('裁剪'),'C'],pen:[tr('画笔'),'B'],eraser:[tr('橡皮擦'),'E'],pick:[tr('吸管'),'I'],text:[tr('文字'),'T'],hand:[tr('抓手'),'H'],zoom:[tr('缩放'),'Z']}
const keymap=createKeymap(toolList,!!desktop)
let tool='pen',fg='#ea7147',bg='#f6ebd7',brush=22,alpha=100,tip='round',fontSize=56
let gesture,space=false,altHeld=false,timer,toastTimer,hideBar=false
const dialog=$('#dialog'), pop=$('#pop'), page=$('#page'),head=$('#head')
const read=(k,f='')=>{try{return localStorage.getItem('photomind.ui.'+k)??f}catch{return f}}
const save=(k,v)=>{try{localStorage.setItem('photomind.ui.'+k,v)}catch{}}
let galleryResize,coverObserver,galleryTime,loadingCovers=0
const pendingCovers=new Set()
list=read('recentView')==='list'
hideBar=read('hideBar')==='true'
showSide=showSide&&read('showSide','true')==='true'
const agents=['Codex','Claude Code','Google Antigravity','Cursor','Gemini CLI','GitHub Copilot','DeepSeek Harness','OpenCode']
let provider=read('provider')
if(provider==='DSH')provider='DeepSeek Harness'
if(!agents.includes(provider))provider=''
let method=read('method')==='mcp'?'mcp':'cli'
const baseGuide=agentText('先用 info 查看已有 .photomind 或 .impasto 工程。有新建需求时，按用户指定的尺寸调用 create，例如 {"project":"art.photomind","width":1600,"height":1000}。使用相对路径，保留已有原笔和分层。\n\n用 apply 提交修改，base 取 info 或 preview 的 revision。观察和试稿方式由你选择。交付原生工程，并用 export 另存 PNG。', 'Inspect existing .photomind or .impasto projects with info. Use create for a new project with the requested dimensions, for example {"project":"art.photomind","width":1600,"height":1000}. Use relative paths and preserve existing strokes and layers.\n\nUse apply with base set to the revision from info or preview. Observe and try edits as needed. Deliver the native project and use export for a separate PNG.')
const presets={
 auto:[tr('自动'),1600,1000],hd:[tr('高清 · 16:9'),1920,1080],qhd:['QHD · 16:9',2560,1440],
 '4k':['4K · 16:9',3840,2160],square:[tr('方形 · 1:1'),2048,2048],small:[tr('方形 · 1:1'),1080,1080],
 portrait:[tr('竖幅 · 3:4'),2400,3200],landscape:[tr('横幅 · 4:3'),3200,2400],
 wallpaper:[tr('手机壁纸 · 9:16'),1440,2560],a4:['A4 · 300 ppi',2480,3508]
}
const sizes=Object.values(presets)
function canvasSize(p){return p.customSize||sizes[p.ratio||0]}
const blend={'source-over':tr('正常'),multiply:tr('正片叠底'),screen:tr('滤色'),overlay:tr('叠加'),darken:tr('变暗'),lighten:tr('变亮'),difference:tr('差值')}
function toast(t){
 const el=$('#toast')
 const hide=()=>{
  const selection=getSelection()
  if(!selection?.isCollapsed&&el.contains(selection?.anchorNode)){toastTimer=setTimeout(hide,1200);return}
  if(!el.matches(':hover'))el.hidden=true
 }
 const defer=()=>{clearTimeout(toastTimer);toastTimer=setTimeout(hide,Math.min(9500,Math.max(3000,t.length*105)))}
 el.textContent=t;el.hidden=false;el.onpointerleave=defer
 defer()
}
function menu(el,html,right=false){
 if(pop.matches(':popover-open'))pop.hidePopover()
 pop.innerHTML=html
 const r=el.getBoundingClientRect()
 pop.showPopover()
 pop.style.left=clamp(right?r.right-pop.offsetWidth:r.left,8,innerWidth-pop.offsetWidth-8)+'px'
 pop.style.top=clamp(r.bottom+6+pop.offsetHeight>innerHeight?r.top-pop.offsetHeight-6:r.bottom+6,8,innerHeight-pop.offsetHeight-8)+'px'
}
function closeMenu(){if(pop.matches(':popover-open'))pop.hidePopover()}
// All sheets share one native dialog. Its queued close event may arrive
// after a new sheet is visible. Dispose each presentation once, also when
// its contents are replaced without ever closing the native dialog.
let modalOwner
function onModalEnd(dispose){
 modalOwner??=new AbortController()
 modalOwner.signal.addEventListener('abort',dispose,{once:true})
}
function endModal(){
 const owner=modalOwner
 modalOwner=null
 owner?.abort()
}
dialog.addEventListener('close',()=>{if(!dialog.open)endModal()})
function modal(title,body,buttons=''){
 closeMenu()
 endModal()
 dialog.innerHTML=`<div class="bar">${esc(title)}<i class="spacer"></i>${btn('dismiss','close',tr('关闭'))}</div>${body}${buttons?`<div class="actions"><button data-act="dismiss">${tr('取消')}</button>`+buttons+'</div>':''}`
 if(!dialog.open)dialog.showModal()
 dialog.querySelector('[autofocus]')?.focus()
}
function ok(act,text){return `<button class="primary" data-act="${act}">${text}</button>`}
const input=(id,label,value,type='text',attr='')=>`<label>${label}<input id="${id}" type="${type}" value="${esc(value)}" ${attr}></label>`

const opened = []
let sessionCounter = 0
const isSession = p => p.kind==='session'
let appearance=read('appearance','light')
const themes={system:tr('跟随系统'),light:tr('浅色'),dark:tr('深色')}
const osTheme=matchMedia('(prefers-color-scheme: dark)')
const palettes={
 neutral:{light:['#198BF5','#FFFFFF','#202020'],dark:['#198BF5','#191919','#F5F4F2']},
 github:{light:['#0969DA','#FFFFFF','#1F2328'],dark:['#1F6FEB','#0D1117','#E6EDF3']}
}
const uiFonts=['Microsoft YaHei UI','Segoe UI','Arial']
const paletteKey=()=> 'colors.'+document.documentElement.dataset.theme
const colorCode=s=>/^#[0-9a-f]{6}$/i.test(s)
function palette(){
 const colors=read(paletteKey()).split(',')
 return colors.length===3&&colors.every(colorCode)?colors:palettes.neutral[document.documentElement.dataset.theme]
}
function luminance(hex){
 return hex.slice(1).match(/../g).reduce((sum,c,i)=>{
  const x=parseInt(c,16)/255
  return sum+[.2126,.7152,.0722][i]*(x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
 },0)
}
function applyPalette(){
 const root=document.documentElement,style=root.style
 const [accent,bg,fg]=palette()
 style.setProperty('--accent',accent)
 style.setProperty('--on-accent',luminance(accent)>.179?'#081018':'#fff')
 const font=read('uiFont')
 root.style.fontFamily=uiFonts.includes(font)?'"'+font+'","Microsoft YaHei UI",sans-serif':''
 const defaults=palettes.neutral[root.dataset.theme]
 root.classList.toggle('tinted',bg!==defaults[1]||fg!==defaults[2])
 style.setProperty('--paper-ui',bg)
 desktop?.frameColor(bg)
 style.setProperty('--type-ui',fg)
}
const liveModes={natural:tr('自然绘制'),follow:tr('跟随原速'),fast:tr('快速预览')}
const liveHints={
 natural:tr('按落笔顺序展开密集笔触，稍后追上最新画面。'),
 follow:tr('紧跟绘画进度，连续落笔时会合并显示。'),
 fast:tr('只显示最新画面，减少预览开销。')
}
function liveMode(){
 const value=read('liveMode')
 return Object.hasOwn(liveModes,value)?value:'natural'
}
function visualSettings(modes){
 const row=(name,note,widget)=>`<div class="prefrow visual"><div title="${esc(note)}">${name}</div>${widget}</div>`
 const colors=palette()
 const preset=Object.keys(palettes).find(k=>String(palettes[k][document.documentElement.dataset.theme])===String(colors))||'custom'
 const select=(id,title,items,value)=>`<select id="${id}" aria-label="${title}">${Object.entries(items).map(([k,label])=>`<option value="${k}" ${k===value?'selected':''} ${k==='custom'?'disabled':''}>${label}</option>`).join('')}</select>`
 const language=tr('显示语言')
 const notice=uiLanguage.notice()
 return `<h3>${tr('语言')}</h3><div class="visuals">
  <div class="prefrow visual languageRow">
   <div>${language}${uiLanguage.locale==='en'?'':' · Language'}<small role="status" id="languageNotice" ${notice?'':'hidden'}>${esc(notice)}</small></div>
   <div class="row">${desktop?`<button class="chip" data-act="plugins">${tr('管理语言包')}</button>`:''}
   ${select('uiLanguage',language,uiLanguage.options(),uiLanguage.preference)}</div>
  </div></div><h3>${tr('视觉风格')}</h3><div class="visuals">`+
  row(tr('颜色模式'),tr('浅色和深色分别保留配色。'),'<div class="themes">'+modes+'</div>')+
  row(tr('主题'),tr('选择预设，再按喜好调整颜色。'),select('uiPreset',tr('主题'),{neutral:'PhotoMind',github:'GitHub',custom:tr('自定义')},preset))+
  [tr('强调色'),tr('背景'),tr('前景')].map((name,i)=>row(name,[tr('用于连接状态和选中控件。'),tr('应用内容和面板的底色。'),tr('主要文字和图标的颜色。')][i],
   `<div class="uiColor"><input type="color" aria-label="${tr('选择{0}',name)}" value="${colors[i]}"><input type="text" spellcheck="false" aria-label="${tr('{0}色值',name)}" maxlength="7" value="${colors[i]}"></div>`)).join('')+
  row(tr('字体'),tr('用于菜单和界面文字。'),select('uiFont',tr('字体'),{system:tr('系统默认'),...Object.fromEntries(uiFonts.map(f=>[f,f]))},read('uiFont')))+
  `<div class="uiReset"><button id="uiReset">${tr('恢复默认')}</button></div></div>`+
  (desktop?`<h3>${tr('实时绘画')}</h3>`+
   `<div class="prefrow visual"><div>${tr('观看模式')}<small id="liveHint">${liveHints[liveMode()]}</small></div>
    ${select('prefLiveMode',tr('观看模式'),liveModes,liveMode())}</div>`+
   `<label class="prefrow" title="${tr('实时绘画和逐笔回放时放大当前落笔区域。关闭后停止跟踪。')}">${tr('跟笔放大镜')}<input type="checkbox" id="prefFollow" ${read('followDetail','1')!=='0'?'checked':''}></label><div class="uiReset"><button id="liveReset">${tr('恢复默认')}</button></div>`:'')
}
function bindVisualSettings(){
 const refresh=()=>{applyPalette();settingsPage()}
 $('#uiLanguage').onchange=async e=>{
  const picker=e.target,note=$('#languageNotice')
  picker.disabled=true
  try{
   await uiLanguage.change(picker.value)
   note.textContent=uiLanguage.notice()
  }catch(error){
   picker.value=uiLanguage.preference
   note.textContent=error.message
  }finally{
   picker.disabled=false
   note.hidden=!note.textContent
  }
 }
 if(desktop){
  $('#prefLiveMode').onchange=e=>{
   save('liveMode',e.target.value)
   $('#liveHint').textContent=liveHints[e.target.value]
  }
  $('#prefFollow').onchange=e=>photoMindTracker.toggle(e.target.checked)
  $('#liveReset').onclick=()=>{save('liveMode','natural');photoMindTracker.toggle(true);settingsPage()}
 }
 $('#panelReset').onclick=()=>{
  hideBar=false;showSide=innerWidth>740
  save('hideBar',false);save('showSide',showSide);settingsPage()
 }
 $('#uiPreset').onchange=e=>{
  save(paletteKey(),palettes[e.target.value][document.documentElement.dataset.theme]);refresh()
 }
 $('#uiFont').onchange=e=>{save('uiFont',e.target.value);applyPalette()}
 $('#uiReset').onclick=()=>{save(paletteKey(),'');save('uiFont','');refresh()}
 $$('.uiColor').forEach((pair,i)=>{
  const [picker,field]=pair.children
  function update(raw){
   const value=raw.trim().toUpperCase().replace(/^#?/,'#')
   const colors=palette()
   if(!colorCode(value)){field.value=colors[i];toast(tr('请输入六位十六进制颜色'));return}
   colors[i]=value
   const l=colors.slice(1).map(luminance)
   if(i&&(Math.max(...l)+.05)/(Math.min(...l)+.05)<4.5){
    picker.value=field.value=palette()[i];toast(tr('文字和背景太接近，请换一个颜色'));return
   }
   picker.value=field.value=value
   save(paletteKey(),colors);applyPalette()
   $('#uiPreset').value=Object.keys(palettes).find(k=>String(palettes[k][document.documentElement.dataset.theme])===String(colors))||'custom'
  }
  picker.onchange=()=>update(picker.value)
  field.onchange=()=>update(field.value)
  field.onkeydown=e=>{if(e.key==='Enter')field.blur()}
 })
}
function applyTheme(){
 const theme=appearance==='system'?(osTheme.matches?'dark':'light'):appearance
 document.documentElement.dataset.theme=theme
 applyPalette()
}
osTheme.addEventListener('change',()=>{applyTheme();renderHead();if(current?.section==='appearance')settingsPage()})
applyTheme()

function renderHead(){
 // Preferences replace the entire title bar. Avoid rebuilding and measuring
 // offscreen tab images while mounting that page.
 if(current?.kind==='settings'){head.replaceChildren();return}
 const dark=document.documentElement.dataset.theme==='dark'
 head.innerHTML=`<button class="appBtn" data-act="menu" title="${tr('PhotoMind 菜单')}" aria-label="${tr('PhotoMind 菜单')}">${logo}${icon('down',12)}</button><div class="line"></div>
 <div class="tabs" role="tablist">${tabs.map(p=>`<div class="tab ${current===p?'here':''} ${p.running?'painting':''} ${dirty(p)?'dirty':''} ${p.live?'watching':''}" data-tab="${p.id}" role="tab" tabindex="0" aria-selected="${current===p}" title="${p.layers?tr('双击重命名'):esc(p.name)}">${p.cover?'<img src="'+p.cover+'" alt="">':icon(p.kind==='settings'?'gear':p.live?'radio':p.kind==='directory'?'folder':isSession(p)?'chat':'file',16)}<span>${esc(p.name)}</span>${btn('close:'+p.id,'close',tr('关闭标签'),'square',14)}</div>`).join('')}</div>
 ${btn('new','plus',tr('新建或打开'),'square',20)}<i class="spacer"></i>
 ${desktop&&isSession(current)?`<button class="connection shelfShortcut" data-act="toolShelf" title="${esc(keymap.title('toolShelf',tr('工具库')))}">${icon('grid',16)}<span>${tr('工具库')}</span></button>`:''}
 ${liveUI?.button()||''}
 <button class="connection" data-act="${current.native?'handoff':'agents'}" title="${current.running?tr('查看创作进度'):current.native?tr('发起创作或交接工程'):tr('Agent 连接设置')}">${icon('link',16)}<span>${current.running?tr('创作中'):current.native?tr('交给 Agent'):tr('Agent 设置')}</span></button>
 ${desktop?`<button class="connection" data-act="plugins" title="${esc(keymap.title('plugins',tr('管理插件')))}" aria-label="${tr('插件')}">${icon('plugin',17)}<span>${tr('插件')}</span></button>`:''}
 <i class="line"></i>${btn('toggleTheme',dark?'sun':'moon',dark?tr('切换浅色'):tr('切换深色'),'square',18)}
 ${desktop?`<button class="connection updateNotice" data-act="section:updates" hidden>${icon('refresh',16)}<span></span></button>`:''}
 ${btn('settings','gear',tr('设置'),'square',18)}
 ${current.layers?`<div class="line"></div><button data-act="play" class="watch" title="${esc(keymap.title('play',tr('回放绘画过程')))}" aria-label="${tr('回放')}">${icon('play',15)}<span>${tr('回放')}</span></button>${current.native?btn('save','save',keymap.title('save',tr('保存工程'))):''}<button data-act="export" class="primary export" title="${esc(keymap.title('export',tr('导出')))}" aria-label="${tr('导出')}">${icon('export',15)}<span>${tr('导出')}</span></button>`:''}`
 const strip=$('.tabs')
 desktop?.updates.notice()
 desktop?.workspace.attach(strip)
 if($('#replay[open]'))lockReplayTools(true)
 strip.onwheel=e=>{
  if(strip.scrollWidth>strip.clientWidth && Math.abs(e.deltaY)>Math.abs(e.deltaX)){
   e.preventDefault();strip.scrollLeft+=e.deltaY
  }
 }
 $('.tab.here')?.scrollIntoView({block:'nearest',inline:'nearest'})
}
function dirty(p){return p.native?!!p.pending||p.revision!==p.saved:p.layers && p.history[p.index]!==p.saved}
function addSession(initial=false){
 const p={id:++seq,kind:'session',returnTo:initial?undefined:current?.id,name:initial?tr('主会话'):tr('会话 {0}',++sessionCounter),draft:'',ratio:0}
 tabs.push(p)
 return p
}
function directoryTab(){
 let p=tabs.find(t=>t.kind==='directory')
 if(!p){
  p={id:++seq,kind:'directory',name:tr('工程目录'),query:'',scroll:0,returnTo:current?.id}
  tabs.push(p)
 }
 return p
}
function newTab(initial=false){
 const p=addSession(initial)
 if(initial)directoryTab()
 activate(p)
}
function remember(p){
 p.lastUsed=Date.now()
 const i=opened.indexOf(p)
 if(i>=0)opened.splice(i,1)
 opened.unshift(p)
}
function frameCover(frame,width,height){
 const w=360,h=Math.round(w*height/width)
 const scale=Math.min(1,400/Math.max(1,h))
 return surface(Math.max(1,Math.round(w*scale)),Math.max(1,Math.round(h*scale)),frame).toDataURL('image/webp',.88)
}
function thumbnail(p){
 if(!p.layers||(!p.native&&!$('#art')))return
 if(p.native&&(!p.frame||p.closed||p.coverRevision===p.revision))return
 p.cover=frameCover(p.native?p.frame:$('#art'),p.w,p.h)
 if(p.native)p.coverRevision=p.revision
}
function lockReplayTools(locked){
 page.inert=locked
 // A replay owns the artwork, never the window's tabs or navigation.
 for(const el of head.querySelectorAll(':scope > :is([data-act=menu],[data-act=handoff],[data-act=play],[data-act=save],[data-act=export])'))
  el.disabled=locked
}
function activate(p){
 if(p.sleeping){desktop.workspace.wake(p);return}
 if(current===p&&$('#replay[open]'))return
 if(current!==p){clearTimeout(toastTimer);$('#toast').hidden=true}
 if(current?.kind==='settings'&&p!==current)desktop?.plugins.leaveSettings()
 if(current?.native)desktop?.plugins.leaveEditor()
 if(current?.live&&p!==current)liveUI.leaving(current)
 if(current?.kind==='directory')current.scroll=$('.projectScroll')?.scrollTop||0
 stopCovers()
 $('#replay')?.leave(current!==p&&tabs.includes(current))
 globalThis.photoMindTracker?.clear()
 if(gesture)$('#viewport')?.cancelGesture()
 viewportObserver?.disconnect()
 historyObserver?.disconnect();historyObserver=null
 if(current?.layers && current!==p){desktop?.leaving(current);thumbnail(current)}
 closeMenu();gesture=null;space=altHeld=false;focus=false;current=p
 desktop?.library.activity()
 if(p.layers)remember(p)
 renderHead()
 document.title=p.name+' · PhotoMind'
 if(p.kind==='settings')settingsPage()
 else if(p.kind==='directory')projectDirectory(p)
 else if(p.openingView)p.openingView.show()
 else if(p.live)liveUI.mount(p)
 else if(p.layers){
  editor()
  if(p.replayPosition){
   if(!p.native)replay()
   else if(p.replayPosition.version!==p.revision)delete p.replayPosition
   else if('source' in p.replayPosition)replay(false,p.replayPosition.source)
   else desktop.play(p)
  }
 }
 else home()
}
// Keep the return path intact when a background tab disappears first.
function removeTabAt(index){
 const [closed]=tabs.splice(index,1)
 // A sleeping project cannot be the only fallback if opening it fails.
 if(!tabs.some(t=>!t.sleeping))addSession().returnTo=undefined
 for(const tab of tabs){
  if(tab.returnTo!==closed.id)continue
  tab.returnTo=tab.id===closed.returnTo?undefined:closed.returnTo
 }
}
function closeTab(id,force=false){
 const pos=tabs.findIndex(p=>p.id===+id),p=tabs[pos]
 if(!p)return
 if(p.sleeping){desktop.workspace.close(p);return}
 if(p.openingView){p.openingView.cancel();return}
 if(p.live)liveUI.stop(p)
 if(p.native)return desktop.close(p,force)
 if(dirty(p)&&!force)return modal(tr('关闭「{0}」？',p.name),`<p>${tr('未保存的编辑会丢失。你可以先导出 PNG 或下载分层草稿。')}</p>`,ok('discard:'+id,tr('直接关闭')))
 removeTabAt(pos)
 if(p.layers){
  if(current===p)thumbnail(p)
  const old=p.saved
  if(force && old){
   Object.assign(p,{w:old.w,h:old.h,layers:old.layers.map(l=>({...l})),sel:old.sel,history:[old],index:0,fit:true,rect:null})
   if(p===current){paint();thumbnail(p)}else p.cover=''
  }
  // Keep closed projects bounded. Undo history only belongs to open tabs.
  p.history=[p.saved];p.index=0
  const closed=opened.filter(x=>!tabs.includes(x))
  for(const x of closed.slice(4))opened.splice(opened.indexOf(x),1)
 }
 if(current===p)activate(tabs.find(t=>t.id===p.returnTo)||tabs[Math.min(pos,tabs.length-1)])
 else {renderHead();if(isSession(current))home()}
}
function projectDirectory(p){
 page.className='directoryPage'
 page.innerHTML=`<div class="directoryBody">
 <div class="directoryHead"><h1>${tr('工程目录')}</h1><i class="spacer"></i>
 <label>${icon('search',16)}<input type="search" id="projectQuery" placeholder="${tr('搜索工程')}" aria-label="${tr('搜索工程')}" value="${esc(p.query)}"></label>
 ${desktop?`<button data-act="batch" class="chip">${tr('批量导出')}</button>`:''}
 <button data-act="open" class="primary">${icon('folder',16)}${tr('打开工程')}</button></div>
 <section class="shelf"></section></div>`
 $('#projectQuery').oninput=e=>{p.query=e.target.value;p.scroll=0;renderGallery(true)}
 renderGallery()
 desktop?.refreshRecents()
}
function stopCovers(){
 galleryResize?.disconnect();galleryResize=null
 resetCoverQueue()
}
function resetCoverQueue(){
 coverObserver?.disconnect();coverObserver=null
 pendingCovers.clear()
}
function paintCover(target,data){
 const img=new Image()
 img.alt='';img.decoding='async'
 img.src=data.thumb
 target.firstElementChild.replaceWith(img)
 target.querySelector('.dimensions').textContent=data.size.join(' × ')
}
// Keep at most two outstanding requests. Rows leaving the viewport before
// dispatch cost no IPC, and a retained row never queues the same image twice.
function pumpCovers(){
 while(loadingCovers<2&&pendingCovers.size){
  const target=pendingCovers.values().next().value
  pendingCovers.delete(target)
  if(!target.isConnected)continue
  coverObserver.unobserve(target)
  target.removeAttribute('data-cover')
  loadingCovers++
  desktop.library.cover(target.title).then(data=>{
   if(!data?.thumb||!target.isConnected)return
   paintCover(target,data)
  }).catch(()=>{}).finally(()=>{loadingCovers--;pumpCovers()})
 }
}
function loadCovers(region){
 if(!desktop)return
 coverObserver??=new IntersectionObserver((entries,observer)=>{
  if(observer!==coverObserver)return
  for(const {target,isIntersecting} of entries){
   if(isIntersecting&&target.isConnected)pendingCovers.add(target)
   else pendingCovers.delete(target)
  }
  pumpCovers()
 },{root:region,rootMargin:'120px 0px'})
 region.querySelectorAll('[data-cover]').forEach(el=>coverObserver.observe(el))
}
// Keep scroll height accurate using the actual CSS row pitch. Mount only
// visible rows plus a buffer; indices still refer to the full search result.
function windowGallery(region,rows,card,scroll,asList){
 const grid=region.firstElementChild
 let start=-1,end=-1,columns,pitch,height=region.clientHeight,width=region.clientWidth
 let padTop=0,padBottom=0,anchor=0,fraction=0,expected=0,atEnd=false,maxScroll=0
 // The first visible project is stable across column changes. Derive the
 // anchor from actual scrolling only, not from each rounded resize position.
 function remember(y){
  const row=Math.floor(y/pitch)
  anchor=row*columns
  fraction=y/pitch-row
  atEnd=y>0&&y>=maxScroll-1
 }
 function paint(y){
  const overscan=Math.ceil(120/pitch)+1
  const first=Math.max(0,Math.floor(y/pitch)-overscan)
  const last=Math.ceil((y+height)/pitch)+overscan
  const from=first*columns,to=Math.min(rows.length,last*columns)
  // A new pitch often changes only the empty space above/below the cards.
  const top=first*pitch,bottom=Math.max(0,Math.ceil(rows.length/columns)-last)*pitch
  if(top!==padTop){padTop=top;grid.style.paddingTop=top+'px'}
  if(bottom!==padBottom){padBottom=bottom;grid.style.paddingBottom=bottom+'px'}
  if(start===from&&end===to)return
  const added=start<0||from<start||to>end
  start=from;end=to
  for(const node of Array.from(grid.children)){
   const i=+node.dataset.row
   if(i<from||i>=to){
    const target=node.firstElementChild
    coverObserver?.unobserve(target)
    pendingCovers.delete(target)
    node.remove()
   }
  }
  const left=grid.firstElementChild?+grid.firstElementChild.dataset.row:to
  const right=grid.lastElementChild?+grid.lastElementChild.dataset.row+1:to
  const html=(a,b)=>rows.slice(a,b).map((row,i)=>card(row,i+a)).join('')
  if(left>from)grid.insertAdjacentHTML('afterbegin',html(from,left))
  if(right<to)grid.insertAdjacentHTML('beforeend',html(right,to))
  if(added)loadCovers(region)
 }
 function measure(){
  const initial=!pitch
  const style=getComputedStyle(grid)
  columns=asList?1:style.gridTemplateColumns.split(' ').length
  const gap=parseFloat(style.rowGap)||0
  pitch=grid.firstElementChild.getBoundingClientRect().height+gap
  if(!pitch)return
  const inset=getComputedStyle(region)
  const extent=Math.ceil(rows.length/columns)*pitch-gap+parseFloat(inset.paddingTop)+parseFloat(inset.paddingBottom)
  maxScroll=Math.max(0,extent-height)
  if(initial)remember(scroll)
  const y=(Math.floor(anchor/columns)+fraction)*pitch
  const before=region.scrollTop
  expected=atEnd?maxScroll:clamp(y,0,maxScroll)
  paint(expected)
  if(Math.abs(expected-before)>.5)region.scrollTop=expected
 }
 measure()
 galleryResize=new ResizeObserver(()=>{
  if(!region.isConnected||width===region.clientWidth&&height===region.clientHeight)return
  width=region.clientWidth;height=region.clientHeight
  measure()
 })
 galleryResize.observe(region)
 region.onscroll=()=>{
  // A resize may clamp scrollTop before the ResizeObserver callback.
  if(!region.isConnected||!pitch||width!==region.clientWidth||height!==region.clientHeight)return
  const y=region.scrollTop
  // Let subpixel trackpad movements accumulate past the rounding tolerance.
  if(Math.abs(y-expected)>1){remember(y);expected=y}
  paint(y)
 }
}
function renderGallery(reset=false){
 const shelf=$('.shelf')
 if(!shelf)return
 const directory=current.kind==='directory'
 const scroll=reset?0:(shelf.querySelector('.projectScroll')?.scrollTop??current.scroll??0)
 const latest=opened.filter(p=>!p.unlisted).map(p=>({title:p.name,path:p.path,size:[p.w,p.h],thumb:p.cover,act:'recent:'+p.id,time:p.lastUsed||0}))
 const byPath=new Map(latest.filter(x=>x.path).map(x=>[x.path.toLowerCase(),x]))
 if(desktop)for(const row of desktop.recents()){
  const tab=byPath.get(row.path.toLowerCase())
  if(tab){tab.time=Math.max(tab.time,row.time);tab.pinned=row.pinned}
  else latest.push(row)
 }
 latest.sort((a,b)=>(directory&&Number(!!b.pinned)-Number(!!a.pinned))||b.time-a.time)
 const query=directory?current.query.trim().toLowerCase():''
 const rows=directory?latest.filter(s=>!query||[s.title,s.path].some(t=>t?.toLowerCase().includes(query))):latest.filter(s=>!s.missing).slice(0,4)
 const asList=directory&&list
 if(asList)galleryTime??=new Intl.DateTimeFormat(uiLanguage.locale,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
 const card=(s,i)=>`<div data-row="${i}" class="projectEntry${s.missing?' missing':''}"><button class="sample" data-act="${s.act}" title="${esc(s.path||s.title)}" ${s.cover?'data-cover':''}>
 ${s.thumb?`<img loading="lazy" decoding="async" src="${s.thumb}" alt="">`:'<div class="checker blankThumb"></div>'}
 <span class="detail">${directory&&s.pinned?icon('pin',14):''}<span class="cut">${esc(s.title)}</span>${asList&&s.time?`<small class="recentTime">${galleryTime.format(s.time)}</small>`:''}<small class="dimensions">${s.missing?tr('重新定位…'):s.size.join(' × ')}</small></span></button>${desktop&&s.path?`<button class="entryMenu" aria-label="${tr('工程选项')}" title="${tr('工程选项')}">⋯</button>`:''}</div>`
 const windowed=directory&&rows.length>0
 const gallery=`<div class="gallery ${asList?'list':''}">${(windowed?rows.slice(0,1):rows).map(card).join('')}</div>`
 const empty=`<div class="emptyProjects">${query?tr('没有匹配的工程'):tr('还没有工程')}${directory?'':`<button data-act="open">${tr('打开工程…')}</button>`}</div>`
 const missing=directory?rows.filter(s=>s.missing).length:0
 const bar=directory?`<b>${tr('{0} 个工程',rows.length-missing)}${missing?' · '+tr('{0} 个待定位',missing):''}</b>${desktop?btn('refreshDirectory','refresh',tr('刷新工程目录（自动扫描作品文件夹及其子文件夹）')):''}<i class="spacer"></i>${btn('grid','grid',tr('网格视图'),'square '+active(!list),16)}${btn('list','list',tr('列表视图'),'square '+active(list),17)}`:
  `<b>${tr('最近打开')}</b><i class="spacer"></i><button class="allProjects" data-act="directory">${tr('查看全部')} ${icon('right',15)}</button>`
 stopCovers()
 shelf.innerHTML=`<div class="bar">${bar}</div>
 <div class="projectScroll" tabindex="0" role="region" aria-label="${directory?tr('工程目录'):tr('最近打开')}">${rows.length?gallery:empty}</div>`
 const region=shelf.querySelector('.projectScroll')
 desktop?.library.bind(region,rows)
 if(windowed)windowGallery(region,rows,card,scroll,asList)
 else{region.scrollTop=scroll;loadCovers(region)}
}
function home(){
 page.className='home'
 page.innerHTML=`<div class="landing"><h1 class="brand">${logo}<span>PhotoMind</span></h1>
 <div class="composer"><div class="promptBox"><textarea id="prompt" rows="1" aria-label="${tr('创作指令')}" placeholder="${tr('描述你的想法，或拖入图片…')}" maxlength="2500">${esc(current.draft)}</textarea>
 <div class="controls">${btn('attach','plus',tr('添加图像'),'square',20)}
 ${btn('submit','up',tr('发送创作指令  Enter'),'send square primary',18)}</div></div>
 <div class="sessionOptions" role="group" aria-label="${tr('会话选项')}">
 ${agentControls(current)}
 <button data-act="ratio" title="${tr('画布比例')}">${icon('ratio',16)}${current.customSize?current.customSize[0]:current.ratio?sizes[current.ratio][0]:tr('自动比例')}${icon('down',12)}</button>
 </div></div>
 <section class="shelf"></section></div>`
 renderGallery()
 desktop?.refreshRecents()
 const input=$('#prompt')
 input.oninput=()=>{
  current.draft=input.value
  $('.composer .send').disabled=!input.value.trim()
  if(!CSS.supports('field-sizing','content')){
   input.style.height='auto'
   input.style.height=input.scrollHeight+'px'
  }
 }
 input.oninput()
}
function blank(choose=false){
 const saved=read('lastCanvas').split('x').map(Number)
 const [,w,h]=canvasSize(current)
 const options=sizes.slice(1).concat(desktop?.plugins.canvases()||[])
 if(valid(...saved))options.unshift([tr('上次使用'),...saved])
 modal(choose?tr('画布尺寸'):tr('新建画布'),(choose?'':input('title',tr('工程名称'),tr('未命名工程'),'text','autofocus maxlength="70"'))+
 `<label>${tr('预设')}<select id="canvasPreset"><option value="">${tr('自定义')}</option>${options.map(([name,x,y],i)=>`<option value="${i}">${esc(name)}　${x} × ${y}</option>`).join('')}</select></label>
 <div class="row" style="align-items:end">${input('width',tr('宽度 · px'),w,'number','min="1" max="8192"')}<button id="rotateSize" type="button" aria-label="${tr('交换宽高')}" title="${tr('交换宽高')}" style="height:40px">⇄</button>${input('height',tr('高度 · px'),h,'number','min="1" max="8192"')}</div>`+
 (choose||!desktop?'':input('newPpi',tr('打印分辨率 · 像素/英寸'),w===2480&&h===3508?300:72,'number','min="1" max="12000"'))+
 (choose?'':`<label>${tr('背景')}<select id="base"><option value="白色">${tr('白色')}</option><option value="透明">${tr('透明')}</option><option value="黑色">${tr('黑色')}</option></select></label>`)+
 '<p id="warning" aria-live="polite"></p>',choose?ok('useSize',tr('使用尺寸')):ok('create',tr('创建画布')))
 const x=$('#width'),y=$('#height'),preset=$('#canvasPreset')
 function sync(){
  const a=+x.value,b=+y.value,allowed=valid(a,b)
  preset.selectedIndex=1+options.findIndex(([,u,v])=>a===u&&b===v)
  const unit=$('#newPpi')
  const badPpi=unit&&(!Number.isInteger(+unit.value)||+unit.value<1||+unit.value>12000)
  dialog.querySelector('.primary').disabled=!allowed||badPpi
  if(badPpi){$('#warning').textContent=tr('打印分辨率需为 1–12000 整数。');return}
  $('#warning').textContent=allowed?tr('{0} MP　·　单层像素约 {1} MiB（RGBA 8 位）',(a*b/1e6).toFixed(2),(a*b*4/1048576).toFixed(1)):tr('单边需为 1–8192 整数像素，合计不超过 1600 万像素。')
 }
 preset.onchange=()=>{if(preset.value===''){x.select();return}const [,a,b]=options[+preset.value];x.value=a;y.value=b;if($('#newPpi'))$('#newPpi').value=a===2480&&b===3508?300:72;sync()}
 if($('#newPpi'))$('#newPpi').oninput=sync
 $('#rotateSize').onclick=()=>{[x.value,y.value]=[y.value,x.value];sync()}
 x.oninput=y.oninput=sync
 sync();(choose?x:$('#title')).select()
}
function surface(w,h,src){
 const c=document.createElement('canvas');c.width=w;c.height=h
 if(src)c.getContext('2d').drawImage(src,0,0,w,h)
 return c
}
// Keep eyedropper readbacks off the full-size display surface. Repeated
// getImageData calls on the artwork can move an entire 4K canvas to the CPU.
let pickerContext
function sampleArt(art,x,y){
 const ctx=pickerContext??=surface(1,1).getContext('2d',{willReadFrequently:false})
 ctx.globalCompositeOperation='copy'
 ctx.drawImage(art,Math.floor(x),Math.floor(y),1,1,0,0,1,1)
 return ctx.getImageData(0,0,1,1).data
}
const layer=(name,c)=>({id:++seq,name,c,alpha:100,visible:true,mode:'source-over',locked:false,x:0,y:0})
const pic=url=>new Promise((resolve,reject)=>{const im=new Image();im.onload=()=>resolve(im);im.onerror=()=>reject(Error(tr('无法读取图片')));im.src=url})
function targetTab(){
 const p={id:++seq,name:tr('正在打开…'),kind:'project',draft:isSession(current)?current.draft:'',returnTo:current.id}
 tabs.push(p)
 return p
}
function init(p,name,w,h,layers,cover='',desc=tr('打开工程'),brief=''){
 Object.assign(p,{name,w,h,layers,sel:layers.at(-1).id,cover,brief,history:[],index:-1,rect:null,zoom:1,dx:0,dy:0,fit:true,loading:false,cmd:''})
 record(desc,p);p.saved=p.history[0]
 pane='layers';activate(p)
}
async function openSample(i,brief=''){
 if(desktop)return desktop.openSample(i,brief)
 const existing=opened.find(p=>p.sample===i)
 if(existing){
  if(brief&&!existing.cmd)existing.cmd=brief
  if(!tabs.includes(existing))tabs.push(existing)
  activate(existing)
  return
 }
 const s=samples[i],p=targetTab();p.sample=i
 p.name=s.title
 try{
  const layers=await Promise.all(s.layers.map(async ([name,url])=>layer(name,await pic(url))))
  if(tabs.includes(p))init(p,s.title,...s.size,layers,s.thumb,tr('打开工程'),brief)
 }catch{tabs.splice(tabs.indexOf(p),1);toast(tr('工程未能读取'))}
}
function valid(w,h){return Number.isInteger(w)&&Number.isInteger(h)&&w>0&&h>0&&w<=8192&&h<=8192&&w*h<=16000000}
function create(name,w,h,color,brief='',ppi=(w===2480&&h===3508||w===3508&&h===2480)?300:72){
 if(!valid(w,h)){if(dialog.open)$('#warning').textContent=tr('请检查尺寸。单边 1–8192 px，总计不超过 1600 万像素。');else toast(tr('画布尺寸过大或不合法'));return}
 save('lastCanvas',w+'x'+h)
 dialog.close()
 if(desktop)return desktop.create(name,w,h,color,brief,ppi)
 const p=targetTab(),layers=[]
 if(color!=='透明'){
  const c=surface(w,h),ctx=c.getContext('2d')
  ctx.fillStyle=color==='黑色'?'black':'white';ctx.fillRect(0,0,w,h)
  layers.push({...layer(tr('背景'),c),locked:true})
 }
 layers.push(layer(tr('图层 1'),surface(w,h)))
 init(p,name||tr('未命名工程'),w,h,layers,'',tr('新建画布'),brief)
 if(brief){p.cmd=brief;$('#cmd').value=brief;toast(tr('画布已建立，创作指令已保留。尚未连接模型。'))}
}
function record(label,p=current){
 p.history.splice(p.index+1)
 p.history.push({label,w:p.w,h:p.h,layers:p.layers.map(l=>({...l})),sel:p.sel})
 const limit=Math.min(48,Math.max(3,Math.floor(105000000/(p.w*p.h))))
 if(p.history.length>limit)p.history.shift()
 p.index=p.history.length-1
}
function change(label){
 record(label);current.rect=null;renderHead();refresh()
}
function jump(index){
 const p=current,rec=p.history[index]
 if(p.native)return desktop.jump(p,index)
 if(!rec)return
 if(p.w!==rec.w||p.h!==rec.h)p.fit=true
 Object.assign(p,{index,w:rec.w,h:rec.h,sel:rec.sel,layers:rec.layers.map(l=>({...l})),rect:null})
 renderHead();refresh()
}
// A single duration for the whole drawing. In older projects use the recorded
// revision speeds only to estimate a total, never to change pace mid-playback.
function strokeDuration(tape){
 if(tape.elapsedUs>0)return tape.elapsedUs/1000
 const fallback=clamp(Math.round(tape.count/120),15,1800)
 let steps=tape.count,seconds=0
 for(const [start,end,speed] of tape.pace||[]){
  steps-=end-start
  seconds+=(end-start)/speed
 }
 return 1000*(seconds+steps/fallback)
}
function timeLabel(seconds){
 if(seconds<10)return tr('{0} 秒',seconds.toFixed(2))
 const s=Math.round(seconds)
 return (s>=3600?Math.floor(s/3600)+':'+pad(Math.floor(s/60)%60):Math.floor(s/60))+':'+pad(s%60)
}
// A multiplier always scales the whole drawing. Bare numbers are absolute
// steps/s on the drawing track and revision multipliers on the history track.
function replayInterval(value,duration,count){
 if(value==='recorded'||value==='auto'||value.endsWith('x'))
  return duration/Math.max(1,count-1)/(value.endsWith('x')?parseFloat(value):1)
 return 1000/+value
}
function replayRates(tape,duration){
 if(!tape)return [[.5,1,2,4].map(n=>[String(n),n+'×'])]
 const measured=tape.elapsedUs>0
 const length=factor=>(measured?'':tr('约'))+timeLabel(duration/1000/factor)
 const speeds=[['auto',tr('原速'),length(1),tr('均匀播放笔触')]]
 if(tape.clock?.length&&tape.clock.some(entry=>entry[2]>0)){
  const detail=measured?tr('保留停顿和成批落笔'):tr('缺少计时的部分按估时播放')
  speeds.unshift(['recorded',tr('实录'),measured?length(1):'',detail])
 }
 for(const n of [.5,.75,1.25,1.5,2,3,4])speeds.push([n+'x',n+'×',length(n)])
 return [speeds,[1,5,15,30,120,600,1800].map(n=>[String(n),tr('{0} 步/秒',n)])]
}
function bindRatePicker(trigger,picker,units=[tr('倍速'),tr('步数')]){
 const exporting=picker.id==='movieRate'
 const prefix=exporting?picker.id:'speed'
 picker.classList.add('ratePicker')
 let groups
 const buttons=()=>Array.from(picker.querySelectorAll('[role=radio]'))
 function show(group){
  const rows=groups[group]
  const tab=groups.length>1
  const active=Math.max(0,rows.findIndex(row=>row[0]===trigger.value))
  picker.innerHTML=(tab?`<div role="tablist" aria-label="${tr('速度单位')}">`+
   units.map((label,i)=>`<button role="tab" id="${prefix}Tab${i}" data-group="${i}" aria-controls="${prefix}List" aria-selected="${i===group}" tabindex="${i===group?0:-1}">${label}</button>`).join('')+'</div>':'')+
   `<div role="radiogroup" class="speedList" id="${prefix}List" ${tab?'aria-labelledby="'+prefix+'Tab'+group+'"':`aria-label="${tr('播放速度')}"`}>`+
   rows.map(([value,label,span,note],i)=>`<button role="radio" data-rate="${value}" aria-checked="${value===trigger.value}" tabindex="${i===active?0:-1}">
    <span>${label}</span><small>${span||''}</small>${note?'<small class="rateNote">'+note+'</small>':''}${icon('check',16)}</button>`).join('')+'</div>'
 }
 function selectGroup(i){
  show(i)
  picker.querySelector('[aria-selected=true]').focus({preventScroll:true})
  reveal()
 }
 function reveal(){
  const selected=picker.querySelector('[aria-checked=true]')
  if(exporting){
   // Keep the common accelerations visible in the smallest window.
   const target=selected||picker.querySelector('[data-rate=auto]')
   if(target)target.parentElement.scrollTop+=target.getBoundingClientRect().top-
    target.parentElement.getBoundingClientRect().top-target.offsetHeight
  }else selected?.scrollIntoView({block:'nearest'})
 }
 function align(){
  const r=trigger.getBoundingClientRect()
  picker.style.bottom=(innerHeight-r.top+5)+'px'
  picker.style.maxHeight=(r.top-14)+'px'
  picker.style.right=Math.max(8,Math.min(innerWidth-r.right,innerWidth-240))+'px'
 }
 picker.onbeforetoggle=e=>{
  if(e.newState==='closed')return
  align()
  show(Math.max(0,groups.findIndex(rows=>rows.some(row=>row[0]===trigger.value))))
 }
 picker.ontoggle=()=>{
  if(!picker.matches(':popover-open'))return
  const selected=picker.querySelector('[aria-checked=true]')
  selected?.focus({preventScroll:true})
  reveal()
 }
 picker.onclick=e=>{
  const b=e.target.closest('button')
  if(!b)return
  if(b.dataset.group!=null){selectGroup(+b.dataset.group);return}
  picker.hidePopover()
  trigger.focus({preventScroll:true})
  if(trigger.value!==b.dataset.rate){
   trigger.value=b.dataset.rate
   trigger.dispatchEvent(new Event('change',{bubbles:true}))
  }
 }
 picker.onkeydown=e=>{
  const key=e.key
  if(e.altKey||e.ctrlKey||e.metaKey)return
  e.stopPropagation()
  if(key==='Escape'){e.preventDefault();picker.hidePopover();trigger.focus();return}
  if(key==='ArrowLeft'||key==='ArrowRight'){
   e.preventDefault()
   if(groups.length>1)selectGroup(1-(+picker.querySelector('[aria-selected=true]').dataset.group))
  }else if(['ArrowDown','ArrowUp','Home','End'].includes(key)){
   e.preventDefault()
   const list=buttons(),i=list.indexOf(e.target)
   const index=key==='Home'?0:key==='End'?list.length-1:i<0?list.findIndex(b=>b.tabIndex===0):
    (i+(key==='ArrowUp'?-1:1)+list.length)%list.length
   for(const [j,b] of list.entries())b.tabIndex=j===index?0:-1
   list[index].focus()
  }
 }
 picker.realign=align
 return (items=groups,value=trigger.value)=>{
  groups=items
  const option=groups.flat().find(row=>row[0]===value)||groups[0][0]
  trigger.value=option[0]
  trigger.innerHTML=option[1]+icon('down',13)
  trigger.title=option.slice(1).filter(Boolean).join(' · ')
  trigger.setAttribute('aria-label',picker.getAttribute('aria-label')+'，'+trigger.title)
 }
}
// Follow the recorded gaps and simultaneous submissions only in real-time mode.
function recordedMarks(clock,i,elapsed,limit=Infinity){
 let lo=0,hi=clock.length
 while(lo<hi){
  const mid=(lo+hi)>>>1
  if(clock[mid][1]<=i)lo=mid+1
  else hi=mid
 }
 const first=clock[lo]
 if(!first)return null
 if(first[0]>i)return {until:first[0]}
 let index=i,time=0
 for(let k=lo;k<clock.length&&index<limit;k++){
  const [start,end,us]=clock[k]
  if(start>index)break
  const wait=start===index?us/1000:0
  const next=time+wait
  if(index>i&&next>elapsed)break
  index=end;time=next
  if(time>=elapsed)break
 }
 return {index,delay:time}
}

function replay(preferEdits=false,original=replays[current.sample]){
 const p=current,edits=p.history.length>1
 const saved=p.replayPosition
 delete p.replayPosition
 const resume=saved&&saved.version===(p.native?p.revision:p.history[p.index])&&
  (saved.track==='original'?original:edits)?saved:null
 if(!original&&!edits){toast(tr('还没有可回放的编辑。画几笔后再试试。'));return}
 const player=document.createElement('dialog')
 player.id='replay'
 player.setAttribute('aria-label',tr('绘画回放'))
 player.innerHTML=`<div class="screen"></div>
 <div class="transport">
 <button class="square" id="prevMark" title="${tr('上一步  ←')}">${icon('down',15)}</button>
 <button class="square" id="toggleReplay" autofocus></button>
 <button class="square" id="nextMark" title="${tr('下一步  →')}">${icon('down',15)}</button>
 <select id="track" aria-label="${tr('回放内容')}" ${original&&edits?'':'disabled'}>
 ${original?`<option value="original">${tr('逐笔回放')}</option>`:''}
 ${edits?'<option value="edits">'+(p.native?tr('工程历史'):tr('本次编辑'))+'</option>':''}</select>
 <input aria-label="${tr('回放进度')}" type="range" min="0" step="1" id="seek">
 <output></output><button id="skipGap" hidden></button>
 <button id="rate" popovertarget="ratePicker" aria-haspopup="dialog"></button>
 <div id="ratePicker" role="dialog" aria-label="${tr('播放速度')}" popover></div>
 ${btn('zoomMenu','zoom',tr('缩放比例'),'square',15)}
 <i class="line"></i><button id="endReplay" title="${tr('退出回放  Esc')}">${icon('close',16)}${tr('退出')}</button></div>`
 // Keep the displayed surface itself. Repeated GPU canvas-to-canvas copies
 // followed by resizing the source can turn a paused frame transparent.
 const parked=resume?.preview
 const canvas=parked?.canvas||document.createElement('canvas')
 canvas.className='checker'
 player.querySelector('.screen').append(canvas)
 const screen=canvas.parentElement
 // Zoom the presented frame only. Seeking or changing sampling never
 // rerenders marks or writes back to the editor's view or project.
 let magnification=resume?.magnification||0,screenWidth=0,screenHeight=0,panX=0,panY=0,drag,lastWidth,lastHeight
 function sizeFrame(){
  const w=lastWidth=canvas.extent?.[0]||p.w,h=lastHeight=canvas.extent?.[1]||p.h
  const k=magnification||Math.min(screenWidth/w,screenHeight/h)
  const dx=Math.max(0,(w*k-screenWidth)/2),dy=Math.max(0,(h*k-screenHeight)/2)
  panX=clamp(panX,-dx,dx);panY=clamp(panY,-dy,dy)
  canvas.style.width=magnification?w*k+'px':''
  canvas.style.translate=panX||panY?panX+'px '+panY+'px':''
  canvas.style.cursor=dx||dy?'grab':''
  sampleView(canvas,w,h,k)
 }
 const frameObserver=new ResizeObserver(([{contentRect:r}])=>{
  screenWidth=r.width;screenHeight=r.height;sizeFrame()
 })
 frameObserver.observe(screen)
 player.magnify=value=>{
  magnification=value;panX=panY=0;sizeFrame()
 }
 player.sample=sizeFrame
 screen.onpointerdown=e=>{
  if(!magnification||e.target!==canvas||e.button!==0)return
  screen.setPointerCapture(e.pointerId);drag=[e.clientX-panX,e.clientY-panY]
 }
 screen.onpointermove=e=>{
  if(!drag||!screen.hasPointerCapture(e.pointerId))return
  panX=e.clientX-drag[0];panY=e.clientY-drag[1];sizeFrame()
 }
 screen.onlostpointercapture=()=>{drag=null}
 document.body.append(player)
 const stage=$('.workspace'),toggle=$('#toggleReplay'),seek=$('#seek'),track=$('#track'),rate=$('#rate')
 const picker=$('#ratePicker'),skip=$('#skipGap'),describeRate=bindRatePicker(rate,picker)
 // Size the overlay before the restored loupe starts observing its canvas.
 // Further resizes must run outside the observer delivery cycle.
 let layoutFrame
 function placePlayer(){
  const r=stage.getBoundingClientRect()
  // On small windows the modal can use the space normally reserved for the panels.
  const area=r.width<560?stage.parentElement.getBoundingClientRect():r
  place(player,area.x,r.y,area.width,r.height)
  if(picker.matches(':popover-open'))picker.realign()
 }
 placePlayer()
 const resize=new ResizeObserver(()=>{
  cancelAnimationFrame(layoutFrame)
  layoutFrame=requestAnimationFrame(placePlayer)
 })
 resize.observe(stage)
 const showMark=original&&(original.native?desktop.showMark(p,canvas,original):original.external?desktop.galleryPlayer(original,canvas):markPlayer(original,canvas))
 const counter=player.querySelector('output'),prev=$('#prevMark'),next=$('#nextMark')
 const positions=resume?.positions||{}
 const duration=original&&strokeDuration(original)
 let activeTrack,displayed,running=false,clock,origin,token=0,renderMs=0,busy=false
 let gap,offset=0
 const progress=()=>gap?clamp(performance.now()-gap.from,0,gap.delay):offset
 const position=()=>({rate:rate.value,step:+seek.value,offset:progress()})
 function clearGap(){
  gap=null;skip.hidden=true;counter.hidden=false
 }
 function pause(){
  clearTimeout(clock);running=false
  offset=progress();clearGap();showMark?.clear?.()
  toggle.innerHTML=icon('play',18);toggle.title=tr('播放  Space')
  if(!busy&&displayed)counter.value=displayed.label
 }
 // A menu item disappears as soon as it opens a dialog. Give the dialog a
 // stable return target so Space works immediately if the user cancels.
 player.pauseForDialog=()=>{pause();toggle.focus({preventScroll:true})}
 function schedule(){
  clearTimeout(clock)
  if(!running||busy)return
  const i=+seek.value
  if(track.value==='edits'){
   clock=setTimeout(()=>frame(i+1),Math.max(0,650/+rate.value-renderMs))
   return
  }
  // Switching during the initial blank frame must also start the duration
  // clock at the first visible action, after it has arrived.
  if(i===0&&(rate.value==='auto'||rate.value.endsWith('x'))){frame(1);return}
  const now=performance.now(),next=now+Math.max(0,1000/(showMark?.prepare?60:30)-renderMs)
  const recorded=rate.value==='recorded'
  const at=origin?.stamp??now
  const plan=recorded&&recordedMarks(original.clock,i,next-at)
  if(plan?.index!=null){
   // Keep the actual submission deadline even when several batches share a frame.
   const stamp=at+plan.delay
   origin={stamp}
   gap={...plan,from:at,stamp}
   if(showMark?.prepare){
    const later=recordedMarks(original.clock,plan.index,5000,plan.index+2048)
    showMark.prepare(plan.index,later?.delay<=5000?later.index-plan.index:0)
   }
   waitUntil(Math.max(next,stamp),()=>frame(plan.index))
   return
  }
  // Anchor to the first visible step, not the completion time of each render.
  // At most one frame is in flight. Late renders catch up by drawing a prefix.
  const end=plan?.until??original.count
  const interval=replayInterval(rate.value,duration,original.count)
  if(origin?.step==null)origin={at:now,step:i}
  showMark?.prepare?.(i+1,Math.min(end-i-1,Math.ceil(5200/interval)))
  const due=step=>origin.at+(step-origin.step)*interval
  const target=Math.min(due(end),Math.max(due(i+1),next))
  waitUntil(target,()=>{
   const step=origin.step+Math.floor((performance.now()-origin.at)/interval)
   frame(Math.min(end,Math.max(i+1,step)))
  })
 }
 function waitUntil(target,run){
  const wait=()=>{
   const ms=Math.max(0,Math.ceil(target-performance.now()))
   // Real recordings may contain minutes of deliberation. A single timer
   // refreshes the remaining wait once a second, without requesting frames.
   const countdown=gap&&gap.delay>=3000
   if(countdown){
    const s=Math.ceil(ms/1000),label=Math.floor(s/60)+':'+pad(s%60)
    skip.hidden=false;counter.hidden=true
    skip.textContent=tr('等待 {0} · 跳过',label)
    skip.title=tr('跳过等待，显示下一次落笔')
   }
   clock=setTimeout(()=>performance.now()<target?wait():run(),countdown?Math.min(ms,1000):Math.min(ms,2147483000))
  }
  wait()
 }
 skip.onclick=()=>{
  if(!gap||!running)return
  origin={stamp:performance.now()}
  toggle.focus({preventScroll:true})
  frame(gap.index)
 }
 async function frame(index){
  clearTimeout(clock);clearGap();offset=0
  const begin=performance.now(),ticket=++token,valid=()=>ticket===token&&player.open
  const i=cursor(index)
  if(displayed?.track===track.value&&displayed.step===i){
   busy=false;renderMs=0;counter.value=displayed.label
   if(i===+seek.max)pause()
   else schedule()
   return
  }
  busy=true
  counter.value=(track.value==='original'?i:i+1)+' / '+(+seek.max+(track.value==='edits'?1:0))
  if(track.value==='original'){
   try{
    const label=await showMark(i,valid)
    if(!valid())return
    counter.value=tr(label)+'  '+i+' / '+seek.max
   }catch(error){if(valid()){console.error(error);player.close();toast(tr('逐笔回放读取失败'))}return}
  }else{
   if(p.native){
    try{await desktop.historyFrame(p,canvas,p.history[i].revision,valid)}catch(e){if(valid()){player.close();toast(e.message)}return}
    if(!valid())return
   }else paint(p.history[i],canvas)
   counter.value=(i+1)+' / '+p.history.length
  }
  busy=false;present(i)
  renderMs=performance.now()-begin
  if(i===+seek.max)pause()
  else schedule()
 }
 function play(from){
  running=true;toggle.innerHTML=icon('pause',18);toggle.title=tr('暂停  Space')
  origin=offset&&from&&rate.value==='recorded'?{stamp:performance.now()-offset}:null
  const uniform=rate.value==='auto'||rate.value.endsWith('x')
  frame(!from&&uniform?1:from)
 }
 function cursor(index){
  seek.value=clamp(index,0,+seek.max)
  prev.disabled=+seek.value===0;next.disabled=+seek.value===+seek.max
  return +seek.value
 }
 function present(i){
  displayed={step:i,track:track.value,label:counter.value}
  counter.dataset.step=i;counter.dataset.track=track.value
  canvas.style.setProperty('--aspect',canvas.width/canvas.height)
  if((canvas.extent?.[0]||p.w)!==lastWidth||(canvas.extent?.[1]||p.h)!==lastHeight)sizeFrame()
  if(i&&track.value==='original'){
   const size=original.native?canvas.extent:[p.w,p.h]
   const mark=original.native?canvas.mark:canvas.mark?.map((v,k)=>v*size[k%2]/(k%2?canvas.height:canvas.width))
   globalThis.photoMindTracker?.show(screen,canvas,mark,size||[p.w,p.h],false,!running)
  }else globalThis.photoMindTracker?.clear(screen)
 }
 function start(savedFrame){
  clearTimeout(clock);clearGap();origin=null;showMark?.clear?.()
  if(picker.matches(':popover-open'))picker.hidePopover()
  activeTrack=track.value
  const pos=positions[activeTrack]
  const marks=activeTrack==='original'
  describeRate(replayRates(marks?original:null,duration),pos?.rate??(marks?'':'1'))
  seek.max=marks?original.count:p.history.length-1
  if(pos){
   pause()
   offset=pos.offset||0
   if(savedFrame){
    counter.value=savedFrame.label;present(cursor(pos.step))
   }else{frame(pos.step);offset=pos.offset||0}
  }else play(0)
 }
 toggle.onclick=()=>running?pause():play(+seek.value===+seek.max?0:+seek.value)
 function step(by){pause();frame(+seek.value+by)}
 prev.onclick=()=>step(-1)
 next.onclick=()=>step(1)
 seek.oninput=()=>step(0)
 track.onchange=()=>{
  positions[activeTrack]=position()
  start()
 }
 rate.onchange=()=>{
  origin=null;offset=0;clearGap();showMark?.clear?.();describeRate()
  if(!busy&&displayed)counter.value=displayed.label
  schedule()
 }
 $('#endReplay').onclick=()=>player.close()
 player.onkeydown=e=>{
  if(e.target===rate||e.target===skip||e.target.closest('[data-act="zoomMenu"]'))return
  if(e.key===' '&&e.target.tagName!=='SELECT'){e.preventDefault();if(!e.repeat)toggle.click()}
  if(['ArrowLeft','ArrowRight'].includes(e.key)&&e.target.tagName!=='SELECT'){
   e.preventDefault();step(e.key==='ArrowRight'?1:-1)
  }
 }
 // Keep the user's target even if the render is still in flight. Superseded
 // frames and workers are released. Only two recent previews stay resident.
 player.leave=remember=>{
  if(remember&&player.open){
   positions[activeTrack]=position()
   const state=p.replayPosition={version:p.native?p.revision:p.history[p.index],track:activeTrack,positions,magnification,used:performance.now()}
   if(p.native&&(!original||original.native))state.source=original
   if(p.native&&displayed?.track===activeTrack&&displayed.step===+seek.value&&canvas.width*canvas.height<=2e6)
    state.preview={canvas,label:displayed.label}
   for(const old of tabs.map(t=>t.replayPosition).filter(Boolean).sort((a,b)=>b.used-a.used).slice(2)){
    if(old.preview)old.preview.canvas.width=old.preview.canvas.height=1
    delete old.preview;delete old.source
   }
  }
  player.onclose=null
  frameObserver.disconnect()
  player.close()
  globalThis.photoMindTracker?.clear(canvas.parentElement)
  pause();token++;resize.disconnect();cancelAnimationFrame(layoutFrame);player.remove();showMark?.dispose?.()
  if(!p.replayPosition?.preview)canvas.width=canvas.height=1
  else canvas.remove()
  lockReplayTools(false)
  if(original?.native)desktop.endReplay(p)
 }
 player.onclose=()=>player.leave(false)
 if(resume)track.value=resume.track
 else if(edits&&(preferEdits||!original))track.value='edits'
 player.show();lockReplayTools(true);start(parked)
}

// Width is a workspace preference. Only change placement of the existing
// canvas during a drag. Never redraw its pixels or rebuild the layer list.
function bindSideGrip(){
 const grip=$('#sideGrip'),min=+grip.ariaValueMin
 let width=+read('sideWidth')||0,drag=null,frame=0
 function sync(){
  const max=Math.max(min,Math.min(520,Math.floor(innerWidth*.42)))
  const next=clamp(width||(innerWidth<=950?233:266),min,max)
  if(+grip.ariaValueMax!==max)grip.setAttribute('aria-valuemax',max)
  if(+grip.ariaValueNow===next)return
  grip.setAttribute('aria-valuenow',next)
  page.style.setProperty('--inspector',next+'px')
 }
 function set(value,commit){
  cancelAnimationFrame(frame);frame=0
  width=value?clamp(Math.round(value),min,+grip.ariaValueMax):0
  sync()
  if(commit){layout();save('sideWidth',width||'')}
 }
 function end(commit){
  if(!drag)return
  const {id,start,next}=drag
  drag=null
  grip.classList.remove('resizing')
  if(grip.hasPointerCapture(id))grip.releasePointerCapture(id)
  if(!grip.isConnected)return
  set(commit?next:start,commit)
 }
 grip.sync=sync;sync()
 grip.onpointerdown=e=>{
  if(e.button!==0||drag||gesture)return
  closeMenu()
  grip.setPointerCapture(e.pointerId)
  drag={id:e.pointerId,x:e.clientX,initial:+grip.ariaValueNow,start:width,next:width}
  grip.classList.add('resizing')
 }
 grip.onpointermove=e=>{
  if(drag?.id!==e.pointerId)return
  drag.next=Math.max(min,drag.initial+drag.x-e.clientX)
  if(!frame)frame=requestAnimationFrame(()=>{
   frame=0
   if(grip.isConnected&&drag)set(drag.next,false)
  })
 }
 grip.onpointerup=e=>{if(drag?.id===e.pointerId)end(true)}
 grip.onlostpointercapture=grip.onpointercancel=()=>end(false)
 grip.ondblclick=()=>set(0,true)
 grip.onkeydown=e=>{
  if(e.key==='Escape'&&drag){e.preventDefault();end(false);return}
  if(drag||e.ctrlKey||e.metaKey||e.altKey)return
  const step=e.shiftKey?32:8,now=+grip.ariaValueNow
  const next={ArrowLeft:now+step,ArrowRight:now-step,Home:min,End:+grip.ariaValueMax,Enter:0}[e.key]
  if(next!=null){e.preventDefault();set(next,true)}
 }
}

function inspectorMarkup(){return ` <aside id="side"><div id="colors"></div><div id="layers"></div></aside>
 <div id="sideGrip" role="separator" tabindex="0" aria-label="${tr('右侧面板宽度')}" aria-orientation="vertical" aria-controls="side" aria-valuemin="228" title="${tr('左右拖动调整面板宽度，双击恢复默认')}"></div>`}
function railMarkup(){return Object.entries(toolList).map(([k,[title]])=>(['pen','hand'].includes(k)?'<hr>':'')+btn('tool:'+k,k,keymap.title('tool:'+k,title),'square '+active(k===tool),19)).join('')+
 `<hr><div class="chips"><button class="back" data-act="bg" title="${tr('背景色')}" style="--swatch:${bg}"></button><button data-act="fg" title="${tr('前景色')}" style="--swatch:${fg}"></button>${btn('swap','swap',keymap.title('swap',tr('交换颜色')),'flip',12)}</div>`}
function editor(){
 page.className='editor'+(!showSide?' hideSide':'')+(focus?' focus':'')
 page.innerHTML=`<section class="options"></section><nav class="rail"></nav><section class="workspace">
 <div id="viewport" tabindex="0" aria-label="${tr('绘画区域')}"><canvas id="art" class="checker"></canvas><div id="marquee" hidden></div><div id="cursor" aria-hidden="true" hidden>${icon('pick',21)}</div></div>
 <div class="agentbox" ${hideBar?'hidden':''}>${agentControls(current)}<i class="line"></i>
 <input id="cmd" aria-label="${tr('编辑指令')}" value="${esc(current.cmd)}" placeholder="${tr('输入编辑指令，或按 / 查看操作')}">
 ${btn('commands','sliders',tr('快捷操作'))+btn('submit','up',tr('发送指令'),'primary square send',18)}</div></section>
${inspectorMarkup()}
 <footer class="status"></footer>`
 bindSideGrip()
 $('#cmd').oninput=e=>current.cmd=e.target.value
 bindViewport();if(current.native&&current.panel)desktop.mountPanel(current)
 if(current.native)desktop.creation.mount(current)
 renderColors();refresh();liveUI?.syncLock(current);$('#viewport').focus({preventScroll:true})
}
function refresh(){renderOptions();renderLayers();paint();renderStatus();layout()}
function selected(){return current.layers.find(l=>l.id===current.sel)}
function renderOptions(){
 const p=current
 if(tool==='pen'&&p.pen?.range)brush=clamp(brush,p.pen.range.min,p.pen.range.max)
 $('.options').innerHTML=`${['pen','eraser'].includes(tool)?`<button class="toolset" data-act="tip" title="${tr('选择画笔')}">${icon(tool,18)}${toolList[tool][0]}${icon('down',12)}</button>`:`<div class="toolset">${icon(tool,18)}${toolList[tool][0]}</div>`}<div class="line"></div>`+
 (['pen','eraser'].includes(tool)?`<button class="brushSize" data-act="tip"><i class="brushDot"></i><span class="tipName">${esc(p.pen&&tool==='pen'?p.pen.name:brushNames[tip])}</span>${icon('down',12)}</button>
 <label><span class="optionLabel">${tr('大小')}</span><button class="brushSize" data-act="size" title="${tr('画笔大小')}"><span id="brushLabel">${brush} px</span>${icon('down',12)}</button></label><div class="line"></div>
 <label><span class="optionLabel">${tr('不透明度')}</span><input id="alpha" aria-label="${tr('不透明度')}" type="range" min="1" max="100" value="${alpha}"><span id="alphaVal">${alpha}%</span></label>`:
 tool==='text'?`<label>${tr('字号')}<input type="number" id="fontSize" min="6" max="500" style="width:68px" value="${fontSize}"> px</label><span class="tip">${tr('单击画布输入文字')}</span>`:
 ['select','crop'].includes(tool)?`<span class="tip">${p.rect?p.rect.slice(2).join(' × ')+' px':tr('拖动以选择矩形区域')}</span><button class="chip" data-act="cut" ${p.rect?'':'disabled'}>${p.native?tr('从选区新建'):tr('裁剪到选区')}</button><button data-act="clear">${tr('取消')}</button>`:
 `<span class="tip">${({zoom:tr('单击放大 · Alt 单击缩小'),move:tr('拖动当前图层'),pick:tr('点击画面拾取前景色'),hand:tr('拖动画布 · 滚轮缩放')})[tool]}</span>`)+
 `${p.native?desktop.options():''}<i class="spacer"></i><button class="square" data-act="undo" title="${esc(keymap.title('undo',tr('撤销')))}" ${p.index?'':'disabled'}>${icon('undo')}</button><button class="square" data-act="redo" title="${esc(keymap.title('redo',tr('重做')))}" ${p.index+1<p.history.length?'':'disabled'}>${icon('redo')}</button><i class="line"></i>${btn('side','panel',keymap.title('side',tr('显示或隐藏面板'))) }`
 $('.rail').innerHTML=railMarkup()
 $('#viewport').updateCursor()
}
function setBrushSize(value){
 if(!Number.isFinite(value))return
 const range=tool==='pen'&&current.pen?.range
 brush=range?clamp(range.decimal?value:Math.round(value),range.min,range.max):clamp(Math.round(value),1,500)
 const label=$('#brushLabel')
 if(label)label.textContent=brush+' px'
 $('#viewport')?.updateCursor()
}
function renderStatus(){
 const p=current,bar=$('.status')
 if(!bar||!p.layers)return
 if(!bar.firstElementChild)bar.innerHTML=btn('out','minus',keymap.title('out',tr('缩小')),'square',14)+`<button data-act="zoomMenu" aria-label="${tr('缩放比例')}"></button>`+
 btn('in','plus',keymap.title('in',tr('放大')),'square',14)+btn('fit','fit',keymap.title('fit',tr('适应屏幕')),'square',15)+
 `<div class="line"></div>${p.native?`<button id="docSize" data-act="sizeMenu" title="${tr('调整图像或画布大小')}"></button>`:'<span id="docSize"></span>'}<i class="line miniHide"></i><span class="miniHide">sRGB</span>
 <i class="spacer"></i><span id="xy"></span><i class="spacer"></i><span id="docStatus"></span>
 <i class="line"></i>
 ${btn('bar','terminal',keymap.title('bar',tr('指令栏')),'square',15)}${btn('focus','expand',tr('专注模式  Tab'),'square',14)}`
 const size=`${p.w} × ${p.h} px`+(p.native?'　'+p.ppi+' ppi':''),info=p.native?desktop.status(p):p.index+1+' / '+p.history.length+' '+tr('· 本次编辑')
 if($('#docSize').textContent!==size)$('#docSize').textContent=size
 if(bar.lastInfo!==info){$('#docStatus').innerHTML=info;bar.lastInfo=info}
 if(p.native)desktop.plugins.editorStatus(p,bar)
}
// Follow the drawing area, including panels mounted by a live extension.
// ResizeObserver runs after the browser has sized the surrounding controls.
function watchStage(stage){
 viewportObserver??=new ResizeObserver(([{target,contentRect}])=>{
  const size=target.layoutSize
  if(target.isConnected&&(!size||size.width!==contentRect.width||size.height!==contentRect.height))layout(true)
 })
 viewportObserver.disconnect()
 viewportObserver.observe(stage)
}
function layout(resizing=false){
 if(current?.live)return liveUI.layout(current)
 const p=current,v=$('#viewport')
 if(!v)return
 v.layoutSize=v.bounds=v.getBoundingClientRect()
 if(p.fit){
  const margin=innerWidth<740?26:66
  p.zoom=Math.max(.01,Math.min((v.bounds.width-margin)/p.w,(v.bounds.height-margin)/p.h));p.dx=p.dy=0
 }
 updateZoom(p,v,resizing)
}
function updateZoom(p,v,resizing=false){
 positionArt(p,v,resizing)
 const button=$('.status [data-act=zoomMenu]'),text=Math.round(p.zoom*1000)/10+'%'
 if(button&&button.textContent!==text)button.textContent=text
}
function positionArt(p,v,resizing=false){
 if(p.native&&!resizing)desktop.views.changed(p)
 p.left=(v.bounds.width-p.w*p.zoom)/2+p.dx;p.top=(v.bounds.height-p.h*p.zoom)/2+p.dy
 const canvas=$('#art')
 place(canvas,p.left,p.top,p.zoom*p.w,p.zoom*p.h)
 sampleView(canvas,p.w,p.h,p.zoom)
 positionSelection(p)
 v.updateCursor()
}
function positionSelection(p){
 const box=$('#marquee')
 if(box.hidden!==!p.rect)box.hidden=!p.rect
 if(p.rect){const [x,y,w,h]=p.rect;place(box,p.left+x*p.zoom,p.top+y*p.zoom,w*p.zoom,h*p.zoom)}
}
function place(n,x,y,w,h){
 Object.assign(n.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'})
}
// A display preference shared by editor, live view, replay and the loupe.
// Do not put it in a document, exported image, or undo/redo state.
const samplingModes=['auto','pixel','smooth']
let sampling=read('sampling','auto')
if(!samplingModes.includes(sampling))sampling='auto'
function crispPixels(w,h,k){
 return k>1&&sampling!=='smooth'&&(sampling==='pixel'||k>=8||k>=2&&Math.max(w,h)<=256)
}
function sampleView(canvas,w,h,k){
 const mode=crispPixels(w,h,k)?'pixelated':''
 if(canvas.style.imageRendering!==mode)canvas.style.imageRendering=mode
}
function zoomMenu(el){
 const kind=el.closest('#replay')?'replay':current.live?'live':''
 const scale=kind?kind+'Scale':'scale',fit=kind?kind+'Fit':'fit'
 const labels=[tr('自动'),tr('像素清晰'),tr('平滑')]
 menu(el,item(fit,'fit',tr('适应窗口'))+
  [25,50,75,100,150,200,400,800,1600].map(n=>item(scale+':'+n,'zoom',n+'%')).join('')+
  '<hr><div class="sectionTitle">'+tr('放大显示')+'</div>'+
  samplingModes.map((mode,i)=>item('sampling:'+mode,['sliders','grid','image'][i],labels[i],mode===sampling?icon('check',14):'')).join(''))
}
function zoom(f,x=0,y=0){
 const p=current,old=p.zoom
 p.fit=false;p.zoom=clamp(f,.01,Math.max(32,old));p.dx=x-(x-p.dx)*p.zoom/old;p.dy=y-(y-p.dy)*p.zoom/old
 // Zoom changes the artwork, never its viewport. Resize and panel changes
 // already refresh these bounds in layout().
 updateZoom(p,$('#viewport'))
}
function paint(p=current,c=$('#art')){
 if(p.native)return desktop.draw(p,c)
 if(c.width!==p.w||c.height!==p.h){c.width=p.w;c.height=p.h}
 const ctx=c.getContext('2d')
 ctx.clearRect(0,0,c.width,c.height)
 ctx.save()
 for(const l of p.layers){
  if(!l.visible)continue
  ctx.globalAlpha=l.alpha/100;ctx.globalCompositeOperation=l.mode;ctx.drawImage(l.c,l.x,l.y)
 }
 ctx.restore()
}
function drawThumb(canvas,layer,p){
 const scale=Math.min(82/p.w,60/p.h),ctx=canvas.getContext('2d')
 ctx.clearRect(0,0,82,60)
 ctx.drawImage(layer.c,(82-p.w*scale)/2,(60-p.h*scale)/2,p.w*scale,p.h*scale)
}
function historyRow(p,i){
 const step=p.history[i]
 return `<div class="historyrow ${i===p.index?'selected':''}"><button data-act="jump:${i}" title="${esc(step.label)}"><small>${pad(i+1)}</small><span class="cut">${esc(step.label)}</span></button>
  ${p.native?`<button data-act="versions:${step.revision}" title="${tr('命名、比较或从此处创建副本')}" aria-label="${tr('版本选项')}">···</button>`:''}</div>`
}
function scrollHistory(p,container,top){
 const row=36,total=p.history.length
 const spacer=document.createElement('div'),list=document.createElement('div')
 spacer.className='historySpace'
 spacer.style.height=(row*total)+'px'
 spacer.append(list);container.append(spacer)
 const selected=p.index*row
 let first=-1,last=-1
 function update(){
  // Compact windows can mount the panel hidden. Scroll only once it has a height.
  const height=container.clientHeight
  if(!height)return
  if(first<0)container.scrollTop=clamp(top,Math.max(0,selected+row-height),selected)
  const begin=Math.max(0,Math.floor(container.scrollTop/row)-8)
  const end=Math.min(total,Math.ceil((container.scrollTop+height)/row)+8)
  if(begin===first&&end===last)return
  first=begin;last=end
  list.style.top=(begin*row)+'px'
  list.innerHTML=Array.from({length:end-begin},(_,i)=>historyRow(p,begin+i)).join('')
 }
 container.onscroll=update
 update()
 return new ResizeObserver(update)
}
let historyObserver,viewportObserver
function renderLayers(){
 if(current.native)desktop.views.changed(current)
 historyObserver?.disconnect();historyObserver=null
 const p=current,l=selected(),history=pane==='history',scroll=$('.stack')?.scrollTop||0
 const windowed=history&&p.native&&p.history.length>120
 $('#layers').innerHTML=`<div class="tabs2"><button data-act="layers" class="${active(!history)}">${tr('图层')}</button><button data-act="history" class="${active(history)}">${tr('历史记录')}</button><i class="spacer"></i>
 ${history?btn('play:edits','play',p.native?tr('回放工程历史'):tr('回放本次编辑'),'square',15):btn('add','plus',tr('新建图层'),'square',17)}</div>`+
 (history?`<div class="stack">${windowed?'':p.history.map((_,i)=>historyRow(p,i)).join('')}</div><div class="panelFoot">${p.native?`<button class="allVersions" data-act="versions">${tr('全部版本 ·')}`+(p.versionCount||p.history.length)+'</button>'+(p.lastAgentChange?btn('compareAgent','history',tr('比较本轮改稿前后')):''):`<small>${tr('仅本次编辑 ·')}`+p.history.length+`${tr('步')}</small>`}${btn('undo','undo',tr('撤销'))+btn('redo','redo',tr('重做'))}</div>`:
 `<div class="layerHead"><select aria-label="${tr('混合模式')}" id="mode" ${l.locked?'disabled':''}>${Object.entries(l.group&&p.native?{pass_through:tr('穿透'),...blend}:blend).map(([k,name])=>`<option value="${k}" ${k===l.mode?'selected':''}>${name}</option>`).join('')}</select>
 <label>${tr('不透明度')}<input id="opacity" type="number" value="${l.alpha}" min="0" max="100" ${l.locked?'disabled':''}>%</label></div>
 <div class="stack">${p.layers.slice().reverse().map(a=>`<div class="layer ${a.id===p.sel?'selected':''} ${a.visible?'':'dim'}" data-layer="${a.id}" draggable="true">${btn('eye:'+a.id,a.visible?'eye':'off',a.visible?tr('隐藏图层'):tr('显示图层'),'square',16)}
 <canvas class="checker" width="82" height="60"></canvas><span class="cut" title="${tr('双击重命名 · 拖动排序')}">${p.native?desktop.layerTitle(a):esc(a.name)}</span>${a.locked?btn('lock:'+a.id,'lock',tr('解锁'),'square',14):''}</div>`).join('')}</div>
 <div class="panelFoot"><small>${tr('{0} 个图层',p.layers.length)}</small>${btn('lock:'+l.id,l.locked?'lock':'unlock',l.locked?tr('解锁'):tr('锁定图层'),'square',16)}${btn('duplicate','copy',tr('复制图层'),'square',16)}${btn('add','plus',tr('新建图层'),'square',18)}${btn('delete','trash',tr('删除图层'),'square',16)}</div>`)
 $$('.layer').forEach(el=>{
  const a=p.layers.find(m=>m.id===+el.dataset.layer)
  drawThumb(el.querySelector('canvas'),a,p)
  el.ondragstart=e=>{e.dataTransfer.setData('text/impasto',a.id);e.dataTransfer.effectAllowed='move'}
  el.ondragover=e=>{if(e.dataTransfer.types.includes('text/impasto')){e.preventDefault();el.classList.add('over')}}
  el.ondragleave=()=>el.classList.remove('over')
  el.ondrop=e=>{
   el.classList.remove('over')
   // Pen updates refresh layer data without rebuilding these DOM rows.
   const source=+e.dataTransfer.getData('text/impasto')
   const j=p.layers.findIndex(y=>y.id===source),k=p.layers.findIndex(y=>y.id===a.id)
   if(j<0||k<0||j===k)return
   if(p.native)return desktop.reorder(p,p.layers[j],p.layers[k])
   p.layers.splice(k,0,...p.layers.splice(j,1));change(tr('调整图层顺序'))
  }
 })
 if(windowed){
  historyObserver=scrollHistory(p,$('.stack'),scroll)
  historyObserver.observe($('.stack'))
 }else{
  $('.stack').scrollTop=scroll
  if(history)$('.historyrow.selected')?.scrollIntoView({block:'nearest'})
 }
 if(topPane==='props')renderColors()
}
function addLayer(l){current.layers.push(l);current.sel=l.id;pane='layers'}
function rgbaHex(arr){return '#'+[...arr].slice(0,3).map(x=>Math.round(x).toString(16).padStart(2,'0')).join('')}
let hue=13,sat=.7,val=.92
function setFG(hex){
 const [r,g,b]=hex.slice(1).match(/../g).map(n=>parseInt(n,16)/255)
 const max=Math.max(r,g,b),d=max-Math.min(r,g,b)
 if(d)hue=((max===r?(g-b)/d:max===g?(b-r)/d+2:(r-g)/d+4)*60+360)%360
 sat=max?d/max:0;val=max;fg=hex;drawColors()
}
function drawColors(){
 if($('#sv')){
  $('#sv').style.setProperty('--hue','hsl('+hue+' 100% 50%)')
  $('#pin').style.left=sat*100+'%';$('#pin').style.top=(1-val)*100+'%';$('#huePin').style.left=hue/3.6+'%'
  $('#hex').value=fg.toUpperCase();$('#squareColor').style.setProperty('--swatch',fg)
 }
 $('.chips [data-act=fg]')?.style.setProperty('--swatch',fg)
 $('.chips .back')?.style.setProperty('--swatch',bg)
}
function renderColors(){
 const p=current,l=p.layers&&selected(),color=p.live||topPane==='color'
 const palettes=!p.live&&desktop?.plugins?.hasPalettes?`<button data-act="pluginColors" aria-haspopup="true">${tr('色板')}</button>`:''
 $('#colors').innerHTML=`<div class="tabs2"><button class="${active(color)}" data-act="color">${tr('颜色')}</button>${palettes}<button class="${active(!color)}" data-act="props">${tr('属性')}</button><i class="spacer"></i>${btn(color?'tool:pick':'rename',color?'pick':'edit',color?tr('吸管'):tr('重命名工程'),'square',16)}</div>`+
 (color?`<div class="colorContent"><div id="sv"><i id="pin"></i></div><div id="hue"><i id="huePin"></i></div><div class="hueRow"><button id="squareColor" data-act="fg" class="swatch" title="${tr('前景色')}"></button><input aria-label="${tr('颜色十六进制')}" id="hex" maxlength="7"><i class="spacer"></i>${['#efead8','#d16a43','#506f76','#242e3d'].map(v=>`<button class="swatch" title="${v}" data-act="swatch:${v}" style="--swatch:${v}"></button>`).join('')}</div></div>`:
 `<div class="props"><div class="row">${tr('画布')}<span>${p.w} × ${p.h} px</span></div><div class="row muted">${tr('当前图层')}<span class="cut">${esc(l.name)}</span></div>
 ${p.native?desktop.properties(l):`<div class="row">${input('lx','X',l.x,'number')+input('ly','Y',l.y,'number')}</div>`}<button class="chip" data-act="renameLayer">${tr('图层命名')}</button></div>`)
 if(p.native)desktop.plugins.properties(p,color?null:$('#colors .props'))
 if(!color)return
 setFG(fg)
 for(const id of ['hue','sv']){
  const el=$('#'+id)
  el.onpointerdown=e=>{el.setPointerCapture(e.pointerId);choose(e)}
  el.onpointermove=e=>{if(el.hasPointerCapture(e.pointerId))choose(e)}
  function choose(e){
   const r=el.getBoundingClientRect(),x=clamp((e.clientX-r.left)/r.width,0,1)
   if(id==='hue')hue=x*360
   else{sat=x;val=1-clamp((e.clientY-r.top)/r.height,0,1)}
   fg=rgbaHex([5,3,1].map(n=>{let k=(n+hue/60)%6;return val*(1-sat*Math.max(0,Math.min(k,4-k,1)))*255}))
   drawColors()
  }
 }
}


function editable(l){if(l.locked||!l.visible){toast(l.locked?tr('图层已锁定'):tr('请先显示这个图层'));return false}return true}
function bindViewport(){
 watchStage($('#viewport'))
 const v=$('#viewport'),p=current,c=$('#cursor')
 let hover
 const drawing=()=>tool==='pen'||tool==='eraser'
 function mode(){
  if(gesture)return gesture.t
  if(space)return 'hand'
  if(altHeld&&drawing())return 'pick'
  if(p.panel&&!p.collectPath&&tool!=='pick'&&tool!=='zoom')return 'hand'
  return tool
 }
 function point(e){
  hover=[e.clientX-v.bounds.left,e.clientY-v.bounds.top]
  return [(hover[0]-p.left)/p.zoom,(hover[1]-p.top)/p.zoom]
 }
 // Keep the brush outline at the last pointer location on a size, tool or view change.
 v.updateCursor=()=>{
  const t=mode(),[x,y]=hover||[-1,-1],u=(x-p.left)/p.zoom,w=(y-p.top)/p.zoom
  const inside=hover&&u>=0&&w>=0&&u<p.w&&w<p.h
  const xy=$('#xy'),text=inside?Math.floor(u)+' , '+Math.floor(w)+' px':''
  if(xy&&xy.textContent!==text)xy.textContent=text
  const sample=t==='pick',size=sample?21:brush*p.zoom
  const hidden=!inside||!(sample||t==='pen'||t==='eraser')
  if(c.hidden!==hidden)c.hidden=hidden
  const style=t==='hand'?(gesture?'grabbing':'grab'):t==='move'?'move':t==='zoom'?(altHeld?'zoom-out':'zoom-in'):
   !c.hidden&&size>=5?'none':'crosshair'
  if(v.style.cursor!==style)v.style.cursor=style
  if(c.hidden)return
  c.classList.toggle('sampling',sample)
  if(c.style.width!==size+'px')c.style.width=c.style.height=size+'px'
  c.style.transform=`translate(${x}px,${y}px) translate(${sample?'-3px,-18px':'-50%,-50%'})`
 }
 v.onpointerenter=e=>{
  if(!gesture||gesture.id===e.pointerId){v.bounds=v.getBoundingClientRect();point(e);v.updateCursor()}
 }
 v.onwheel=e=>{
  e.preventDefault()
  if(gesture)return
  const r=v.bounds;point(e)
  const delta=e.deltaY*(e.deltaMode===1?16:e.deltaMode===2?r.height:1)
  zoom(p.zoom*Math.exp(-delta*.0015),hover[0]-r.width/2,hover[1]-r.height/2)
 }
 v.oncontextmenu=e=>{
  if(!desktop||gesture||!drawing()||p.panel)return
  e.preventDefault()
  hover=null;v.updateCursor()
  const r={left:e.clientX,top:e.clientY,bottom:e.clientY}
  desktop.brushPicker({getBoundingClientRect:()=>r},p)
 }
 v.onpointerdown=e=>{
  if(e.button>1||gesture)return
  v.focus({preventScroll:true});v.bounds=v.getBoundingClientRect()
  altHeld=e.altKey
  const l=selected(),[x,y]=point(e),t=e.button===1||p.running||p.preparing||p.writer||p.checking?'hand':mode()
  v.updateCursor()
  if(t==='zoom'){zoom(p.zoom*(e.altKey ? .8 : 1.25),hover[0]-v.bounds.width/2,hover[1]-v.bounds.height/2);return}
  if(t!=='hand'&&(x<0||x>=p.w||y<0||y>=p.h))return
  if(t==='pick'){
   const px=sampleArt($('#art'),x,y)
   if(px[3])setFG(rgbaHex(px));else toast(tr('此处透明'))
   return
  }
  if(t==='text'){
   modal(tr('添加文字'),input('words',tr('内容'),'','text','autofocus maxlength="180"')+`<p>${tr('单独放到新图层，文字按当前字号栅格化。')}</p>`,ok('placeText',tr('放置文字')))
   dialog.dataset.at=JSON.stringify([x,y]);return
  }
  if(['pen','eraser','move'].includes(t)&&!p.nextLayer?.blank&&!editable(l))return
  v.setPointerCapture(e.pointerId)
  if(p.native&&['move','pen','eraser'].includes(t)){
   desktop.begin(e,p,l,t,x,y)
   return
  }
  gesture={t,id:e.pointerId,x,y,l,x0:l.x,y0:l.y,dx:p.dx,dy:p.dy,startX:e.clientX,startY:e.clientY,rect:p.rect,fit:p.fit}
  if(t==='hand')v.updateCursor()
  if(['select','crop'].includes(t)){p.rect=null;positionSelection(p)}
  if(t==='pen'||t==='eraser'){
   const source=l.c,b=surface(p.w,p.h),ctx=b.getContext('2d')
   gesture.source=source;gesture.ink=b;l.c=surface(p.w,p.h,source)
   ctx.lineCap='round';ctx.lineJoin='round';ctx.strokeStyle=fg;ctx.lineWidth=brush
   gesture.lastX=x;gesture.lastY=y;stroke(x+.01,y)
  }
 }
 function stroke(x,y){
  const {l,ink,source,t}=gesture,b=ink.getContext('2d')
  brushSegment(b,tip,brush,fg,gesture.lastX-l.x,gesture.lastY-l.y,x-l.x,y-l.y)
  gesture.lastX=x;gesture.lastY=y
  const ctx=l.c.getContext('2d')
  ctx.save();ctx.clearRect(0,0,p.w,p.h);ctx.drawImage(source,0,0)
  if(p.rect){ctx.beginPath();ctx.rect(p.rect[0]-l.x,p.rect[1]-l.y,p.rect[2],p.rect[3]);ctx.clip()}
  ctx.globalAlpha=alpha/100
  if(t==='eraser')ctx.globalCompositeOperation='destination-out'
  ctx.drawImage(ink,0,0);ctx.restore();paint()
 }
 v.onpointerleave=e=>{
  if(gesture&&gesture.id!==e.pointerId)return
  hover=null;v.updateCursor()
 }
 v.onpointermove=e=>{
  const g=gesture
  if(g&&g.id!==e.pointerId)return
  const [x,y]=point(e)
  if(g?.t==='hand'){
   p.fit=false;p.dx=g.dx+e.clientX-g.startX;p.dy=g.dy+e.clientY-g.startY
   positionArt(p,v);return
  }
  v.updateCursor()
  if(!g)return
  if(g.native)return desktop.move(e,g,x,y)
  if(g.t==='move'){g.l.x=g.x0+Math.round(x-g.x);g.l.y=g.y0+Math.round(y-g.y);paint()}
  else if(['select','crop'].includes(g.t)){
   const x0=Math.round(g.x),y0=Math.round(g.y)
   const x1=clamp(Math.round(x),0,p.w),y1=clamp(Math.round(y),0,p.h)
   p.rect=[Math.min(x0,x1),Math.min(y0,y1),Math.abs(x1-x0),Math.abs(y1-y0)]
   positionSelection(p)
  }else if(x!==g.lastX||y!==g.lastY)stroke(x,y)
 }
 v.onpointerup=e=>{
  if(!gesture||gesture.id!==e.pointerId)return
  // A fast flick can reach the last point without an intervening move event.
  v.onpointermove(e)
  if(gesture.native){desktop.finish(gesture);v.updateCursor();return}
  const {t}=gesture;gesture=null
  if(['move','pen','eraser'].includes(t)){record(toolList[t][0]);renderHead();refresh()}
  else if(['select','crop'].includes(t)){if(!p.rect?.[2]||!p.rect?.[3])p.rect=null;renderOptions();positionSelection(p)}
  v.updateCursor()
 }
 v.cancelGesture=e=>{
  const g=gesture
  if(!g||(e&&g.id!==e.pointerId))return
  gesture=null
  if(v.hasPointerCapture(g.id))v.releasePointerCapture(g.id)
  if(g.native||g.source){
   if(g.source)g.l.c=g.source
   paint()
  }else if(g.t==='move'){
   g.l.x=g.x0;g.l.y=g.y0;paint()
  }else if(g.t==='hand'){
   Object.assign(p,{fit:g.fit,dx:g.dx,dy:g.dy});layout()
  }else{p.rect=g.rect;positionSelection(p)}
  v.updateCursor()
 }
 v.onpointercancel=v.onlostpointercapture=v.cancelGesture
}
function cut(){
 const p=current
 if(!p.rect)return
 const [x,y,w,h]=p.rect
 p.layers=p.layers.map(l=>{const c=surface(w,h);c.getContext('2d').drawImage(l.c,l.x-x,l.y-y);return {...l,c,x:0,y:0}})
 p.w=w;p.h=h;p.fit=true;tool='move';change(tr('裁剪画布'))
}
function effect(kind){
 const p=current
 if(kind==='gray'){
  const l=selected()
  if(!editable(l))return
  const c=surface(p.w,p.h),ctx=c.getContext('2d')
  ctx.filter='grayscale(1)';ctx.drawImage(l.c,0,0);l.c=c;change(tr('当前图层去色'))
 }else{
  for(const l of p.layers){
   const c=surface(p.w,p.h),ctx=c.getContext('2d')
   ctx.setTransform(-1,0,0,1,p.w,0);ctx.drawImage(l.c,0,0);l.c=c;l.x=-l.x
  }
  change(tr('水平翻转画布'))
 }
}

// Desktop stores secrets in the Windows account. Standalone HTML keeps metadata only.
async function apiRequest(op,data={}){
 if(desktop)return desktop.send('connections',null,{op,...data})
 const rows=JSON.parse(read('apiProfiles','[]'))
 const i=rows.findIndex(x=>x.id===data.id)
 if(data.id&&i<0)throw Error(tr('配置已变更，请重新打开设置。'))
 if(op==='save'){
  const {name,url,model}=data
  if(rows.some(x=>x.id!==data.id&&x.name.toLowerCase()===name.toLowerCase()))throw Error(tr('此名称已使用，请换一个名称。'))
  const row={id:data.id||crypto.randomUUID(),name,url,model,hasKey:false}
  if(i<0)rows.push(row);else rows[i]=row
 }
 if(op==='default'&&i>=0)rows.unshift(...rows.splice(i,1))
 if(op==='delete'&&i>=0)rows.splice(i,1)
 if(op!=='list')localStorage.setItem('photomind.ui.apiProfiles',JSON.stringify(rows))
 return rows
}
async function renderConnections(){
 const host=$('#apiList')
 try{
  const rows=await apiRequest('list')
  if(!host.isConnected)return
  const legacy=read('url')||read('model')
  host.innerHTML=rows.map((r,i)=>`<div class="prefrow visual apiItem">
   <div><div class="row"><strong class="cut">${esc(r.name)}</strong>${i?'':`<small class="apiBadge">${tr('默认')}</small>`}</div>
   <small class="cut">${esc(r.model)} · ${esc(r.url)}</small></div>
   <div class="row">${i?`<button class="chip" data-use>${tr('设为默认')}</button>`:''}
   <button data-edit>${tr('编辑')}</button><button class="square" title="${tr('删除')}" aria-label="${tr('删除配置')}" data-delete>${icon('trash',16)}</button></div>
  </div>`).join('')||`<div class="apiEmpty">${tr('暂无配置')}</div>`
  if(legacy)host.insertAdjacentHTML('beforeend',`<button class="chip" id="importDraft">${tr('继续填写旧版草稿')}</button>`)
  if(legacy)$('#importDraft').onclick=()=>editConnection({url:read('url'),model:read('model'),legacy:true})
  $$('.apiItem').forEach((el,i)=>{
   const r=rows[i]
   el.querySelector('[data-edit]').onclick=()=>editConnection(r)
   const use=el.querySelector('[data-use]')
   if(use)use.onclick=async()=>{
    try{await apiRequest('default',{id:r.id});await renderConnections()}catch(e){toast(e.message)}
   }
   el.querySelector('[data-delete]').onclick=()=>{
    modal(tr('删除配置'),`<p>${tr('删除「{0}」和保存在本机的密钥？此操作无法撤销。',esc(r.name))}</p>`,ok('confirmApi',tr('删除')))
    $('[data-act=confirmApi]').onclick=async()=>{
     try{await apiRequest('delete',{id:r.id});dialog.close();await renderConnections()}catch(e){toast(e.message)}
    }
   }
  })
 }catch(e){host.textContent=e.message}
}
function editConnection(r={}){
 modal(r.id?tr('编辑 API 配置'):tr('添加 API 配置'),
  input('apiName',tr('配置名称'),r.name||'','text',`autofocus maxlength="64" placeholder="${tr('工作室')}"`)+
  input('apiUrl',tr('基础地址'),r.url||'','url','placeholder="https://api.openai.com/v1" autocomplete="off"')+
  (desktop?input('apiKey',tr('API 密钥'),'','password',`autocomplete="new-password" placeholder="${r.hasKey?tr('留空保留原密钥'):tr('本地服务可留空')}"`)+
   (r.hasKey?`<label class="row clearKey"><input type="checkbox" id="clearKey">${tr('清除密钥')}</label>`:''):'')+
  '<div class="apiModel">'+input('apiModel',tr('模型 ID'),r.model||'','text',`maxlength="256" placeholder="${tr('输入模型 ID')}"`)+
  (desktop?`<button type="button" class="chip" id="getModels" title="${tr('向此地址发送密钥以获取模型列表')}">${tr('获取模型')}</button>`:'')+'</div>'+
  `<select id="modelChoices" aria-label="${tr('可用模型')}" hidden></select><p id="apiMessage" role="status"></p>`,
  ok('storeApi',tr('保存')))
 const form=$('#apiName'),key=$('#apiKey'),clear=$('#clearKey'),message=$('#apiMessage')
 const picker=$('#modelChoices'),model=$('#apiModel'),fetch=$('#getModels'),submit=$('[data-act=storeApi]')
 const hint=desktop?'':tr('密钥仅在桌面版可用。')
 message.textContent=hint
 function reset(){
  picker.hidden=true
  message.textContent=hint
  if(clear){key.disabled=clear.checked;if(clear.checked)key.value=''}
 }
 if(clear)clear.onchange=reset
 if(key)key.oninput=reset
 $('#apiUrl').oninput=reset
 onModalEnd(()=>{if(key)key.value=''})
 picker.onchange=()=>{if(picker.value)model.value=picker.value}
 async function perform(list){
  const raw=$('#apiUrl').value.trim().replace(/\/+$/,'')
  let parsed
  try{parsed=new URL(raw)}catch{}
  if(!parsed||parsed.username||parsed.password||parsed.search||parsed.hash||
   !(parsed.protocol==='https:'||parsed.protocol==='http:'&&['localhost','127.0.0.1','[::1]'].includes(parsed.hostname))){
   message.textContent=tr('请输入 HTTPS 基础地址或本机 HTTP 地址，不含凭据、查询参数或片段。');return
  }
  const data={id:r.id||'',name:form.value.trim(),url:raw,model:model.value.trim(),key:key?.value.trim()||''}
  if(!list&&(!data.name||!data.model)){message.textContent=tr('请填写配置名称和模型 ID。');return}
  if(r.hasKey&&!data.key&&!clear.checked){
   if(data.url!==r.url){message.textContent=tr('地址已更改，请重新输入密钥或移除旧密钥。');return}
   data.keyMode='keep'
  }
  const controls=Array.from(dialog.querySelectorAll('input:not(:disabled),select,#getModels,[data-act=storeApi]'))
  controls.forEach(n=>n.disabled=true)
  message.textContent=list?tr('正在获取模型…'):tr('正在保存…')
  try{
   const result=await apiRequest(list?'models':'save',data)
   if(!list){
    if(r.legacy){save('url','');save('model','')}
    if(form.isConnected&&dialog.open)dialog.close()
    if($('#apiList'))await renderConnections()
    return
   }
   if(!form.isConnected||!dialog.open)return
   picker.replaceChildren(new Option(tr('选择模型（{0}）',result.length),''),...result.map(s=>new Option(s,s)))
   picker.hidden=false
   if(result.includes(model.value))picker.value=model.value
   else if(result.length===1)picker.value=model.value=result[0]
   message.textContent=''
  }catch(e){message.textContent=e.message}
  finally{controls.forEach(n=>n.disabled=false)}
 }
 submit.onclick=()=>perform(false)
 if(fetch)fetch.onclick=()=>perform(true)
}

const settingGroups=[
 [tr.context('settings','应用'),{appearance:['sun',tr('外观')],...(desktop?{workspace:['layers',tr('工作区')],locations:['folder',tr('保存与导出')]}:{}),help:['command',tr('快捷键')]}],
 ['Agent',{agents:['link',tr('Agent 连接')],api:['api',tr('API 配置')],brief:['file',tr('工程约定')]}],
 ...(desktop?[[tr('扩展与更新'),{plugins:['plugin',tr('插件')],updates:['box',tr('软件更新')]}]]:[])
]
const pages=Object.assign({},...settingGroups.map(([,entries])=>entries))
function settingsPage(){
 desktop?.plugins.leaveSettings()
 const p=current,tab=p.section
 const navScroll=$('.settingList')?.scrollTop||0
 const nav=settingGroups.map(([group,entries],i)=>
  `<div class="settingGroup" role="group" aria-labelledby="settingGroup${i}">
  <h3 id="settingGroup${i}">${group}</h3>${Object.entries(entries).map(([k,[sym,title]])=>
   `<button class="${active(k===tab)}" ${k===tab?'aria-current="page"':''} data-act="section:${k}">${icon(sym)}${title}</button>`).join('')}</div>`).join('')
 const modes=Object.entries(themes).map(([k,title])=>`<button data-act="theme:${k}" class="themeCard ${active(appearance===k)}" aria-pressed="${appearance===k}">
 <span class="mock ${k}"><i></i><b></b><em></em></span>
 <span>${title}${appearance===k?icon('check',16):''}</span></button>`).join('')
 let content=''
 if(tab==='appearance'){
  content=`${visualSettings(modes)}
   <h3>${tr('编辑器')}</h3><label class="prefrow">${tr('显示画布指令栏')}<input type="checkbox" id="prefBar" ${!hideBar?'checked':''}></label>
   <label class="prefrow">${tr('显示属性与图层')}<input type="checkbox" id="prefSide" ${showSide?'checked':''}></label>
   <div class="uiReset"><button id="panelReset">${tr('恢复默认')}</button></div>`
 }else if(tab==='agents'){
  const project=tabs.find(x=>x.id===p.returnTo)
  const client=provider==='Codex'?'codex':'json'
  const config=desktop?desktop.configText(project,client):JSON.stringify({mcpServers:{photomind:{command:'impasto',args:['mcp','--root','.']}}},null,2)
  const cli=desktop?desktop.cliBrief(project):'impasto --help'
  const automatic=desktop?.canLaunch(provider)
  const hint=automatic?(method==='cli'&&provider==='Codex'?tr('可在画布内创作'):tr('可直接打开')):
   provider?tr('在 {0} 中选择模型',provider):''
  content=`<div class="prefrow visual"><div>${tr('首选 Agent')}${hint?'<small>'+esc(hint)+'</small>':''}</div>
   <select id="prefAgent" aria-label="${tr('首选 Agent')}"><option value="">${tr('不指定')}</option>${agents.map(name=>`<option ${provider===name?'selected':''}>${name}</option>`).join('')}</select></div>
   ${automatic?`<div class="prefrow visual"><div>${tr('模型')}</div>${modelButton(provider)}</div>`:''}
   <div class="prefrow visual"><div>${tr('接入方式')}</div>
   <select id="prefMethod" aria-label="${tr('接入方式')}"><option value="cli">CLI</option><option value="mcp" ${method==='mcp'?'selected':''}>MCP</option></select></div>
   <div class="configTitle row"><h3>${method==='cli'?'PowerShell':desktop&&client==='codex'?'TOML':'JSON'}</h3>
    <i class="spacer"></i><button class="chip" data-act="copyConfig">${icon('copy',15)}${tr('复制')}</button></div>
   <textarea id="config" class="field" readonly aria-label="${tr('接入说明')}">${esc(method==='cli'?cli:config)}</textarea>
   <div class="uiReset"><button id="connectionReset" title="${tr('重置首选 Agent 和接入方式，保留模型及 API 配置')}">${tr('恢复默认')}</button></div>`
 }else if(tab==='api'){
  content='<section id="apiList"></section>'
 }else if(tab==='workspace'){
  content='<section id="workspacePane"></section>'
 }else if(tab==='locations'){
  content=`<section id="locationPane" aria-label="${tr('默认文件夹')}"></section>`
 }else if(tab==='plugins'){
  content=`<section id="pluginPane" aria-label="${tr('插件')}"></section>`
 }else if(tab==='updates'){
  content='<section id="updatePane"></section>'
 }else if(tab==='brief'){
  content=`<textarea class="field" id="guide" aria-label="${tr('工程约定')}" maxlength="5000">${esc(p.guide)}</textarea>
    <div class="row"><button data-act="defaultGuide">${tr('恢复默认')}</button><i class="spacer"></i>
    <button data-act="copyGuide">${icon('copy',15)}${tr('复制')}</button>${ok('saveGuide',tr('保存'))}</div>`
 }else{
  content='<div id="keysPane">'+(desktop?'':keymap.reference())+'</div>'
 }
 const heading=`<div class="prefTitle row"><h2>${pages[tab][1]}</h2>
  ${tab==='api'?'<button class="primary" id="addApi">'+icon('plus',15)+`${tr('添加配置')}</button>`:''}</div>`
 page.className='preferences'
 page.innerHTML=`<div class="prefLayout"><nav aria-label="${tr('设置')}">
 <button class="return" data-act="close:${p.id}">${icon('back')}${tr('返回应用')}</button>
 <label class="settingFind">${icon('search',17)}<input id="findSetting" type="search" placeholder="${tr('搜索设置')}" aria-label="${tr('搜索设置')}"></label>
 <div class="settingList">${nav}<p id="noSetting" role="status" hidden>${tr('没有匹配的设置')}</p></div></nav>
 <section class="prefBody"><div class="prefContent">${tab==='plugins'?'':heading}${content}</div></section></div>`
 const search=$('#findSetting')
 const settingList=$('.settingList')
 settingList.scrollTop=navScroll
 const currentItem=settingList.querySelector('[aria-current]')
 if(currentItem){
  const group=currentItem.closest('.settingGroup')
  const target=group.offsetHeight<=settingList.clientHeight-24?group:currentItem
  target.scrollIntoView({block:'nearest'})
 }
 const words={workspace:tr('启动 恢复 窗口 标签页 重新打开 缓存 清理 诊断 日志 反馈 版本 空间 存储 预览 cache logs tabs startup feedback'),appearance:'Language 语言 言語 한국어 언어 '+tr('显示语言')+' '+tr('主题 模式 颜色 字体 强调色 背景 前景 深色 浅色 图层 实时绘画 观看 笔触 自然绘制 跟随原速 快速预览'),locations:tr('作品文件夹 工程目录 默认位置 默认路径 存储位置 新建工程 导出路径 图片 视频 交付 PNG PSD MP4 folder location'),api:tr('模型 密钥 服务 地址 OpenAI'),agents:tr('CLI 命令行 MCP 客户端')+' '+agents.join(' '),brief:tr('创建 交接 说明'),help:tr('键盘 快捷操作'),plugins:tr('人机协作 下载 扩展 安装 停用 移除 更新 插件 交接'),updates:tr('关于 版本 检查 更新 安装 下载')}
 search.oninput=()=>{
  const parts=search.value.trim().toLowerCase().split(/\s+/)
  for(const group of settingList.querySelectorAll('.settingGroup')){
   const label=group.querySelector('h3').textContent
   for(const b of group.querySelectorAll('button')){
    const text=(label+' '+b.textContent+' '+words[b.dataset.act.split(':')[1]]).toLowerCase()
    b.hidden=parts.some(word=>!text.includes(word))
   }
   group.hidden=!group.querySelector('button:not([hidden])')
  }
  $('#noSetting').hidden=!!settingList.querySelector('button:not([hidden])')
  settingList.scrollTop=0
 }
 search.onkeydown=e=>{
  if(e.key==='Enter')$('.prefLayout nav [data-act^="section:"]:not([hidden])')?.click()
  if(e.key==='Escape'&&search.value){e.stopPropagation();search.value='';search.oninput()}
 }
 if(tab==='agents'){
  $('#prefAgent').onchange=e=>chooseProvider(e.target.value)
  $('#connectionReset').onclick=()=>{method='cli';save('method',method);chooseProvider('')}
  $('#prefMethod').onchange=e=>{method=e.target.value;save('method',method);settingsPage()}
 }
 if(tab==='api'){
  $('#addApi').onclick=()=>editConnection()
  renderConnections()
 }
 if(tab==='brief')$('#guide').oninput=()=>{p.guide=$('#guide').value}
 if(tab==='workspace')desktop.workspace.preferences()
 if(tab==='updates')desktop.updates.open()
 if(tab==='plugins')desktop.plugins.open()
 if(tab==='help')desktop?.plugins.editShortcuts()
 if(tab==='locations')desktop.locationSettings(tabs.find(t=>t.id===p.returnTo))
 if(tab==='appearance')bindVisualSettings()

}
function connection(section='appearance'){
 dialog.close()
 let p=tabs.find(t=>t.kind==='settings')
 if(!p){
  p={id:++seq,name:tr('设置'),kind:'settings',guide:read('guide',baseGuide)}
  tabs.push(p)
 }
 if(current!==p)p.returnTo=current.id
 p.section=section;activate(p)
}
function setTheme(name){
 appearance=name;save('appearance',name);applyTheme();renderHead()
 if(current.kind==='settings')settingsPage()
}
const clientKey=name=>({'Codex':'codex','Claude Code':'claude','Google Antigravity':'agy'})[name]
const effectiveAgent=()=>provider||((method==='cli'&&desktop?.canLaunch('Codex'))?'Codex':'')
const validModel=id=>typeof id==='string'&&/^[a-z0-9][a-z0-9._:+/-]{0,127}$/i.test(id)
function agentModel(name){
 const id=read('model.'+name)
 return clientKey(name)&&validModel(id)?id:''
}
function catalog(name){
 if(name==='Claude Code')return ['sonnet','opus','haiku'].map(id=>({id,label:id[0].toUpperCase()+id.slice(1)}))
 try{
  const list=JSON.parse(read('models.'+name,'[]'))
  return list.filter(m=>validModel(m?.id)&&typeof m.label==='string').slice(0,128)
 }catch{return []}
}
function modelLabel(name,id=agentModel(name)){
 return id?catalog(name).find(m=>m.id===id)?.label||id:tr('默认模型')
}
function modelButton(name,p={}){
 if(!name||!desktop?.canLaunch(name))return ''
 const label=modelLabel(name,p.running?p.runModel:agentModel(name))
 if(p.running)return `<span class="modelPick cut" title="${esc(label)}">${esc(label)}</span>`
 const title=tr('选择模型 ·')+' '+label
 return `<button class="modelPick" title="${esc(title)}" aria-label="${esc(title)}" data-act="modelMenu"><span class="cut">${esc(label)}</span>${icon('down',12)}</button>`
}
function agentControls(p){
 const name=p.running?'Codex':effectiveAgent()
 return `<div class="agentChoice"><button data-act="provider" title="${esc(name||tr('选择 Agent'))}" ${p.running?'disabled':''}>${icon('box',15)}<span class="cut">${esc(name||tr('选择 Agent'))}</span>${icon('down',12)}</button>${modelButton(name,p)}</div>`
}
function syncAgentControls(p=current){
 if(p!==current)return
 const el=$('.agentChoice')
 if(el)el.outerHTML=agentControls(p)
}
function setModel(name,id){
 save('model.'+name,id)
 if(current.kind==='settings')settingsPage()
 else syncAgentControls()
}
let modelQuery=''
function modelMenu(el){
 const name=effectiveAgent(),id=agentModel(name)
 if(!name||!desktop?.canLaunch(name))return
 const list=catalog(name)
 if(id&&!list.some(m=>m.id===id))list.unshift({id,label:id})
 const choices=[{id:'',label:tr('默认模型')},...list]
 const buttons=choices.map(({id:key,label},index)=>item('modelSet:'+index,'box',label,key===id?icon('check',14):'')).join('')
 const refresh=name==='Claude Code'?'':item('modelFetch','down',modelQuery===name?tr('正在查询…'):tr('从 {0} 获取模型',name))
 menu(el,'<div class="sectionTitle">'+esc(name)+'</div><div class="modelRows">'+buttons+'</div><hr>'+refresh+item('modelCustom','edit',tr('输入模型 ID…')))
 pop.querySelectorAll('.modelRows button').forEach((b,i)=>{b.dataset.model=choices[i].id;b.title=choices[i].id||tr('由客户端决定')})
}
async function fetchModels(){
 const name=effectiveAgent(),client=clientKey(name)
 if(modelQuery||!client)return
 modelQuery=name
 const button=$('[data-act=modelMenu]')
 if(button)modelMenu(button)
 try{
  const list=await desktop.send('modelList',null,{client})
  save('models.'+name,JSON.stringify(list))
  if(name!==effectiveAgent()||!pop.matches(':popover-open')||!$('.modelRows'))return
  modelQuery='';modelMenu($('[data-act=modelMenu]'))
 }catch(e){if($('.modelRows'))closeMenu();toast(e.message)}
 finally{modelQuery=''}
}
function chooseProvider(name){
 provider=name;save('provider',provider)
 if(current.kind==='settings'){settingsPage()}
 else if(isSession(current))home()
 else syncAgentControls()
 renderHead()
}
const localActions=[['新建图层','add'],['去色','gray'],['水平翻转','mirror'],['适应窗口','fit'],['撤销','undo'],['重做','redo'],['导出','export'],['导出 PNG','export'],['复制图层','duplicate']]
function shortcuts(){return [[tr('新建图层'),tr('新建图层')],[tr('当前图层去色'),tr('去色')],[tr('水平翻转画布'),tr('水平翻转')],[tr('适应窗口'),tr('适应窗口')],...(desktop?.plugins.commands()||[])]}
async function fillShortcut(p,value){
 const field=$('#cmd')
 if(!field)return
 const draft=field.value
 if(typeof value==='function'){
  try{value=await value()}catch(e){if(current===p)toast(e.message);return}
  if(p!==current||!field.isConnected||field.value!==draft)return
 }
 if(typeof value!=='string')return
 if(p.layers&&hideBar){hideBar=false;$('.agentbox').hidden=false;layout()}
 field.value=value;field.dispatchEvent(new Event('input'));field.focus()
}
function localCommand(text){
 const command=text.toLowerCase()
 return localActions.find(([key])=>key.toLowerCase()===command||tr(key).toLowerCase()===command)?.[1]
}

const brushNames=desktop?desktopTips:{round:tr('硬边圆笔'),soft:tr('柔边圆笔'),flat:tr('扁头笔'),pencil:tr('铅笔'),dry:tr('干刷'),fan:tr('排刷')}
const brushes=Object.keys(brushNames)
function brushSegment(ctx,preset,width,color,x,y,u,v){

 ctx.save()
 ctx.fillStyle=ctx.strokeStyle=color
 ctx.lineCap='round'
 function line(dx,dy,size){
  ctx.lineWidth=size
  ctx.beginPath();ctx.moveTo(x+dx,y+dy);ctx.lineTo(u+dx,v+dy);ctx.stroke()
 }
 if(preset==='round')line(0,0,width)
 if(preset==='soft'){
  for(let i=1;i<=12;i++){ctx.globalAlpha=.18*(1-i/14);line(0,0,width*i/10)}
 }
 if(preset==='flat'){
  const n=Math.ceil(Math.hypot(x-u,y-v)/Math.max(.4,width*.08))
  for(let i=0;i<=n;i++){
   ctx.beginPath();ctx.ellipse(x+(u-x)*i/n,y+(v-y)*i/n,width*.48,width*.14,-.9,0,Math.PI*2);ctx.fill()
  }
 }
 if(preset==='pencil'||preset==='dry'||preset==='fan'){
  const count=preset==='fan'?7:preset==='dry'?25:17
  const scale=preset==='pencil' ? .32:1
  for(let i=0;i<count;i++){
   const t=i/(count-1)-.5
   const seed=Math.sin((i+1)*673)
   ctx.globalAlpha=preset==='fan' ? .82:.13+Math.abs(Math.sin(i*112+x*.017+y*.011))*.61
   const jitter=preset==='fan'?0:Math.cos(i*5+x*.04)*.028
   line((t*.38+seed*.132)*width*scale,(t+jitter)*width*scale,Math.max(.45,width*scale*(1+seed*.4)/count*.87))
  }
 }
 ctx.restore()
}
function brushMenu(el){
 if(desktop)return desktop.brushPicker(el,current)
 const currentTip=tip
 menu(el,`<div class="brushMenu"><div class="row"><strong>${tr('画笔预设')}</strong><i class="spacer"></i><small>${brush} px</small></div>
 ${brushes.map((name,i)=>`<button data-act="brush:${i}" class="${active(currentTip===name)}" aria-pressed="${currentTip===name}"><span>${esc(brushNames[name])}</span><canvas width="304" height="74"></canvas>${currentTip===name?icon('check',15):''}</button>`).join('')}</div>`)
 $$('.brushMenu canvas').forEach((c,i)=>{
  const ctx=c.getContext('2d'),color=getComputedStyle(c).color
  const y=x=>37+15*Math.sin(x/43)
  for(let x=16;x<288;x+=4)brushSegment(ctx,brushes[i],3+25*Math.sin((x-16)/272*Math.PI),color,x,y(x),x+4,y(x+4))
 })
}
// Only consume a request that is entirely about the canvas. In particular,
// never strip a size, subject or palette from a longer painting brief.
function canvasRequest(text,fallback){
 const size=text.match(/(\d+)\s*[xX×*]\s*(\d+)/)
 const paper=text.match(/(?<![a-z0-9])(?:4k|qhd|a4|1080p)(?![a-z0-9])/i)
 const preset=paper?presets[paper[0].toLowerCase().replace('1080p','hd')]:fallback
 const name=text.match(/(?:叫作?|命名为?|名为)\s*[“「"]?([^”」"，,。；;\s]+)[”」"]?/)||
  text.match(/\b(?:called|named)\s+["“]([^"”]+)["”]/i)
 const setup=text.replace(name?.[0]||'','').replace(size?.[0]||'','').replace(paper?.[0]||'','')
  .replace(/[\s，,。！!]+/g,' ').trim()
 const compact=setup.replaceAll(' ','')
 const blank=/^(?:请)?(?:创建|新建|建立|打开)(?:一[个张幅]|空白|画布|画板|项目|工程|透明|黑色|白色|背景|像素|px|的)*$/i.test(compact)||
  /^(?:(?:please )?create (?:a )?)?(?:new |blank |transparent |black |white |px )*(?:canvas|project)(?: with (?:a )?(?:transparent|black|white) background)?(?: px)?\.?$/i.test(setup)||
  /^(?:新規|新しい)(?:白|黒|透明)?(?:キャンバス|プロジェクト)(?:を作成)?(?:px)?$/.test(compact)||
  /^새(?:로운)?(?:흰색|검은색|투명)?(?:캔버스|프로젝트)(?:만들기|생성)?(?:px)?$/.test(compact)
 const color=text.match(/(透明|黑色|白色)(?:的)?(?:画布|背景|底色)|(?:背景|底色)(?:为|是|用)?(透明|黑色|白色)/)
 const background=color?.[1]||color?.[2]||(blank&&/transparent|透明|투명/i.test(setup)?'透明':
  blank&&/black|黒|검은색/i.test(setup)?'黑色':'白色')
 return [name?.[1]||tr('未命名工程'),...(size?[+size[1],+size[2]]:preset.slice(1)),background,blank?'':text]
}
function submit(){
 const p=current,text=(p.layers?p.cmd:p.draft).trim()
 if(!text){if(!p.layers)$('#prompt').focus();else $('#cmd').focus();return}
 if(!p.layers){
  if(localCommand(text)){
   toast(tr('请先打开工程，再在画布下方输入编辑指令'))
   return
  }
  const i=samples.findIndex(s=>text.includes(s.title))
  if(i>=0&&/^(?:请)?(?:打开|查看)/.test(text)){
   const rest=text.split(samples[i].title).slice(1).join('').replace(/[\s」”》"，,。！!]/g,'')
   return openSample(i,rest?text:'')
  }
  create(...canvasRequest(text,canvasSize(p)))
 }else{
  if(p.running)return desktop.creation.steer(p)
  const kind=localCommand(text)
  if(kind){p.cmd='';$('#cmd').value='';run(kind);return}
  if(p.native){desktop.creation.offer(p);return}
  modal(tr('指令草稿'),`<p>${tr('没有连接外部 Agent。可以复制指令交给你的 Agent，或选一条本地快捷操作。')}</p><textarea id="copyText" class="field" readonly>${esc(text)}</textarea>`,`<button data-act="agents">${tr('连接设置')}</button>`+ok('copyText',tr('复制指令')))
 }
}


function download(blob,name){
 const a=document.createElement('a')
 a.href=URL.createObjectURL(blob);a.download=name;a.click()
 setTimeout(()=>URL.revokeObjectURL(a.href),30000)
}
function asPNG(c){if(c instanceof HTMLCanvasElement)return c.toDataURL();return c.src}
function exportFile(type){
 const p=current
 if(type==='draft'){
  const data={format:'photomind-1',w:p.w,h:p.h,name:p.name,layers:p.layers.map(l=>({...l,c:asPNG(l.c)}))}
  download(new Blob([JSON.stringify(data)],{type:'application/json'}),p.name+'.photomind.json')
  p.saved=p.history[p.index];renderHead()
 }else{
  $('#art').toBlob(blob=>{if(blob)download(blob,p.name+'.png');else toast(tr('导出失败'))})
 }
 dialog.close()
}
async function files(items){
 if(desktop)return desktop.files(items)
 for(const f of items){
  try{
   if(/\.(impasto-ui|photomind)\.json$/i.test(f.name)){
    const d=JSON.parse(await f.text())
    if(!['photomind-1','impasto-ui-1'].includes(d.format)||!valid(d.w,d.h)||!Array.isArray(d.layers)||!d.layers.length||d.w*d.h*d.layers.length>90000000)throw Error(tr('无法读取分层草稿'))
    const layers=[]
    for(const a of d.layers){
     if(!/^data:image\/(png|webp);base64,/.test(a.c))throw Error(tr('草稿图层无效'))
     const im=await pic(a.c)
     if(im.width!==d.w||im.height!==d.h)throw Error(tr('草稿尺寸不一致'))
     layers.push({...layer(String(a.name).slice(0,80),im),x:+a.x||0,y:+a.y||0,locked:!!a.locked,visible:!!a.visible,mode:Object.hasOwn(blend,a.mode)?a.mode:'source-over',alpha:clamp(+a.alpha||0,0,100)})
    }
    init(targetTab(),String(d.name),d.w,d.h,layers,'',tr('打开分层草稿'));continue
   }
   if(!/^image\/(png|jpeg|webp|gif|bmp|avif)$/.test(f.type))throw Error(tr('请打开 PNG、JPEG、WebP 等图片或本原型的分层草稿'))
   const url=URL.createObjectURL(f)
   let im
   try{im=await pic(url)}finally{URL.revokeObjectURL(url)}
   if(!valid(im.width,im.height))throw Error(tr('图片超过原型尺寸限制（单边 8192，最多 1600 万像素）'))
   const c=surface(im.width,im.height,im),p=targetTab(),brief=p.draft
   init(p,f.name,im.width,im.height,[layer(tr('原图'),c)],surface(48,48,im).toDataURL(),tr('打开图像'),brief)
   if(brief){p.cmd=brief;$('#cmd').value=brief}
  }catch(e){toast(e.message)}
 }
}
function setTool(k){tool=k;renderOptions()}
function run(action,el){
 const [a,arg]=action.split(':'),p=current,l=p.layers&&selected()
 if(a==='blank'||a==='open')$('#replay[open]')?.pauseForDialog()
 if(liveUI?.handle(a,arg,el,p))return
 if(desktop?.handle(a,arg,el,p,l))return
 switch(a){
  case 'new':menu(el,item('session','chat',tr('新建会话'),keymap.hint('session'))+item('directory','folder',tr('工程目录'))+item('blank','canvas',tr('新建画布'),keymap.hint('blank'))+item('open','folder',desktop?tr('打开工程或图像'):tr('打开图像或草稿'),keymap.hint('open')));break
  case 'session':newTab();break
  case 'recent':{
   const doc=opened.find(t=>t.id===+arg)
   if(doc){if(!tabs.includes(doc))tabs.push(doc);activate(doc)}
   break
  }
  case 'close':closeTab(arg);break
  case 'discard':dialog.close();closeTab(arg,true);break
  case 'dismiss':dialog.close();break
  case 'directory':activate(directoryTab());break
  case 'grid':case 'list':list=a==='list';save('recentView',a);$('.projectScroll').scrollTop=0;renderGallery();break
  case 'open':case 'attach':$('#file').click();break
  case 'blank':blank();break
  case 'create':create($('#title').value.trim(),+$('#width').value,+$('#height').value,$('#base').value,'',+$('#newPpi')?.value||72);break
  case 'sample':openSample(+arg);break
  case 'ratio':menu(el,sizes.map(([s,w,h],i)=>item('ratioSet:'+i,'ratio',s,!p.customSize&&p.ratio===i?icon('check',14):i?`<small>${w} × ${h}</small>`:'')).join('')+'<hr>'+item('customSize','canvas',tr('自定义尺寸…')));break
  case 'ratioSet':p.customSize=null;p.ratio=+arg;home();break
  case 'customSize':blank(true);break
  case 'useSize':{
   const w=+$('#width').value,h=+$('#height').value
   if(valid(w,h)){p.customSize=[w+' × '+h,w,h];dialog.close();home()}
   break
  }

  case 'menu':menu(el,(p.native?desktop.menu():'')+(desktop?desktop.workspace.reopenItem()+desktop.protection.menu()+item('projectFolder','folder',tr('作品文件夹'))+(p.path&&p.native?item('projectFolder:current','folder',tr('打开当前工程目录')):''):'')+(desktop&&!p.live?item('toolShelf','grid',tr('工具库'),keymap.hint('toolShelf')):'')+item('brief','file',tr('工程约定'))+item('help','command',tr('快捷键')));break
  case 'provider':menu(el,agents.map((s,i)=>item('agent:'+i,'terminal',s,effectiveAgent()===s?icon('check',14):'')).join('')+'<hr>'+item('agents','sliders',tr('Agent 设置')));break
  case 'settings':connection();break
  case 'help':case 'agents':case 'brief':case 'plugins':connection(a);break
  case 'section':connection(arg);break
  case 'toggleTheme':setTheme(document.documentElement.dataset.theme==='dark'?'light':'dark');break
  case 'theme':setTheme(arg);break
  case 'agent':chooseProvider(agents[+arg]);break
  case 'modelMenu':modelMenu(el);break
  case 'modelSet':setModel(effectiveAgent(),el.dataset.model);break
  case 'modelFetch':fetchModels();break
  case 'modelCustom':{
   const name=effectiveAgent()
   modal(name,input('modelID',tr('模型 ID'),agentModel(name),'text','autofocus maxlength="128" spellcheck="false"'),ok('modelSave',tr('使用模型')))
   $('#modelID').oninput=()=>{dialog.querySelector('.primary').disabled=!validModel($('#modelID').value.trim())}
   $('#modelID').oninput();break
  }
  case 'modelSave':{
   const id=$('#modelID').value.trim()
   if(validModel(id)){dialog.close();setModel(effectiveAgent(),id)}
   break
  }
  case 'defaultGuide':p.guide=$('#guide').value=baseGuide;break
  case 'saveGuide':save('guide',p.guide);toast(tr('已保存到本机'));break
  case 'copyGuide':case 'copyConfig':case 'copyText':{
   const target=$(a==='copyGuide'?'#guide':a==='copyConfig'?'#config':'#copyText')
   target.select();el.textContent=document.execCommand('copy')?tr('已复制'):tr('请按 Ctrl C');break
  }
  case 'submit':submit();break
  case 'commands':menu(el,`<div class="sectionTitle">${tr('填入指令 · 回车执行')}</div>`+shortcuts().map(([name],i)=>item('use:'+i,'terminal',name.slice(0,22))).join(''),true);break
  case 'use':dialog.close();fillShortcut(p,shortcuts()[+arg]?.[1]);break
  case 'rename':case 'renameLayer':modal(a==='rename'?tr('重命名工程'):tr('图层命名'),input('newName',tr('名称'),a==='rename'?p.name:l.name,'text','autofocus maxlength="64"'),ok('name:'+a,tr('确定')));$('#newName').select();break
  case 'name':{
   const v=$('#newName').value.trim();if(!v)return
   dialog.close()
   if(arg==='rename'){p.name=v;document.title=v+' · PhotoMind';renderHead()}
   else{l.name=v;change(tr('图层命名'))}break
  }
  case 'export':modal(tr('导出「{0}」',p.name),`<p>${tr('{0} × {1} px · {2} 个图层',p.w,p.h,p.layers.length)}</p><button class="menuitem" data-act="download:png">${icon('image')}${tr('PNG 图像')}<i class="spacer"></i><small>${tr('可见图层合成')}</small></button><button class="menuitem" data-act="download:draft">${icon('layers')}${tr('分层草稿')}<i class="spacer"></i><small>.photomind.json</small></button><p>${tr('草稿可以拖回本原型继续编辑，保留图层和属性，不含撤销历史。原生 .photomind 和 .impasto 工程请使用桌面版。')}</p>`);break
  case 'download':exportFile(arg);break
  case 'tool':setTool(arg);break
  case 'side':showSide=!showSide;if(!narrow.matches)save('showSide',showSide);page.classList.toggle('hideSide',!showSide);layout();break
  case 'bar':hideBar=!hideBar;$('.agentbox').hidden=hideBar;layout();break
  case 'focus':focus=!focus;page.classList.toggle('focus',focus);layout();break
  case 'undo':jump(p.index-1);break
  case 'redo':jump(p.index+1);break
  case 'play':replay(arg==='edits');break
  case 'jump':jump(+arg);break
  case 'zoomMenu':zoomMenu(el);break
  case 'replayScale':case 'replayFit':$('#replay[open]')?.magnify(+arg/100||0);break
  case 'sampling':
   if(!samplingModes.includes(arg))break
   sampling=arg;save('sampling',arg)
   if(p.live)liveUI.layout(p)
   else if(p.layers)sampleView($('#art'),p.w,p.h,p.zoom)
   $('#replay[open]')?.sample()
   globalThis.photoMindTracker?.repaint()
   break
  case 'scale':zoom(+arg/100);break
  case 'in':case 'out':zoom(p.zoom*(a==='in'?1.25:.8));break
  case 'fit':p.fit=true;layout();break
  case 'size':{
   const range=tool==='pen'&&p.pen?.range
   const limits=`min="${range?.min??1}" max="${range?.max??500}" step="${range?.decimal?'any':1}" value="${brush}"`
   menu(el,`<div class="sectionTitle">${tr('画笔大小')}</div><div class="row" style="padding:8px"><input type="range" id="sizeSlider" ${limits}><input id="sizeInput" type="number" ${limits} style="width:64px"></div>`)
   break
  }
  case 'tip':brushMenu(el);break
  case 'brush':p.pen=null;tip=brushes[+arg];renderOptions();break
  case 'color':case 'props':topPane=a;renderColors();break
  case 'layers':case 'history':pane=a;renderLayers();break
  case 'add':addLayer(layer(tr('图层 {0}',p.layers.length+1),surface(p.w,p.h)));change(tr('新建图层'));$('.stack').scrollTop=0;break
  case 'duplicate':addLayer({...l,id:++seq,name:l.name+' '+tr('副本'),locked:false});change(tr('复制图层'));$('.stack').scrollTop=0;break
  case 'delete':if(l.locked||p.layers.length<2){toast(l.locked?tr('请先解锁图层'):tr('至少保留一个图层'));break}
   {const i=p.layers.indexOf(l);p.layers.splice(i,1);p.sel=p.layers[Math.max(0,i-1)].id;change(tr('删除图层'))}break
  case 'eye':case 'lock':{
   const x=p.layers.find(l=>l.id===+arg)
   if(a==='eye')x.visible=!x.visible;else x.locked=!x.locked
   change((a==='eye'?x.visible?tr('显示'):tr('隐藏'):x.locked?tr('锁定'):tr('解锁'))+' · '+x.name);break
  }
  case 'swap':[fg,bg]=[bg,fg];setFG(fg);break
  case 'pluginColors':desktop?.plugins.paletteMenu(el);break
  case 'swatch':setFG(arg);break
  case 'fg':case 'bg':{
   const inp=document.createElement('input');inp.type='color';inp.value=a==='fg'?fg:bg
   inp.oninput=()=>{if(a==='fg')setFG(inp.value);else{bg=inp.value;drawColors()}}
   inp.click();break
  }
  case 'placeText':{
   const words=$('#words').value;if(!words)return
   const [x,y]=JSON.parse(dialog.dataset.at),c=surface(p.w,p.h),ctx=c.getContext('2d')
   ctx.font=fontSize+'px "Microsoft YaHei UI",sans-serif';ctx.fillStyle=fg;ctx.textBaseline='top';ctx.fillText(words,x,y)
   addLayer(layer(words.slice(0,24),c));change(tr('添加文字'));dialog.close();break
  }
  case 'clear':p.rect=null;layout();renderOptions();break
  case 'cut':cut();break
  case 'gray':case 'mirror':effect(a);break
 }
}
document.addEventListener('pointerdown',e=>{if(!pop.contains(e.target))closeMenu()})
document.addEventListener('click',e=>{
 const el=e.target.closest('[data-act]')
 if(el){if(pop.contains(el))closeMenu();run(el.dataset.act,el);return}
 const tab=e.target.closest('[data-tab]'),layer=e.target.closest('[data-layer]')
 if(tab){const p=tabs.find(t=>t.id===+tab.dataset.tab);if(current!==p)activate(p)}
 if(layer){
  // A deliberate click overrides the automatic selection of a still-loading layer.
  if(current.native){current.nextLayer=null;current.layerChoice=(current.layerChoice||0)+1}
  current.sel=+layer.dataset.layer;$$('.layer').forEach(n=>n.classList.toggle('selected',n===layer));if(e.detail===2)run('renameLayer');else if(topPane==='props')renderColors()
  const l=selected();$('#opacity').value=l.alpha;$('#mode').value=l.mode;$('#opacity').disabled=$('#mode').disabled=l.locked
  const lock=$('.panelFoot [data-act^="lock:"]');lock.outerHTML=btn('lock:'+l.id,l.locked?'lock':'unlock',l.locked?tr('解锁'):tr('锁定图层'),'square',16)
 }
 if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dialog.close()}
})
head.ondblclick=e=>{if(e.target.closest('[data-tab]')&&current.layers)run('rename')}
document.addEventListener('input',e=>{
 const n=e.target
 if(n.id==='alpha'){alpha=+n.value;$('#alphaVal').textContent=alpha+'%'}
 if(n.id==='sizeSlider'||n.id==='sizeInput'){
  if(!n.value)return
  setBrushSize(n.id==='sizeSlider'?Math.round(+n.value*100)/100:+n.value)
  $(n.id==='sizeInput'?'#sizeSlider':'#sizeInput').value=brush
 }
})
document.addEventListener('change',e=>{
 const n=e.target,l=current.layers&&selected()
 if(n.id==='sizeInput')n.value=brush
 if(current.native&&desktop.property(n,current,l))return
 if(n.id==='prefBar'){hideBar=!n.checked;save('hideBar',hideBar)}
 if(n.id==='prefSide'){showSide=n.checked;save('showSide',showSide)}
 if(n.id==='file'){files([...n.files]);n.value=''}
 if(n.id==='hex'){if(/^#?[\da-f]{6}$/i.test(n.value))setFG('#'+n.value.slice(-6));else drawColors()}
 if(n.id==='opacity'){l.alpha=clamp(+n.value,0,100);change(tr('图层不透明度'))}
 if(n.id==='mode'){l.mode=n.value;change(tr('混合模式'))}
 if(n.id==='fontSize'){fontSize=clamp(+n.value,6,500);n.value=fontSize}
 if(['lx','ly'].includes(n.id)){if(editable(l)){l[n.id.slice(1)]=Math.round(+n.value);change(tr('移动图层'))}else renderColors()}
})
document.addEventListener('keydown',e=>{
 if(e.defaultPrevented||e.isComposing||e.keyCode===229)return
 const k=e.key.toLowerCase(),ctrl=e.ctrlKey||e.metaKey,tag=e.target.tagName
 if(gesture){
  if(k==='escape'){e.preventDefault();$('#viewport')?.cancelGesture()}
  else if(ctrl||k===' ')e.preventDefault()
  return
 }
 if(tag==='OPTION'||tag==='SELECT'&&e.target.matches(':open'))return
 if(dialog.open){if(k==='enter'&&tag==='INPUT')dialog.querySelector('.actions .primary')?.click();return}
 // Keep navigation consistent with the title bar even while a document is locked.
 if(desktop&&ctrl&&desktop.workspace.key(e,k))return
 const action=keymap.match(e)
 // Focused text fields keep editing, clipboard, selection and IME shortcuts.
 const typing=e.target.isContentEditable||tag==='TEXTAREA'||tag==='INPUT'&&!['range','button','checkbox','radio','color'].includes(e.target.type)
 const textInput=typing&&(!(ctrl||e.altKey)||ctrl&&!e.altKey&&['z','y','a'].includes(k))
 if(!textInput&&['session','blank','open','settings','plugins','closeTab','reopenTab'].includes(action)){
  e.preventDefault()
  if(!e.repeat){if(action==='closeTab')closeTab(current.id);else run(action)}
  return
 }
 if(k==='enter'&&e.target.dataset.tab){e.preventDefault();e.target.click();return}
 if($('#replay')){
  if(k==='escape'){
   e.preventDefault()
   if($('#ratePicker:popover-open'))$('#ratePicker').hidePopover()
   else if(pop.matches(':popover-open'))closeMenu()
   else $('#replay').close()
  }
  return
 }
 if(ctrl&&k==='f'&&current.kind==='settings'){e.preventDefault();$('#findSetting').select();return}
 if(desktop&&!textInput&&action==='toolShelf'&&!current.live&&current.kind!=='settings'){e.preventDefault();run('toolShelf');return}
 if(current.live&&!typing&&!pop.matches(':popover-open')&&liveUI.key(e,k,action))return
 if(k==='escape'){
  e.preventDefault()
  if(pop.matches(':popover-open')){
   const view=!!pop.querySelector('.brushMenu,#sizeSlider')
   closeMenu();if(view)$('#viewport')?.focus({preventScroll:true})
  }else if(current.kind==='settings'||current.openingView)closeTab(current.id)
  else if(current.layers){
   if(current.panel)run('cancelTrial')
   else if(e.target.id==='cmd')$('#viewport').focus({preventScroll:true})
   else if(focus)run('focus')
   else run('clear')
  }
  return
 }
 if(k==='enter'&&['sizeInput','sizeSlider'].includes(e.target.id)){
  e.preventDefault();closeMenu();$('#viewport')?.focus({preventScroll:true});return
 }
 if(k==='enter'&&['prompt','cmd'].includes(e.target.id)&&!e.shiftKey&&!e.isComposing){e.preventDefault();submit();return}
 if(k==='/'&&e.target.id==='cmd'&&!e.target.value&&!e.isComposing){e.preventDefault();run('commands',$('[data-act=commands]'));return}
 if(!textInput&&['save','saveAs','export'].includes(action)&&current.layers){
  e.preventDefault()
  if(!e.repeat)run(current.native?action:'export')
  return
 }
 if(!current.layers||pop.matches(':popover-open')||e.target.isContentEditable)return
 if((action==='undo'||action==='redo')&&(tag==='SELECT'||e.target.type==='range')){
  e.preventDefault();run(action);return
 }
 if(['INPUT','SELECT','TEXTAREA'].includes(tag))return
 if(k==='alt'){altHeld=true;$('#viewport').updateCursor();return}
 if(!ctrl&&!e.altKey){
  if(k==='tab'&&!e.shiftKey&&tag!=='BUTTON'&&e.target.id!=='sideGrip'){e.preventDefault();run('focus');return}
  if(k==='enter'){e.preventDefault();run('cut');return}
  if(k===' '&&tag!=='BUTTON'){
   e.preventDefault()
   if(!space){space=true;$('#viewport').updateCursor()}
   return
  }
 }
 if(!action)return
 e.preventDefault()
 if(e.repeat&&!['undo','redo','smaller','larger','in','out'].includes(action))return
 switch(action){
  case 'selectAll':current.rect=[0,0,current.w,current.h];positionSelection(current);renderOptions();break
  case 'commands':
   if(focus)run('focus')
   if(hideBar)run('bar')
   $('#cmd').focus();run('commands',$('[data-act=commands]'));break
  case 'compare':
   if(!current.accepting){
    if(current.liveFrame)run('agentCompare')
    else if(current.trial)$('#techCompare input')?.click()
   }
   break
  case 'defaultColors':bg='#ffffff';setFG('#000000');break
  case 'smaller':case 'larger':setBrushSize(brush+(action==='smaller'?-4:4));break
  default:run(action)
 }
})
document.addEventListener('keyup',e=>{
 if(e.key===' ')space=false
 else if(e.key==='Alt')altHeld=false
 else return
 $('#viewport')?.updateCursor()
})
window.onblur=()=>{
 space=altHeld=false
 const v=$('#viewport')
 v?.cancelGesture();v?.updateCursor()
}
const narrow=matchMedia('(max-width:740px)')
let tabResize,compact=narrow.matches
window.onresize=()=>{
 closeMenu()
 $('.ratePicker:popover-open')?.realign()
 const grip=$('#sideGrip')
 if(compact!==narrow.matches){
  compact=narrow.matches
  showSide=!compact&&read('showSide','true')==='true'
  if(grip&&!current.panel)page.classList.toggle('hideSide',!showSide)
 }
 grip?.sync()
 // Scrolling a tab into view flushes layout. Do it once after resizing.
 clearTimeout(tabResize)
 tabResize=setTimeout(()=>$('.tab.here')?.scrollIntoView({block:'nearest',inline:'nearest'}),100)
}
window.onbeforeunload=e=>{if(!desktop&&tabs.some(dirty)){e.preventDefault();e.returnValue=''}}
document.addEventListener('dragover',e=>{if(e.dataTransfer.types.includes('Files')){e.preventDefault();$('#drop').hidden=false}})
document.addEventListener('dragleave',e=>{if(!e.relatedTarget)$('#drop').hidden=true})
document.addEventListener('drop',e=>{e.preventDefault();$('#drop').hidden=true;if(!$('#replay')&&!dialog.open&&current.kind!=='settings'&&e.dataTransfer.files.length)files([...e.dataTransfer.files])})
document.addEventListener('paste',e=>{if(!$('#replay')&&!dialog.open&&current.kind!=='settings'&&e.clipboardData.files.length)files([...e.clipboardData.files])})
$('#file').accept+=',.json'
newTab(true)
