// Only load the comparison UI after the first explicit request.
const comparison=()=>`<div class="compareStage">
 <canvas class="after"></canvas><canvas class="before"></canvas><div class="divider"></div>
 <span class="notice" role="status"></span>
 <input aria-label="${tr('左右拖动比较两个版本')}" type="range" min="0" max="100" value="50">
</div>`
function divider(stage){
 const slider=stage.querySelector('input')
 slider.oninput=()=>stage.style.setProperty('--split',slider.value+'%')
 slider.oninput()
 return slider
}

// The only path to disk is the host's native file picker. A cancelled review
// owns no document changes. Adoption reuses the exact pixels reviewed here.
export async function receive(p,{send,mutate,releaseFrame,review},reference=false){
 const title=review?tr('审阅 Agent 改稿'):reference?tr('参考图校色'):tr('接收外部改稿'),base=p.revision
 let data=await send('receiveStart',p,review?{review:true,base}:{reference})
 if(!data)return
 const active=()=>p===current&&!p.closed&&base===p.revision&&(!review||review.ready())
 const release=review=>{
  if(review?.image&&review.image!==p.frame)releaseFrame(review.image)
  if(p.closed)return
  if(review?.ticket)send('discard',p,{ticket:review.ticket}).catch(()=>{})
  else if(review?.working)send('receiveCancel',p).catch(()=>{})
 }
 if(!active()||dialog.open){release(data);return}
 modal(title,`<div class="checkingLayers"><p role="status">${reference?tr('正在比较颜色…'):tr('正在核对图层…')}</p><progress max="100"></progress></div>
   <div class="actions"><button data-act="dismiss">${tr('取消')}</button></div>`)
 const meter=dialog.querySelector('progress')
 const loading=()=>meter.isConnected&&dialog.open&&active()
 let pending=true
 onModalEnd(()=>{if(pending)release(data)})
 try{
  while(loading()&&data.working){
   if(data.percent)meter.value=data.percent
   await new Promise(resolve=>setTimeout(resolve,90))
   if(!loading())break
   data=await send('receivePoll',p,{},null,()=>loading()?null:false)
  }
 }catch(error){
  if(!loading())return
  dialog.close()
  throw error
 }
 pending=false
 if(!loading()){
  release(data)
  if(meter.isConnected&&dialog.open)dialog.close()
  return
 }
 const {report,file,ticket,image}=data
 const counts=report.counts??{}
 const warnings=(report.warnings??[]).map(w=>`<li>${esc(tr(w))}</li>`).join('')
 const blocked=review&&report.violations.length>0
 if(!ticket&&!(blocked&&image)){
  if(reference){
   dialog.close()
   toast(report.reason==='no_editable_paint'?tr('没有可校色的原生笔迹，已保留原稿。'):tr('色差没有减小，已保留原稿。'))
   return
  }
  if(warnings)modal(title,`<p>${tr('图层与当前工程一致')}</p><ul class="mergeList">${warnings}</ul>`)
  else{dialog.close();toast(tr('图层与当前工程一致'))}
  return
 }
 const labels={patched:tr('局部修改'),added:tr('新增'),metadata:tr('属性变化'),replaced:tr('替换'),removed:tr('移除')}
 const changes=review?review.summary(report):reference
  ?`<li><strong>${tr('平均色差')} · ΔE76　${report.before.mean_de76.toFixed(2)} → ${report.candidate.mean_de76.toFixed(2)}</strong></li><li>${tr('仅调整可编辑的原生笔迹，保留外部图层。')}</li>`
  :Object.entries(labels).filter(([key])=>counts[key]).map(([key,name])=>
   `<li><strong>${name} · ${counts[key]}</strong>　${report[key].map(esc).join(' · ')}${counts[key]>report[key].length?'…':''}</li>`).join('')
 const risky=counts.removed||counts.replaced
 modal(title,`<div class="layerReview">
   ${comparison()}
   <div class="compareLegend row"><span class="cut">${tr('当前画面')}</span><i class="spacer"></i><span class="cut">${reference?tr('校色预览'):esc(file)}</span></div>
   <ul class="mergeList">${changes}${warnings}</ul>
   <p>${blocked?tr('改稿超出约定范围，无法采用。原稿和副本均已保留。'):risky?tr('被替换或移除的图层仍保留在上一版本。'):tr('改稿将作为一个新版本，可一步撤销。')}</p>
   ${blocked?`<div class="actions"><button data-act="dismiss">${tr('关闭')}</button></div>`:''}
  </div>`,blocked?'':`<button class="primary" type="button" data-receive>${tr('采用改稿')}</button>`)
 const stage=dialog.querySelector('.compareStage'),before=stage.querySelector('.before')
 const ratio=Math.min(1,1600/Math.max(p.w,p.h))
 before.width=Math.max(1,Math.round(p.w*ratio));before.height=Math.max(1,Math.round(p.h*ratio))
 before.getContext('2d').drawImage(p.frame,0,0,before.width,before.height)
 stage.querySelector('.after').replaceWith(image)
 divider(stage)
 let accepting=false
 onModalEnd(()=>{
  releaseFrame(before)
  if(!accepting)release(data)
 })
 if(blocked)return
 dialog.querySelector('[data-receive]').onclick=async()=>{
  if(accepting||!dialog.open)return
  if(!active()||p.pending||p.running||p.preparing||p.writer||p.checking||p.panel){
   dialog.close();toast(tr('试画已过期，请重新预览'));return
  }
  accepting=true
  dialog.close()
  const result=await mutate(p,'adopt',{ticket,base},null,image)
  if(!result){release(data);return}
  p.rect=null
  if(review)p.lastAgentChange=[base,result.revision]
  if(p===current)toast(tr('已采用'))
 }
}

