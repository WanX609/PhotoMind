// Only the host reads the frame or writes a working copy. Rectangles are always
// [left, top, right, bottom] in original canvas pixels, including at high DPI.
export function compose(p,{send,ready,clip,handoff,releaseFrame}){
 const labels={within:tr('仅改框内'),protect:tr('保护区域'),note:tr('画面批注')}
 const colors={within:'#1682ef',protect:'#da4134',note:'#ecaa12'}
 const marks=p.rect?[{kind:'within',box:clip(p)}]:[]
 const layers=p.layers.filter(l=>!l.group&&!l.adjustment&&!l.locked)
 modal(tr('创建审阅副本'),`<div class="reviewEditor">
  <section><div class="reviewStage"><canvas aria-label="${tr('工程预览')}"></canvas></div>
   <p>${esc(p.name)} · ${p.w} × ${p.h} px</p>
  </section>
  <section>
   <label>${tr('编辑任务')}<textarea id="reviewTask" class="field" autofocus maxlength="2000" placeholder="${tr('希望 Agent 修改哪些地方？')}">${esc(p.cmd||'')}</textarea></label>
   <label>${tr('允许修改的图层')}<select id="reviewLayer">
    <option value="">${tr('不限图层')}</option>
    ${layers.map(l=>`<option value="${esc(l.ref)}" ${l.id===p.sel?'selected':''}>${esc(l.name)} · ${esc(l.ref)}</option>`).join('')}
   </select></label>
   <p>${tr('在预览上拖出矩形，或输入左、上、右、下边界。')}</p>
   <div class="row"><select id="reviewKind" aria-label="${tr('矩形选区')}">
    ${Object.entries(labels).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}
   </select>
   <input class="field" id="reviewBox" aria-label="${tr('矩形选区')}" placeholder="0, 0, ${p.w}, ${p.h}" maxlength="48"></div>
   <textarea class="field" id="reviewNote" maxlength="500" hidden aria-label="${labels.note}" placeholder="${labels.note}"></textarea>
   <div class="row"><button class="chip" id="reviewReset">${tr('清空')}</button><i class="spacer"></i>
    <button class="chip" id="reviewAdd">${tr('添加标记')}</button>
   </div>
   <ol class="mergeList"></ol>
   <p role="alert"></p>
  </section>
 </div>`,`<button class="primary" id="reviewCreate">${tr('创建副本')}</button>`)
 const stage=$('.reviewStage canvas'),ctx=stage.getContext('2d'),list=$('.reviewEditor ol')
 const task=$('#reviewTask'),kind=$('#reviewKind'),box=$('#reviewBox'),note=$('#reviewNote')
 const add=$('#reviewAdd'),clear=$('#reviewReset'),create=$('#reviewCreate'),alert=$('.reviewEditor [role=alert]')
 const scale=1200/Math.max(p.w,p.h)
 stage.width=Math.max(1,Math.round(p.w*scale));stage.height=Math.max(1,Math.round(p.h*scale))
 const image=document.createElement('canvas')
 image.width=stage.width;image.height=stage.height
 image.getContext('2d').drawImage(p.frame,0,0,image.width,image.height)
 onModalEnd(()=>{releaseFrame(stage);releaseFrame(image)})
 function rectangle(){
  const coords=box.value.trim().split(/[,，\s]+/)
  if(coords.length!==4||!coords.every(x=>/^\d+$/.test(x)))return
  const [l,t,r,b]=coords.map(Number)
  if(l<r&&t<b&&r<=p.w&&b<=p.h)return [l,t,r,b]
 }
 function draw(mark,index){
  const [l,t,r,b]=mark.box.map((n,i)=>n*(i%2?stage.height/p.h:stage.width/p.w))
  ctx.strokeStyle=ctx.fillStyle=colors[mark.kind]
  ctx.lineWidth=4
  ctx.strokeRect(l,t,r-l,b-t)
  ctx.globalAlpha=.14;ctx.fillRect(l,t,r-l,b-t);ctx.globalAlpha=1
  if(index===undefined)return
  const x=Math.min(l,stage.width-38),y=Math.min(t,stage.height-32)
  ctx.fillRect(x,y,38,32)
  ctx.font='bold 22px sans-serif';ctx.fillStyle='white';ctx.textAlign='center'
  ctx.fillText(index+1,x+19,y+24)
 }
 function update(){
  const area=rectangle(),pending=box.value.trim()||note.value.trim()
  ctx.clearRect(0,0,stage.width,stage.height);ctx.drawImage(image,0,0)
  marks.forEach(draw)
  if(area)draw({kind:kind.value,box:area})
  const full=kind.value!=='within'&&marks.filter(m=>m.kind===kind.value).length>=16
  add.disabled=!area||full||kind.value==='note'&&!note.value.trim()
  clear.disabled=!pending
  kind.disabled=!!note.value.trim()
  create.disabled=!!pending||!task.value.trim()||task.value.length>2000
  alert.textContent=task.value.length>2000?tr('编辑任务最多 2000 字。'):full?tr('保护区域和批注各限 16 个。'):
    pending?tr('请先添加或清空当前标记。'):''
 }
 function render(){
  list.innerHTML=marks.map(({kind,box,text},i)=>`<li>
   <button class="chip" data-remove="${i}" aria-label="${tr('移除')} ${i+1}">×</button>
   <b>${labels[kind]}</b>　${box.join(', ')} ${esc(text||'')}</li>`).join('')
  update()
 }
 function reset(){
  box.value=note.value=''
  note.hidden=kind.value!=='note'
  update()
 }
 list.onclick=e=>{
  const button=e.target.closest('[data-remove]')
  if(button){marks.splice(+button.dataset.remove,1);render()}
 }
 add.onclick=()=>{
  if(add.disabled)return
  const mark={kind:kind.value,box:rectangle()}
  if(mark.kind==='note')mark.text=note.value.trim()
  const i=mark.kind==='within'?marks.findIndex(m=>m.kind==='within'):-1
  if(i>=0)marks[i]=mark
  else marks.push(mark)
  reset();render()
 }
 clear.onclick=reset
 kind.onchange=()=>{
  note.hidden=kind.value!=='note'
  if(note.hidden)note.value=''
  update()
 }
 box.oninput=note.oninput=task.oninput=update
 box.onkeydown=e=>{if(e.key==='Enter'){e.stopPropagation();e.preventDefault();add.click()}}
 const point=e=>{
  const rect=stage.getBoundingClientRect()
  return [clamp(Math.round((e.clientX-rect.left)*p.w/rect.width),0,p.w),
   clamp(Math.round((e.clientY-rect.top)*p.h/rect.height),0,p.h)]
 }
 let drag
 stage.onpointerdown=e=>{
  if(e.button||drag)return
  stage.setPointerCapture(e.pointerId)
  drag={start:point(e),id:e.pointerId}
 }
 stage.onpointermove=stage.onpointerup=e=>{
  if(drag?.id!==e.pointerId)return
  const [l,t]=drag.start,[r,b]=point(e)
  if(l!==r&&t!==b)box.value=[Math.min(l,r),Math.min(t,b),Math.max(l,r),Math.max(t,b)].join(', ')
  if(e.type==='pointerup')drag=null
  update()
 }
 stage.onlostpointercapture=()=>{drag=null}
 create.onclick=async()=>{
  if(create.disabled)return
  if(!ready()){alert.textContent=tr('画面已变化，请重新确认任务。');return}
  const layer=$('#reviewLayer').value
  const body={base:p.revision,task:task.value.trim(),layers:layer?[layer]:[],
   within:marks.find(m=>m.kind==='within')?.box||null,
   protect:marks.filter(m=>m.kind==='protect').map(m=>m.box),
   notes:marks.filter(m=>m.kind==='note').map(({box,text})=>({box,text}))}
  const editor=$('.reviewEditor')
  editor.inert=create.disabled=true
  alert.textContent=tr('正在处理…')
  try{
   const draft=await send('reviewDraft',p,body)
   if(!editor.isConnected||!dialog.open||!ready()){
    if(editor.isConnected)dialog.close()
    toast(tr('已保存 ·')+' '+draft.project)
    return
   }
   handoff(p,draft)
  }catch(error){
   editor.inert=create.disabled=false
   alert.textContent=error.message||String(error)
  }
 }
 if(marks.length)kind.value='protect'
 render()
}

