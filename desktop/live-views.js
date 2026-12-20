import {createViewWorker} from './view-worker.js'

// Components and commands belong to the host. A view describes them as data.
// The worker receives neither DOM access nor an RPC connection to PhotoMind.
const bounded=(v,max=80)=>{
 if(typeof v!=='string'||v.length>max)throw Error('Invalid label')
 return v
}
const glyph=(key,size)=>['folder','lock','eye','off','copy','pen','file','layers'].includes(key)?icon(key,size):''
const matches=(p,r)=>!!(r&&p.shot?.id===r.id&&p.shot.revision===r.revision&&p.shot.generation===r.generation)
function eventFor(pack,p,r,behind,more){
 const shot=p.shot,inspect=pack.permissions.includes('live.layers')
 return {
  live:{connected:!!r?.connected,saved:!!r?.saved,stopping:!!r?.stopping,stopped:!!r?.stopped,
   writable:!!(r?.writer&&r.id>0),failed:!!r?.failed},
  frame:{current:matches(p,r),visible:!!p.image,saved:shot?.status==='saved',count:shot?.count||0,
   ...(inspect?{layer:shot?.layer||r?.layer,layers:shot?.layers}:{})},
  paused:!!p.paused,behind:!!behind,more:!!more
 }
}

// Keep authorization and final revision checks independent of view policy.
function stop(row,grant,alive,refresh){
 if(!row?.writer||row.stopped||!row.connected||!row.saved)return
 // A producer can keep saving while the confirmation dialog is open.
 modal(tr('停止「{0}」本轮绘画？',row.name),
  `<p>${tr('保留停止时最后一次成功保存的版本，未保存的笔触会丢失。')}</p><p>${tr('只停止当前画布的写入，其他会话和程序会继续运行。')}</p>`,
  ok('liveStopConfirm',tr('停止绘画')))
 const button=dialog.querySelector('[data-act=liveStopConfirm]')
 button.onclick=async e=>{
  e.stopPropagation()
  if(!button.isConnected||!dialog.open)return
  if(!alive()){dialog.close();return}
  button.disabled=true
  try{
   await desktop.send('liveStop',null,{session:row.id,writer:row.writer,grant})
   if(button.isConnected)dialog.close()
   refresh()
  }catch(error){button.disabled=false;toast(error.message)}
 }
}
async function open(p,row,grant,copy,replace,behind){
 if(!row?.saved||p.taking)return
 if(!copy&&(row.connected&&!row.stopped||p.paused||behind||row.failed||!matches(p,row)||p.shot.status!=='saved'))return
 p.taking=true
 try{
  const args={session:row.id,grant,replace,revision:row.revision,generation:row.generation}
  const opened=await desktop.open(copy?'liveFork':'liveOpen',args,copy?{}:{path:row.path,preview:p.image})
  if(!replace||!opened?.native)return
  await opened.queue
  if(opened.closed||!tabs.includes(p)||!tabs.includes(opened)||opened.revision!==row.revision||
     dirty(opened)||opened.writer||opened.checking||opened.external)return
  tabs.splice(tabs.indexOf(opened),1)
  tabs.splice(tabs.indexOf(p),0,opened)
  if(p.returnTo!==opened.id)opened.returnTo=p.returnTo
  closeTab(p.id)
  renderHead()
 }finally{p.taking=false}
}

// The original signed collaboration worker predates locale-aware views.
// Translate only its fixed chrome. Never look up user layer names or details.
const chromeText=pack=>pack.id==='photomind.collaboration'?tr:value=>value
function drawTree(pack,panel){
 const stack=$('#layers .stack'),rows=panel.rows
 if(!Array.isArray(rows)||rows.length>256)throw Error('Invalid tree')
 const local=chromeText(pack),title=local(bounded(panel.title))
 $('#layers .tabs2 span').textContent=title
 stack.setAttribute('aria-label',title)
 const signature=JSON.stringify(rows.map(l=>[l.text,l.selected,l.group,l.muted,l.lock,l.depth,l.icon]))
 if(stack.lastSignature!==signature){
  const offset=stack.scrollTop
  stack.innerHTML=rows.map(l=>`<div class="layer ${l.selected?'selected':''} ${l.muted?'dim':''}">
   ${glyph(l.icon,15)}<span class="cut" style="padding-left:${clamp(Number(l.depth)||0,0,5)*10}px">${l.group?icon('folder',14):''}${esc(bounded(l.text,256))}</span>
   ${l.lock?icon('lock',13):''}<small></small></div>`).join('')
  stack.scrollTop=offset
  stack.lastSignature=signature
 }
 const labels=stack.querySelectorAll('small')
 rows.forEach((row,i)=>{
  const detail=bounded(row.detail||'',32)
  if(labels[i].textContent!==detail)labels[i].textContent=detail
 })
 const footer=$('#layers .panelFoot'),raw=bounded(panel.footer||'')
 const count=pack.id==='photomind.collaboration'&&raw.match(/^(\d+) 个图层$/)
 const text=count?tr('{0} 个图层',Number(count[1])):local(raw)
 if(footer.textContent!==text)footer.textContent=text
}

