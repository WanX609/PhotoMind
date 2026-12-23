// Optional settings view. Never load a plugin on the editor's keydown path.
// The host owns key capture, validates proposals and requires a confirmation.
import {activationTimeout,createViewWorker} from './view-worker.js'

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
  dispose();fallback(tr('快捷键插件 ·')+' '+reason)
 }
 function invalid(state,message){
  keymap.apply({});renderHead();dispose()
  fallback(message,state.stamp?()=>{
   modal(tr('恢复默认快捷键？'),`<p id="backupNote">${tr('将原配置备份到同一文件夹。你可以稍后找回其中的自定义按键。')}</p>`,
    `<button id="bindingBackup" class="primary">${tr('备份并恢复默认')}</button>`)
   const button=$('#bindingBackup'),note=$('#backupNote')
   const request=new AbortController()
   onModalEnd(()=>request.abort())
   button.onclick=async()=>{
    const {id,version}=pack
    let access
    if(button.disabled)return
    button.disabled=true
    const timer=setTimeout(()=>request.abort(Error(tr('响应超时'))),activationTimeout)
    try{
     access=await send({op:'activate',id,version},request.signal)
     clearTimeout(timer)
     if(request.signal.aborted||!node.isConnected||!dialog.open||!button.isConnected)return
     // Once submitted the backup may have committed. Await its actual receipt.
     const {backup}=await send({op:'bindings',grant:access.grant,restore:true,stamp:state.stamp})
     if(!node.isConnected)return
     if(button.isConnected)dialog.close()
     settingsPage()
     toast(tr('已备份至 {0}',backup))
    }catch(e){
     if(!button.isConnected||!dialog.open)return
     note.textContent=e.message
     button.disabled=false;button.textContent=tr('重新载入')
     button.onclick=()=>{dialog.close();settingsPage()}
    }finally{
     clearTimeout(timer)
     if(access)send({op:'release',id,grant:access.grant}).catch(()=>{})
    }
   }
  }:null)
 }
 async function start(token,signal){
  grant=token
  try{
   const state=await send({op:'bindings',grant},signal)
   if(!onPage())return
   if(state.error){invalid(state,state.error);return}
   try{keymap.apply(state.values)}
   catch(e){invalid(state,e.message+' '+tr('请检查 keybindings.json'));return}
   stamp=state.stamp
   node.innerHTML=`<div class="keyFilters row"><input type="search" id="bindingFind" placeholder="${tr('搜索操作或按键')}" aria-label="${tr('搜索操作或按键')}">`+
    `<button class="chip" id="bindingChanged" aria-pressed="false">${tr('仅已修改')}</button><button class="chip" id="bindingReset">${tr('全部恢复默认')}</button></div>`+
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
   const changed=Object.hasOwn(sent.values,c.id),label=esc(c.label),value=esc(keymap.show(c.id)||tr('未设置'))
   html+='<div class="prefrow"><span>'+label+'</span><i class="spacer"></i>'+
    (changed?`<button class="bindingRestore" data-reset data-binding="${c.id}" title="${tr('恢复默认')}" aria-label="${tr('恢复{0}的默认键',label)}">${icon('undo',15)}</button>`:'')+
    `<button class="chip" data-binding="${c.id}" aria-label="${tr('更改{0}',label)} · ${value}"><kbd>${value}</kbd></button></div>`
  }
  $('#bindingRows').innerHTML=(html||'<p role="status">'+(sent.modified&&!sent.query?tr('还没有修改快捷键'):tr('没有匹配的操作'))+'</p>')+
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
  $('#bindingNote').textContent=labels.length?tr('与「{0}」冲突。替换后原操作将让出此按键。',labels.join(', ')):
   key===null?tr('恢复此操作的默认按键'):key===''?tr('移除此操作的快捷键'):tr('按其他组合键可重新录入')
  allow(next,labels.length?tr('替换并保存'):tr('保存'))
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
    save.textContent=tr('重新载入');save.onclick=()=>{pane.close();settingsPage()}
   }finally{pane.inert=false}
  }
 }
 function record(c,reset=false){
  const all=!c
  modal(all?tr('恢复全部默认快捷键'):tr('更改「{0}」的快捷键',c.label),
   (all?'':`<div id="bindingCapture" tabindex="0" autofocus role="group" aria-label="${tr('录入快捷键')}"></div>`)+
   '<p id="bindingNote" role="status"></p>',
   (c&&keymap.show(c.id)?`<button id="bindingRemove">${tr('清除按键')}</button>`:'')+
   `<button id="bindingSave" class="primary" disabled>${tr('保存')}</button>`)
  const session=recording=new AbortController()
  const {signal}=session
  onModalEnd(()=>session.abort())
  if(all){
   $('#bindingNote').textContent=tr('所有自定义按键都会被移除。')
   allow({},tr('恢复默认'));return
  }
  const capture=$('#bindingCapture'),note=$('#bindingNote'),save=$('#bindingSave')
  const choose=key=>{
   save.disabled=true
   capture.textContent=key===null?c.defaults.join(' / ')||tr('未设置'):key||tr('未设置')
   request({edit:{id:c.id,key}})
  }
  if($('#bindingRemove'))$('#bindingRemove').onclick=()=>choose('')
  if(reset)choose(null)
  else{capture.textContent=tr('请按下新的快捷键');note.textContent=tr('当前 ·')+' '+(keymap.show(c.id)||tr('未设置'))}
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
    capture.textContent=tr('请换一个组合键')
    note.textContent=tr('可使用字母、数字、标点或功能键，保留系统与文本编辑快捷键。')
   }else choose(key)
  },{signal})
 }
 return {dispose}
}