export function summary(report){
 const reasons={layer:tr('改动了未指定的图层'),structure:tr('图层结构已变化'),
  outside:tr('改动超出选区'),protected:tr('保护区域已变化'),masked:tr('图层属性或蒙版已变化'),
  settings:tr('工程设置已变化'),tags:tr('工程标签已变化'),locked:tr('改动了锁定图层')}
 const count=report.pixels.count
 const items=[
  ...report.violations.map(code=>'⚠ '+(Object.hasOwn(reasons,code)?reasons[code]:code)),
  report.task,
  tr('允许修改的图层')+' · '+(report.allowed.join(', ')||tr('不限图层')),
  ...(report.within?[tr('仅改框内')+' ['+report.within.join(', ')+']']:[]),
  ...report.protect.map(box=>tr('保护区域')+' ['+box.join(', ')+']'),
  tr('副本保存了 {0} 步，改变了 {1} 个像素。',report.steps,count?.toLocaleString(uiLanguage.locale)??'—'),
  ...report.layers.map(l=>[l.name,l.id,l.removed?tr('移除'):tr('绘制动作')+' Δ '+l.marks_delta].join(' · ')),
  ...report.notes.map(n=>tr('画面批注')+' ['+n.box.join(', ')+'] '+n.text)
 ]
 return items.map(item=>`<li>${esc(item)}</li>`).join('')
}