export async function browse(p,{send,historyFrame,mutate,open,releaseFrame},target,compareRun){
 const base=p.revision
 const run=compareRun?p.lastAgentChange:null
 const right=run?.[1]||base
 let wanted=run?.[0]||target||p.history[p.index-1]?.revision||base
 const stamp=new Intl.DateTimeFormat(uiLanguage.locale,{year:'numeric',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'})
 const format=t=>{const d=new Date(t);return isNaN(d)?'':stamp.format(d)}
 modal(run?tr('本轮改稿对比'):tr('工程版本'),`
  <div class="versions">
   <aside>
    <div class="versionPages row"><b>${tr('全部版本')}</b><i class="spacer"></i>
     <button type="button" data-page="-1" title="${tr('较新的版本')}" aria-label="${tr('较新的版本')}">‹</button>
     <button type="button" data-page="1" title="${tr('较早的版本')}" aria-label="${tr('较早的版本')}">›</button></div>
    <div class="versionItems"></div>
   </aside>
   <section>
    <div class="versionTitle row"><input maxlength="80" aria-label="${tr('版本名称')}" placeholder="${tr('版本名称')}">
     <button type="button" data-op="name">${tr('命名')}</button><i class="spacer"></i><small></small></div>
    ${comparison()}
    <div class="compareLegend row"><span class="cut"></span><i class="spacer"></i><span class="cut"></span></div>
   </section>
  </div>
  <div class="actions versionActions"><span role="status"></span><i class="spacer"></i>
   <button type="button" data-op="fork">${icon('copy',15)}${tr('从此版本创建副本')}</button>
   <button class="primary" type="button" data-op="restore" title="${tr('添加一个恢复版本，保留之后的所有改稿')}">${tr('恢复为新版本')}</button>
  </div>`)
 const root=$('.versions'),q=sel=>dialog.querySelector(sel)
 const items=q('.versionItems'),stage=q('.compareStage'),slider=divider(stage)
 const before=q('.before'),after=q('.after'),input=q('.versionTitle input')
 const name=q('[data-op="name"]'),fork=q('[data-op="fork"]'),restore=q('[data-op="restore"]')
 const note=q('.versionActions span'),notice=q('.compareStage .notice')
 let page,selected,busy=false,ready=false,epoch=0,loading=false
 const alive=()=>dialog.open&&root.isConnected&&p===current&&p.revision===base&&!p.closed
 const fail=e=>{if(alive())note.textContent=e.message||String(e)}
 onModalEnd(()=>{++epoch;releaseFrame(before);releaseFrame(after)})
 const update=()=>{
  const locked=!!(busy||loading||!selected||p.writer||p.checking)
  input.disabled=locked
  name.disabled=locked||input.value.trim()===(selected?.name||'')
  restore.disabled=locked||wanted===base
  fork.disabled=!selected||busy||loading
  if(p.writer||p.checking)note.textContent=tr('已锁定')
  if(!page)return
  q('[data-page="-1"]').disabled=busy||loading||!page.offset
  q('[data-page="1"]').disabled=busy||loading||page.offset+page.items.length>=page.total
 }
 async function render(){
  const ticket=++epoch,valid=()=>alive()&&ticket===epoch
  const single=wanted===right
  before.hidden=true
  stage.classList.add('pending')
  notice.textContent=tr('正在载入…')
  try{
   if(!ready){
    if(right===base){
     const k=Math.min(1,1440/Math.max(p.w,p.h))
     after.width=Math.max(1,Math.round(p.w*k));after.height=Math.max(1,Math.round(p.h*k))
     after.getContext('2d').drawImage(p.frame,0,0,after.width,after.height)
    }else await historyFrame(p,after,right,valid)
    if(!valid())return
    ready=true
   }
   if(!single)await historyFrame(p,before,wanted,valid)
   if(!valid())return
   before.hidden=single
   slider.disabled=single
   stage.classList.toggle('single',single)
   stage.classList.remove('pending')
   notice.textContent=''
  }catch(e){
   if(valid()){notice.textContent=tr('无法显示此版本');fail(e)}
  }
 }
 function choose(record){
  if(!record||busy||loading)return
  wanted=record.revision;selected=record
  note.textContent=''
  for(const row of items.children)row.setAttribute('aria-pressed',String(row.dataset.key===wanted))
  input.value=record.name||''
  input.placeholder=record.title||tr('版本名称')
  input.title=record.title
  q('.versionTitle small').textContent=record.size.join(' × ')+' px'
  q('.compareLegend span').textContent=run&&wanted===run[0]?tr('改稿前'):record.title
  q('.compareLegend span:last-child').textContent=run?tr('改稿后'):tr('当前画面')
  update();render()
 }
 async function load(body){
  loading=true;update()
  try{
   const result=await send('versionPage',p,body)
   if(!alive())return
   page=result
   items.innerHTML=page.items.map(entry=>`<button type="button" data-key="${esc(entry.revision)}"
     title="${esc(entry.title)}"><b class="cut">${esc(entry.title)}</b><small>
     ${entry.revision===base?tr('当前 ·'):''}#${entry.count} · ${esc(format(entry.time))}</small></button>`).join('')
   for(const [i,row] of Array.from(items.children).entries())row.onclick=()=>choose(page.items[i])
   loading=false
   choose(page.items.find(r=>r.revision===body.focus)||page.items[0])
   items.querySelector('[aria-pressed="true"]')?.scrollIntoView({block:'nearest'})
  }catch(e){fail(e)}
  finally{loading=false;update()}
 }
 for(const b of q('.versionPages').querySelectorAll('button')){
  b.onclick=()=>load({offset:Math.max(0,page.offset+(+b.dataset.page)*60)})
 }
 input.oninput=update
 input.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();name.click()}}
 name.onclick=async()=>{
  if(!alive()||name.disabled)return
  busy=true;update()
  const result=await mutate(p,'navigate',{revision:wanted,mode:'name',name:input.value.trim()})
  busy=false
  if(!alive())return
  if(!result){note.textContent=tr('命名失败，请重试');update();return}
  const entry=result.history.find(h=>h.revision===wanted)
  selected.name=input.value.trim()
  if(!selected.name&&!entry){await load({focus:wanted});return}
  selected.title=entry?.label||selected.name
  const row=items.querySelector('[aria-pressed="true"]')
  row.title=row.querySelector('b').textContent=selected.title
  input.placeholder=selected.title
  if(!run)q('.compareLegend span').textContent=selected.title
  update();note.textContent=selected.name?tr('已命名，随工程保存'):tr('已恢复原操作名称')
 }
 fork.onclick=()=>{
  if(!alive()||fork.disabled)return
  dialog.close()
  open('versionCopy',{source:p.id,base,revision:wanted},{title:tr('{0} · 版本 {1}',p.name,selected.count)})
 }
 restore.onclick=async()=>{
  if(!alive()||restore.disabled)return
  dialog.close()
  const result=await mutate(p,'navigate',{mode:'restore',revision:wanted})
  if(result&&current===p)toast(tr('已恢复为新版本，后续改稿仍在全部版本中'))
 }
 await load({focus:wanted})
}
