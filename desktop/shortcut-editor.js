// Optional settings view. Never load a plugin on the editor's keydown path.
// The host owns key capture, validates proposals and requires a confirmation.
import {createViewWorker} from './view-worker.js'

export function openEditor(node,pack,send,fallback){
 let grant,stamp,requested,recording,closed=false
 const commands=keymap.commands,byId=new Map(commands.map(c=>[c.id,c]))
 const onPage=()=>!closed&&node.isConnected
 const worker=createViewWorker(pack,start,result,failed)
 function dispose(){
  closed=true;worker.dispose();recording?.abort()
  if(dialog.querySelector('#bindingSave'))dialog.close()
 }
 function failed(reason){
  if(!onPage())return
  dispose();fallback('快捷键插件 · '+reason)
 }
 function invalid(state,message){
  keymap.apply({});renderHead();dispose()
  fallback(message,state.stamp?()=>{
   modal('恢复默认快捷键？','<p id="backupNote">将原配置备份到同一文件夹。你可以稍后找回其中的自定义按键。</p>',
    '<button id="bindingBackup" class="primary">备份并恢复默认</button>')
   const button=$('#bindingBackup'),note=$('#backupNote')
   button.onclick=async()=>{
    const {id,version}=pack
    let access
    button.disabled=true
    try{
     access=await send({op:'activate',id,version})
     if(!node.isConnected||!dialog.open||!button.isConnected)return
     const {backup}=await send({op:'bindings',grant:access.grant,restore:true,stamp:state.stamp})
     if(!node.isConnected)return
     if(button.isConnected)dialog.close()
     settingsPage()
     toast('已备份至 '+backup)
    }catch(e){
     note.textContent=e.message
     button.disabled=false;button.textContent='重新载入'
     button.onclick=()=>{dialog.close();settingsPage()}
    }finally{if(access)send({op:'release',id,grant:access.grant}).catch(()=>{})}
   }
  }:null)
 }
 async function start(token){
  grant=token
  try{
   const state=await send({op:'bindings',grant})
   if(!onPage())return
   if(state.error){invalid(state,state.error);return}
   try{keymap.apply(state.values)}
   catch(e){invalid(state,e.message+'。请检查 keybindings.json');return}
   stamp=state.stamp
   node.innerHTML='<div class="keyFilters row"><input type="search" id="bindingFind" placeholder="搜索操作或按键" aria-label="搜索操作或按键">'+
    '<button class="chip" id="bindingChanged" aria-pressed="false">仅已修改</button><button class="chip" id="bindingReset">全部恢复默认</button></div>'+
    '<div id="bindingRows"></div>'
   $('#bindingFind').oninput=filter
   $('#bindingChanged').onclick=e=>{
    const b=e.currentTarget
    b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')==='false');filter()
   }
   $('#bindingReset').onclick=()=>record(null)
   $('#bindingRows').onclick=e=>{
    const b=e.target.closest('[data-binding]')
    if(b)record(byId.get(b.dataset.binding),b.dataset.reset!==undefined)
   }
   filter()
  }catch(e){failed(e.message)}
 }
 function request(args){
  requested={commands,values:keymap.values,...args}
  worker.update(requested)
 }
 function filter(){
  const modified=$('#bindingChanged').getAttribute('aria-pressed')==='true'
  $('#bindingReset').disabled=!Object.keys(keymap.values).length
  request({query:$('#bindingFind').value.slice(0,128),modified})
 }
 function result(payload,token,sent){
  if(!onPage()||token!==grant||sent!==requested)return
  if(sent.edit){
   if(recording&&!recording.signal.aborted)propose(sent.edit,payload.conflicts)
   return
  }
  if(!Array.isArray(payload.ids)||payload.ids.length>commands.length)throw Error()
  const ids=new Set(payload.ids)
  let section='',html=''
  for(const c of commands){
   if(!ids.has(c.id))continue
   if(section!==c.section){section=c.section;html+='<h3>'+section+'</h3>'}
   const changed=Object.hasOwn(sent.values,c.id),label=esc(c.label),value=esc(keymap.show(c.id)||'未设置')
   html+='<div class="prefrow"><span>'+label+'</span><i class="spacer"></i>'+
    (changed?'<button class="bindingRestore" data-reset data-binding="'+c.id+'" title="恢复默认" aria-label="恢复'+label+'的默认键">'+icon('undo',15)+'</button>':'')+
    '<button class="chip" data-binding="'+c.id+'" aria-label="更改'+label+' · '+value+'"><kbd>'+value+'</kbd></button></div>'
  }
  $('#bindingRows').innerHTML=(html||'<p role="status">'+(sent.modified&&!sent.query?'还没有修改快捷键':'没有匹配的操作')+'</p>')+
   (sent.modified||sent.query?'':keymap.fixed())
 }
 function propose({id,key},conflicts){
  if(!Array.isArray(conflicts)||conflicts.length>commands.length)throw Error()
  const next=keymap.values,selected=byId.get(id)
  const wanted=key===null?selected.defaults:[key]
  if(key===null)delete next[id]
  else next[id]=key
  const labels=[]
  for(const other of new Set(conflicts)){
   // A plugin cannot reassign unrelated actions or substitute a different key.
   const c=byId.get(other)
   if(!c||other===id)throw Error()
   const before=Object.hasOwn(next,other)?[next[other]]:c.defaults
   if(!before.some(k=>wanted.includes(k)))throw Error()
   next[other]=before.find(k=>!wanted.includes(k))||''
   labels.push('「'+c.label+'」')
  }
  keymap.resolve(next)
  $('#bindingNote').textContent=labels.length?'与'+labels.join('、')+'冲突。替换后原操作将让出此按键。':
   key===null?'恢复此操作的默认按键':key===''?'移除此操作的快捷键':'按其他组合键可重新录入'
  allow(next,labels.length?'替换并保存':'保存')
 }
 function allow(next,title){
  const save=$('#bindingSave')
  save.textContent=title;save.disabled=false
  save.onclick=async()=>{
   if(save.disabled)return
   const pane=save.closest('dialog'),note=$('#bindingNote')
   pane.inert=true
   try{
    const state=await send({op:'bindings',grant,stamp,values:next})
    if(!onPage())return
    if(state.error)throw Error(state.error)
    keymap.apply(state.values);stamp=state.stamp
    renderHead();filter()
    if(save.isConnected)pane.close()
   }catch(e){
    if(!onPage())return
    note.textContent=e.message
    save.textContent='重新载入';save.onclick=()=>{pane.close();settingsPage()}
   }finally{pane.inert=false}
  }
 }
 function record(c,reset=false){
  const all=!c
  modal(all?'恢复全部默认快捷键':'更改「'+c.label+'」的快捷键',
   (all?'':'<div id="bindingCapture" tabindex="0" autofocus role="group" aria-label="录入快捷键"></div>')+
   '<p id="bindingNote" role="status"></p>',
   (c&&keymap.show(c.id)?'<button id="bindingRemove">清除按键</button>':'')+
   '<button id="bindingSave" class="primary" disabled>保存</button>')
  const session=recording=new AbortController()
  const {signal}=session
  dialog.addEventListener('close',()=>session.abort(),{once:true,signal})
  if(all){
   $('#bindingNote').textContent='所有自定义按键都会被移除。'
   allow({},'恢复默认');return
  }
  const capture=$('#bindingCapture'),note=$('#bindingNote'),save=$('#bindingSave')
  const choose=key=>{
   save.disabled=true
   capture.textContent=key===null?c.defaults.join(' / ')||'未设置':key||'未设置'
   request({edit:{id:c.id,key}})
  }
  if($('#bindingRemove'))$('#bindingRemove').onclick=()=>choose('')
  if(reset)choose(null)
  else{capture.textContent='请按下新的快捷键';note.textContent='当前 · '+(keymap.show(c.id)||'未设置')}
  // Listen only inside this explicit capture dialog. Tab and Esc remain native.
  dialog.addEventListener('keydown',e=>{
   if(e.key==='Escape'||e.key==='Tab'||e.isComposing||e.keyCode===229)return
   if(e.key==='Enter'||e.key===' '&&e.target.tagName==='BUTTON'){
    if(e.target===capture){e.preventDefault();save.click()}
    return
   }
   e.preventDefault();e.stopPropagation()
   if(e.repeat||['Shift','Control','Alt','Meta'].includes(e.key))return
   const key=keymap.chord(e)
   if(!keymap.valid(key)||e.metaKey){
    requested=null;save.disabled=true
    capture.textContent='请换一个组合键'
    note.textContent='可使用字母、数字、标点或功能键，保留系统与文本编辑快捷键。'
   }else choose(key)
  },{signal})
 }
 return {dispose}
}
