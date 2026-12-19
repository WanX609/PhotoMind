// Only the installed, enabled plugin loads this view. The live canvas stays a
// display surface. Editing always starts with a validated native project.
export function attach(screen){
 const top=$('.liveTop'),bottom=$('.liveBottom')
 page.className='editor coEdit'+(!showSide?' hideSide':'')
 top.classList.add('options')
 bottom.classList.add('status')
 const rail=document.createElement('nav')
 rail.className='rail';rail.innerHTML=railMarkup()
 rail.inert=true
 top.after(rail)
 top.querySelector('.liveReadonly').innerHTML=icon('lock',15)+'已锁定'
 top.querySelector('.liveReadonly').title='实时绘画和同步期间，仅可查看与缩放'
 top.querySelector('[data-act^="close:"]').remove()
 top.querySelector('.line:last-of-type').remove()
 const open=$('#liveSaved')
 open.insertAdjacentHTML('beforebegin',`
  <button class="square" data-act="liveFork" id="liveFork" title="从上次保存创建独立副本" aria-label="创建副本" hidden>${icon('copy',16)}</button>
  <button class="chip" data-act="liveStop" id="liveStop" hidden>停止绘画</button>`)
 top.insertAdjacentHTML('beforeend',`<i class="line"></i>${btn('liveSide','panel','显示或隐藏面板')}`)
 screen.insertAdjacentHTML('afterend',inspectorMarkup())
 bindSideGrip()
 renderColors()
 $('#colors').inert=true
 $('#layers').innerHTML=`<div class="tabs2"><span class="active">图层</span><i class="spacer"></i>${icon('lock',15)}</div>
   <div class="stack" aria-label="实时图层"></div><div class="panelFoot"></div>`
 return update
}
function update(p,r,shown,behind,more){
 const stack=$('#layers .stack')
 if(!stack||!$('#liveStop'))return
 const stopping=r?.stopping
 const canStop=!!(r?.writer&&r.connected&&!r.stopped&&r.id>0)
 const writable=!!(r?.saved&&(!r.connected||r.stopped)&&!p.paused&&!behind&&p.shot?.id===r.id&&
    p.shot.revision===r.revision&&p.shot.generation===r.generation&&p.shot.status==='saved'&&!r.failed)
 const save=$('#liveSaved'),stop=$('#liveStop'),fork=$('#liveFork')
 fork.hidden=!r?.saved
 stop.hidden=!canStop
 stop.disabled=!!stopping
 stop.textContent=stopping?'正在停止…':'停止绘画'
 stop.title='请求当前绘画脚本交回最后保存的版本'
 const recover=!!(r?.saved&&!r.connected&&!writable&&!p.paused&&(!behind||!more||r.failed||!p.image))
 save.hidden=!writable&&!recover
 save.dataset.act=writable?'liveTake':'liveFork'
 save.querySelector('span').textContent=writable?'接手编辑':'恢复保存版'
 if(recover)fork.hidden=true
 $('.liveReadonly').hidden=writable
 $('#livePause').hidden=true
 const rows=p.shot?.layers
 const layers=rows?.length?rows:shown?.layer?[{name:shown.layer,count:null,depth:0,visible:true,active:true}]:[]
 const signature=JSON.stringify(layers.map(l=>[l.name,l.active,l.group,l.visible,l.locked,l.depth]))
 if(stack.lastSignature!==signature){
  stack.lastSignature=signature
  const offset=stack.scrollTop
  stack.innerHTML=layers.map(l=>`<div class="layer ${l.active?'selected':''} ${l.visible?'':'dim'}">
   ${icon(l.visible?'eye':'off',15)}<span class="cut" style="padding-left:${Math.min(l.depth,5)*10}px">${l.group?icon('folder',14):''}${esc(l.name)}</span>
   ${l.locked?icon('lock',13):''}<small></small></div>`).join('')
  stack.scrollTop=offset
 }
 const labels=stack.querySelectorAll('small')
 layers.forEach((l,i)=>{
  if(labels[i].count!==l.count){labels[i].count=l.count;labels[i].textContent=l.count?.toLocaleString()||''}
 })
 $('#layers .panelFoot').textContent=rows?.length?(rows.length===256?'前 256 个图层':rows.length+' 个图层'):'当前图层'
}
