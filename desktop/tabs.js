'use strict'

// Restored tabs hold no engine session until the user actually visits them.
function createDeskTabs({open,send,updateRecent,getItems}){
 const closed=[]
 let started=false,restore=false,keyName='',last='',timer
 const keyOf=p=>p?.path?.toLowerCase()
 const moveable=p=>p&&!p.main&&p.kind!=='directory'
 const livePath=p=>(p.native||p.sleeping||p.openingView)&&p.path&&!p.unlisted
 function persist(){
  clearTimeout(timer)
  if(!started)return
  const paths=restore?tabs.filter(livePath).map(t=>t.path):[]
  const state=JSON.stringify({restore,paths,active:restore&&livePath(current)?current.path:null})
  if(last===state)return
  last=state;save(keyName,state)
 }
 function flush(){
  desktop.views.keep(current);persist()
 }
 async function init(host){
  keyName=host.test?'testSessionTabs':'sessionTabs'
  let state
  try{state=JSON.parse(read(keyName,'null'))}catch{}
  restore=state?.restore===true
  const resume=restore&&Array.isArray(state.paths)&&state.paths.length>0
  let active
  if(resume){
   await updateRecent()
   const known=new Map(getItems().map(t=>[keyOf(t),t]))
   const seen=new Set(tabs.map(keyOf))
   for(const path of state.paths){
    if(typeof path!=='string')continue
    const key=path.toLowerCase(),entry=known.get(key)
    if(!entry||entry.missing||seen.has(key))continue
    seen.add(key)
    const t={id:++seq,kind:'project',sleeping:true,name:entry.name,path:entry.path}
    tabs.push(t)
    if(state.active===path)active=t
   }
  }
  started=true
  if(resume){
   renderHead()
   if(active&&!host.file&&!host.watch&&current.main&&!current.draft&&!dialog.open)await wake(active)
  }
 }
 async function wake(p){
  if(p.opening)return p.opening
  if(current.closed||!tabs.includes(current))activate(tabs[0])
  p.opening=open('recentOpen',{path:p.path},{path:p.path,sleeping:p})
  renderHead()
  try{
   const result=await p.opening
   if(!result&&tabs.includes(p)){p.unavailable=true;renderHead();updateRecent().catch(()=>{})}
   return result
  }finally{p.opening=null;if(tabs.includes(p))renderHead()}
 }
 function removed(p){
  if(!livePath(p))return
  const i=closed.findIndex(t=>keyOf(t)===keyOf(p))
  if(i>=0)closed.splice(i,1)
  closed.unshift({path:p.path});closed.length=Math.min(20,closed.length)
 }
 function close(p){
  if(p.opening)return
  removed(p)
  const index=tabs.indexOf(p)
  if(index!==-1)tabs.splice(index,1)
  renderHead()
 }
 function reopenItem(){
  return closed.length?item('reopenTab','history','重新打开关闭的工程','<kbd>Ctrl Shift T</kbd>'):''
 }
 function reopen(){
  const t=closed.shift()
  if(!t){toast('没有刚关闭的工程');return}
  open('recentOpen',{path:t.path},{path:t.path}).then(project=>{
   if(!project){closed.unshift(t);toast('请在工程目录中重新定位文件')}
  })
 }
 function key(e,k){
  if(k==='tab'&&tabs.length>1){
   e.preventDefault()
   const next=(tabs.indexOf(current)+tabs.length+(e.shiftKey?-1:1))%tabs.length
   activate(tabs[next])
   return true
  }
  if(e.shiftKey&&k==='t'){
   e.preventDefault();reopen();return true
  }
  return false
 }
 function handle(a,arg){
  if(a==='reopenTab'){reopen();return true}
  if(!['saveTab','showTab','pathTab'].includes(a))return false
  const p=tabs.find(t=>t.id===+arg)
  if(!p)return true
  if(a==='saveTab')desktop.saveProject(p)
  if(a==='showTab'){
   const job=p.sleeping||p.openingView?send('library',null,{action:'folder',path:p.path}):send('projectFolder',p)
   job.catch(e=>toast(e.message))
  }
  if(a==='pathTab'){
   const box=document.createElement('textarea')
   box.value=p.path;box.className='field';box.readOnly=true
   box.style.cssText='position:fixed;left:-200vw'
   document.body.append(box);box.select()
   const success=document.execCommand('copy')
   box.remove()
   if(success)toast('已复制工程路径')
   else modal('工程位置','<div class="readPath">'+esc(p.path)+'</div>')
  }
  return true
 }
 function attach(strip){
  if(started&&restore){clearTimeout(timer);timer=setTimeout(persist,280)}
  const lookup=el=>tabs.find(t=>t.id===Number(el?.dataset.tab))
  const tab=e=>e.target.closest('[data-tab]')
  for(const node of strip.children){
   const p=lookup(node)
   if(!p)continue
   node.draggable=moveable(p)
   if(p.path)node.title=p.path
   if(p.openingView)node.classList.add('opening')
   if(p.sleeping){
    node.classList.add('sleeping')
    if(p.opening)node.classList.add('opening')
    if(p.unavailable)node.title+=' · 位置不可用'
   }
  }
  strip.onmousedown=e=>{if(e.button===1)e.preventDefault()}
  strip.onauxclick=e=>{
   if(e.button!==1)return
   e.preventDefault()
   const p=lookup(tab(e))
   if(moveable(p))closeTab(p.id)
  }
  strip.oncontextmenu=e=>{
   e.preventDefault()
   const el=tab(e),p=lookup(el)
   const actions=[
    p?.native&&!p.writer&&!p.checking&&!p.running&&item('saveTab:'+p.id,'save','保存工程'),
    p?.path&&item('showTab:'+p.id,'folder','打开所在文件夹'),
    p?.path&&item('pathTab:'+p.id,'copy','复制工程路径'),
    moveable(p)&&item('close:'+p.id,'close','关闭标签',current===p?'<kbd>Ctrl W</kbd>':''),
    reopenItem()
   ].filter(Boolean)
   if(actions.length)menu(el||strip,actions.join(''))
  }
  let drag,target
  function clear(){
   target?.classList.remove('dropRight','dropLeft');target=null
  }
  strip.ondragstart=e=>{
   const el=tab(e)
   if(!e.dataTransfer||!moveable(lookup(el))||e.target.closest('button')){e.preventDefault();return}
   drag=el
   e.dataTransfer.effectAllowed='move';e.dataTransfer.setData('application/x-photomind-tab',el.dataset.tab)
   el.classList.add('dragging')
  }
  strip.ondragover=e=>{
   if(!drag)return
   e.preventDefault();clear()
   const rect=strip.getBoundingClientRect()
   if(e.clientX<rect.left+25)strip.scrollLeft-=18
   if(e.clientX>rect.right-25)strip.scrollLeft+=18
   const over=tab(e)
   if(!moveable(lookup(over))||over===drag)return
   const r=over.getBoundingClientRect()
   target=over;target.classList.add(e.clientX>=r.left+r.width/2?'dropRight':'dropLeft')
  }
  strip.ondragend=()=>{drag?.classList.remove('dragging');drag=null;clear()}
  strip.ondragleave=e=>{if(!strip.contains(e.relatedTarget))clear()}
  strip.ondrop=e=>{
   if(!drag)return
   e.stopPropagation();e.preventDefault()
   const from=lookup(drag),to=lookup(target)
   if(moveable(from)&&moveable(to)&&from!==to){
    const after=target.classList.contains('dropRight')
    tabs.splice(tabs.indexOf(from),1)
    tabs.splice(tabs.indexOf(to)+Number(after),0,from)
    renderHead()
   }
   strip.ondragend()
  }
 }
 function move(oldPath,newPath){
  const old=oldPath.toLowerCase(),next=newPath.toLowerCase()
  for(const t of closed)if(keyOf(t)===old)t.path=newPath
  const t=tabs.find(tab=>tab.sleeping&&keyOf(tab)===old)
  if(!t)return
  if(tabs.some(tab=>tab!==t&&keyOf(tab)===next))tabs.splice(tabs.indexOf(t),1)
  else{
   t.path=newPath;t.name=newPath.split(/[\\/]/).pop().replace(/\.[^.]+$/,'')
   t.unavailable=false
  }
  renderHead();persist()
 }
 function preferences(){
  workspaceOptions($('#workspacePane'),send,restore,value=>{restore=value;persist()})
 }
 return {init,flush,wake,close,key,move,removed,reopenItem,handle,attach,preferences}
}