function editor(stage,pack){
 const top=$('.liveTop'),bottom=$('.liveBottom')
 const rail=document.createElement('nav'),actions=document.createElement('div')
 rail.className='rail';rail.innerHTML=railMarkup();rail.inert=true
 actions.className='row viewActions'
 actions.dataset.view=pack.id
 top.after(rail)
 top.append(actions)
 actions.insertAdjacentHTML('afterend','<i class="line viewDivider"></i>'+btn('side','panel',tr('显示或隐藏面板')))
 stage.insertAdjacentHTML('afterend',inspectorMarkup())
 page.className='editor extensionView'+(!showSide?' hideSide':'')
 page.classList.toggle('viewControls',pack.permissions.includes('project.open'))
 top.classList.add('options');bottom.classList.add('status')
 bindSideGrip()
 renderColors()
 $('#colors').inert=true
 $('#layers').innerHTML='<div class="tabs2"><span class="active"></span><i class="spacer"></i>'+icon('lock',15)+'</div><div class="stack"></div><div class="panelFoot"></div>'
 layout()
 return actions
}

function controls(pack,model,actions,invoke){
 const local=chromeText(pack)
 // A read-only community view cannot hide or relabel host protections.
 if(pack.permissions.includes('project.open')){
  const badge=$('.liveReadonly'),label=local(bounded(model.badge||'',18))
  if(badge.textContent!==label)badge.innerHTML=label?icon('lock',15)+esc(label):''
  badge.hidden=!label
  badge.title=local(bounded(model.hint||''))
 }
 if(!Array.isArray(model.actions)||model.actions.length>3)throw Error('Invalid toolbar')
 const signature=JSON.stringify(model.actions)
 if(actions.lastSignature===signature)return
 const seen=new Set()
 const buttons=model.actions.map(item=>{
  if(!pack.permissions.includes(item.command)||!['project.open','project.copy','live.stop'].includes(item.command)||
     seen.has(item.command))throw Error('Command not granted')
  seen.add(item.command)
  const button=document.createElement('button')
  button.className=item.compact?'square':item.primary?'primary':'chip'
  button.dataset.viewAction=item.command
  const label=local(bounded(item.label,38))
  button.title=item.title?local(bounded(item.title)):label
  button.setAttribute('aria-label',label)
  button.innerHTML=glyph(item.icon,16)+(item.compact?'':'<span>'+esc(label)+'</span>')
  button.disabled=!!item.disabled
  button.onclick=()=>invoke(item.command,item.replace===true)
  return button
 })
 actions.replaceChildren(...buttons)
 actions.lastSignature=signature
}

export function mountViews(p,stage,{latest,refresh}){
 let disposed=false,inspectGrant='',transport=true,workspace=false
 const handles=[]
 const alive=()=>!disposed&&current===p&&stage.isConnected
 for(const pack of desktop.plugins.views){
  const main=pack.view==='live.workspace'
  let active=true,actions,chip,previous
  if(!main){
   chip=document.createElement('span')
   chip.className='viewStat cut'
   chip.dataset.view=pack.id;chip.title=pack.name
   $('.liveZoom').append(chip)
  }
  const worker=createViewWorker(pack,grant=>{
   if(!alive())return
   if(pack.permissions.includes('live.layers')){inspectGrant=grant;refresh()}
  },(model,grant)=>{
   if(!alive())return
   if(!main){
    if(Object.keys(model).length!==1)throw Error('Expected a text-only status')
    const text=bounded(model.text,60)
    if(chip.textContent!==text)chip.textContent=text
    return
   }
   if(model.layout!=='editor')throw Error('Unsupported layout')
   if(!actions){
    workspace=true
    actions=editor(stage,pack)
   }
   const before=transport
   transport=!pack.permissions.includes('project.open')||model.transport!==false
   if(!transport&&p.paused){p.paused=false;refresh()}
   if(before!==transport)$('#livePause').hidden=!transport||!p.image
   controls(pack,model,actions,(cmd,replace)=>{
    if(!alive()||!active)return
    const {row,behind}=latest()
    if(!row||row.id!==p.target)return
    if(cmd==='live.stop')stop(row,grant,()=>alive()&&active,refresh)
    else open(p,row,grant,cmd==='project.copy',cmd==='project.open'&&replace,behind).catch(e=>toast(e.message))
   })
   drawTree(pack,model.panel)
  },reason=>{
   active=false
   chip?.remove()
   if(!alive())return
   if(main){
    inspectGrant=''
    if(workspace){
     transport=true
     page.className='livePage'
     $('.liveTop').classList.remove('options')
     $('.liveBottom').classList.remove('status')
     for(const node of $$('.viewActions,.viewDivider,.liveTop [data-act=side],.rail,#side,#sideGrip'))node.remove()
     const badge=$('.liveReadonly')
     badge.hidden=false;badge.title='';badge.innerHTML=icon('eye',15)+tr('只读')
     layout()
    }
    refresh()
   }
   toast(pack.name+' · '+reason)
  })
  handles.push({dispose:worker.dispose,update(r,behind,more){
   if(!active)return
   // Ignore age-only heartbeats. Never clone pixels or project content.
   const key=[p.version,p.paused,r?.id,r?.connected,r?.stopped,r?.stopping,r?.failed,r?.saved,
    !!r?.writer,r?.revision,r?.generation,behind,more].join('|')
   if(previous===key)return
   previous=key
   worker.update(eventFor(pack,p,r,behind,more))
  }})
 }
 return {
  get inspectGrant(){return inspectGrant},
  get transport(){return transport},
  update:(r,behind,more)=>{for(const h of handles)h.update(r,behind,more)},
  dispose(){disposed=true;for(const h of handles)h.dispose()}
 }
}
