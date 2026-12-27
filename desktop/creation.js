'use strict'

// Uses the editor's existing command field. Only an explicit confirmation starts
// a local client. A live frame is never written to the editable canvas.
globalThis.createPaintingUI=({send,saveProject,display,repaint,releaseFrame,clip,rememberPreview,handoff,reviewActions})=>{
 let running=null
 const available=()=>method==='cli'&&(!provider||provider==='Codex')&&desktop.canLaunch('Codex')
 const warn=e=>toast(e.message||String(e))
 const title=p=>p.running?p.runState?.phase||tr('正在准备'):p.lastRun?.title
 function setText(p,text){
  p.cmd=text
  if(current===p&&$('#cmd'))$('#cmd').value=text
 }
 function follow(p){
  if(current!==p||!p.liveFrame)return
  const stage=$('#viewport')
  if(p.showOriginal)photoMindTracker.clear(stage)
  else photoMindTracker.show(stage,p.liveFrame,p.liveFocus,p.liveSize||[p.w,p.h])
 }
 function mount(p){
  if(current!==p||!p.native)return
  follow(p)
  const bar=$('.agentbox')
  if(!bar)return
  let badge=bar.querySelector('.taskBadge')
  if(!badge){
   bar.querySelector('.line').insertAdjacentHTML('afterend',
    `<button class="taskBadge" data-act="taskInfo" title="${tr('查看创作进度')}"></button>`)
   badge=bar.querySelector('.taskBadge')
   bar.querySelector('[data-act=submit]').insertAdjacentHTML('beforebegin',
    `<button class="stopTask square" data-act="agentStop" aria-label="${tr('停止创作')}" title="${tr('停止并保留最近保存的版本')}"><i></i></button>`)
  }
  const state=p.runState||{},on=!!p.running
  badge.hidden=!title(p)
  badge.classList.toggle('working',on)
  badge.textContent=title(p)||''
  bar.querySelector('[data-act=commands]').hidden=on
  syncAgentControls(p)
  const stop=bar.querySelector('.stopTask'),go=bar.querySelector('[data-act=submit]')
  stop.hidden=!on
  stop.disabled=state.stopping||p.finishing
  go.disabled=on&&!state.steer
  go.title=on?tr('补充要求'):tr('发送指令')
  go.setAttribute('aria-label',go.title)
  $('#cmd').placeholder=on?(state.sending?tr('正在发送补充要求…'):tr('补充要求，按回车发送')):tr('输入编辑指令，或按 / 查看操作')
  page.classList.toggle('agentRunning',on)
  if(on&&hideBar){hideBar=false;bar.hidden=false;layout()}
  const details=$('#agentReport')
  if(details&&dialog.open){
   details.textContent=report(p)
   if(!on&&dialog.querySelector('[data-act=agentStop]'))showDetails(p)
  }
 }
 function report(p){
  const state=p.runState||{}
  return [title(p),state.message,state.error,p.lastRun?.detail].filter(Boolean).join('\n\n')
 }
 function showDetails(p){
  modal('Codex · '+p.name,`<p class="agentReport" id="agentReport">${esc(report(p))}</p>
   <div class="actions">${p.lastRun?.recovery?`<button data-act="agentRecovery">${tr('查看工作副本')}</button>`:''}
   ${p.running?`<button data-act="agentStop">${tr('停止创作')}</button>`:`<button data-act="agentManual">${tr('手动交接')}</button>`+ok('agentContinue',tr('继续创作'))}</div>`)
 }
 async function offer(p,again=false){
  if(p.running)return showDetails(p)
  if(p.preparing)return
  if(!available())return handoff(p)
  if(p.external||p.panel||p.checking||p.pending||gesture)return toast(tr('请先完成当前编辑或同步磁盘版本。'))
  if(running){toast(tr('「{0}」正在创作，请先结束本轮。',running.name));return}
  const revision=p.revision
  try{
   const {resume,recovery}=p.path?await send('agentInfo',p):{resume:false}
   if(current!==p||revision!==p.revision||p.running||p.closed)return
   const task=p.cmd||(again?agentText('从已保存的版本继续完成上次的绘画要求。','Continue the previous painting request from the saved project.'):'')
   const label=resume?tr('继续创作'):tr('开始创作')
   const guide=read('guide',baseGuide).trim()
   const attach=p.rect||p.layers.some(l=>l.count&&!l.locked)
   modal(tr('用 Codex 绘画 ·')+' '+modelLabel('Codex'),`<p>${esc(p.name)} · ${p.w} × ${p.h} px${p.rect?tr('· 已框选区域'):''}</p>
    <textarea class="field handoff" id="taskText" autofocus aria-label="${tr('绘画要求')}" maxlength="32000" placeholder="${tr('描述你希望画面如何变化…')}">${esc(task)}</textarea>
    <div class="taskOptions">
     <label><input type="checkbox" id="taskPreview" ${attach?'checked':''}>${p.rect?tr('附上选区预览'):tr('附上画布预览')}</label>
     ${guide?`<label><input type="checkbox" id="taskGuide">${tr('附加工程约定')}</label>`:''}
     ${resume?`<label><input type="checkbox" id="freshThread">${tr('开启新会话')}</label>`:''}
    </div>
    ${reviewActions(p)}
    ${recovery?`<button class="chip" data-act="agentRecovery">${tr('查看未写回的工作副本')}</button>`:''}
    <p>${tr('使用本机 Codex 额度。')} ${!p.path?`${tr('新工程位置')}<span class="readPath">`+esc(desktop.folder()+'\\Codex')+'</span>':dirty(p)?tr('将先保存工程。'):''} ${tr('在副本中运行命令，结束后写回新版本。')}</p>`,
    `<button data-act="agentManual">${tr('手动交接')}</button>`+ok('agentStart',label))
   dialog.dataset.runDoc=p.id
   dialog.dataset.runRevision=revision
   const field=$('#taskText'),go=dialog.querySelector('[data-act=agentStart]')
   go.disabled=!task.trim()
   field.oninput=()=>{setText(p,field.value);go.disabled=!field.value.trim()}
   field.onkeydown=e=>{
    if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){e.preventDefault();go.click()}
   }
   field.setSelectionRange(task.length,task.length)
   const box=$('#freshThread')
   if(box)box.onchange=()=>go.textContent=box.checked?tr('开始创作'):label
  }catch(e){warn(e);desktop.poll()}
 }
 async function start(p){
  if(!dialog.open||dialog.dataset.runDoc!==String(p.id)||dialog.dataset.runRevision!==p.revision)return
  const model=agentModel('Codex')
  const text=$('#taskText')?.value.trim(),fresh=!!$('#freshThread')?.checked
  const attach=!!$('#taskPreview')?.checked,guide=$('#taskGuide')?.checked?read('guide',baseGuide).trim():''
  if(!text||running||p.closed||p.pending||p.checking||p.panel||p.external)return
  dialog.close()
  running=p
  const layer=p.layers.find(l=>l.id===p.sel)?.ref
  setText(p,text)
  try{
   if(!p.path||dirty(p)){
    p.preparing=true
    if(!await saveProject(p,false,p.path?null:'Codex'))return
   }
   if(dirty(p)||p.closed)throw Error(tr('画布已有新修改，请重新确认任务。'))
   Object.assign(p,{running:true,runModel:model,runState:{},lastRun:null,liveSerial:0,runText:text})
   mount(p);renderHead();if(current===p)renderStatus()
   const info=await send('agentStart',p,{text,model,fresh,layer,box:clip(p),attach,guide,liveMode:liveMode()})
   p.resumed=info.resume
   setText(p,'')
   poll(p)
  }catch(e){
   p.running=false
   p.runState={};p.lastRun={title:tr('未能开始'),detail:e.message}
   warn(e)
  }finally{
   p.preparing=false
   if(!p.running){running=null;mount(p);renderHead();if(current===p)renderStatus();desktop.poll()}
  }
 }
 async function steer(p){
  const text=p.cmd.trim()
  if(!text)return
  if(!p.runState?.steer)return toast(tr('请稍候，补充要求仍在输入框里。'))
  p.runState.steer=false
  mount(p)
  try{
   await send('agentSteer',p,{text})
   if(text===p.cmd.trim())setText(p,'')
  }catch(e){warn(e)}
 }
 async function stop(p){
  if(dialog.open)dialog.close()
  if(p.finishing||p.runState?.stopping)return
  try{await send('agentStop',p)}catch(e){warn(e)}
 }
 async function poll(p){
  let failures=0,version='',activeUntil=0
  while(p.running){
   const visible=current===p&&!document.hidden
   try{
    // If the frame cannot be transferred, keep the turn and stop control alive.
    const pixels=visible&&!p.showOriginal&&!failures
    const data=await send('agentState',p,{since:p.liveSerial,pixels},null,
     ()=>current===p&&p.running&&!p.showOriginal?p.liveFrame||null:false)
    failures=0
    const state=data.state
    if(state.rejected&&p.runState?.rejected!==state.rejected){
     setText(p,[state.rejected,p.cmd].filter(Boolean).join('\n'))
     toast(tr('补充要求未送达，已保留在输入框。'))
    }
    p.runState=state
    if(data.image){
     if(liveMode()!=='fast')activeUntil=performance.now()+500
     p.liveFrame=data.image
     p.liveSerial=data.version
     p.liveCount=data.count
     p.liveFocus=data.focus;p.liveSize=data.size
     if(current===p){paint();follow(p);renderStatus()}
    }
    if(state.ended)break
    const next=JSON.stringify(state)
    if(next!==version){version=next;mount(p)}
   }catch(e){
    if(++failures>2){p.runState={failed:true,error:e.message};break}
   }
   const delay=!visible?850:performance.now()<activeUntil?70:240
   await new Promise(resolve=>setTimeout(resolve,delay))
  }
  await finish(p)
 }
 async function finish(p){
  p.finishing=true
  const state=p.runState
  state.phase=tr('正在核对版本');state.steer=false
  mount(p)
  try{
   const data=await send('agentFinish',p)
   if(data.changed){
    p.lastAgentChange=[p.revision,data.revision]
    await display(p,data)
    p.rect=null;p.external=false
   }
   const label=state.stopping?tr('已停止'):state.failed?tr('任务中断'):data.changed?tr('已保存改稿'):tr('没有新版本')
   p.lastRun={title:label,detail:data.changed?tr('已写入工程，可在历史记录中回看或撤销。'):tr('没有收到新保存的笔迹，原画保持不变。')}
   if(state.failed&&!p.cmd)setText(p,p.runText)
   if(current===p&&!dialog.open)toast(label)
  }catch(e){
   p.lastRun={title:tr('未写回工程'),detail:e.message,recovery:true}
   if(current===p)toast(tr('未写回工程，点任务状态查看副本。'))
  }finally{
   if(current===p)photoMindTracker.clear($('#viewport'))
   releaseFrame(p.liveFrame)
   Object.assign(p,{running:false,finishing:false,liveFrame:null,liveCount:0,showOriginal:false,runText:''})
   running=null
   mount(p);repaint(p)
   rememberPreview(p)
   renderHead();desktop.poll()
  }
 }
 function handle(a,p){
  if(!p.native)return false
  if(a==='agentCompare'){
   if(p.liveFrame){p.showOriginal=!p.showOriginal;paint();follow(p);renderStatus()}
   return true
  }
  if(a==='agentManual'){
   if($('#taskText'))setText(p,$('#taskText').value)
   dialog.close();handoff(p);return true
  }
  if(a==='agentStart'){start(p);return true}
  if(a==='agentStop'){stop(p);return true}
  if(a==='taskInfo'||a==='handoff'&&p.running){showDetails(p);return true}
  if(a==='agentContinue'){dialog.close();offer(p,true);return true}
  if(a==='agentRecovery'){send(a,p).catch(warn);return true}
  if(p.running&&['resize','sizeMenu','applySize','undo','redo','play','export','save','saveAs','paintPanel','handoff','mirror','gray',
   'add','cut','placeText','duplicate','delete','name','eye','lock','toolShelf','library','bar'].includes(a)){
   toast(tr('创作期间可以查看画面或补充要求，停止后可编辑。'));return true
  }
  return false
 }
 return {mount,offer,steer,handle,busy:()=>!!running}
}
