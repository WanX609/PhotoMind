'use strict'

globalThis.createExportUI=({send,formatExport,videoStart,getItems})=>{
 let active=null,entries=[],again=null
 const valid=['png','jpg','webp','tiff','ora','psd','psd8','bundle','mp4']
 const title=fmt=>({psd8:tr('PSD 8 位'),bundle:tr('Photoshop 交付包'),jpg:'JPEG'})[fmt]||fmt.toUpperCase()
 function readPreset(key){
  try{return JSON.parse(read(key,'null'))||{}}catch{return {}}
 }
 function last(){
  const settings=readPreset('lastExport')
  return valid.includes(settings.format)?settings:{format:'png'}
 }
 function remember(format,params={}){
  save('lastExport',JSON.stringify({format,...params}))
  if(format==='mp4')save('lastVideo',JSON.stringify(params))
 }
 function quick(p){
  const options=last()
  if(options.format==='mp4')videoStart(p,options)
  else formatExport(p,options.format,null,{...options,quick:true})
 }
 function actions(){
  return `<button data-receipt="open">${tr('打开文件')}</button><button data-receipt="folder" class="movieFolder">${tr('打开文件夹')}</button>`+
    `<button data-receipt="copy">${tr('复制路径')}</button>`
 }
 function bind(el,row,p){
  for(const b of el.querySelectorAll('[data-receipt]')){
   b.onclick=async()=>{
    try{
     await send('receipt',p,{action:b.dataset.receipt,id:row.id})
     if(b.dataset.receipt==='copy'){
      b.textContent=tr('已复制')
      setTimeout(()=>b.textContent=tr('复制路径'),1300)
     }
    }catch(e){modal(tr('无法打开导出记录'),'<div class="readPath">'+esc(e.message)+'</div>')}
   }
  }
 }
 function complete(row,p,id='exportComplete'){
  if(!row)return
  document.getElementById(id)?.remove()
  const notice=document.createElement('aside')
  notice.id=id
  notice.className='outcome'
  notice.innerHTML=`<div class="row" role="status"><span class="cut"></span><i class="spacer"></i><button class="square" aria-label="${tr('关闭')}">`+icon('close',14)+'</button></div><div class="row">'+actions(row)+'</div>'
  const label=notice.querySelector('span')
  label.textContent=tr('已导出 ·')+' '+row.output.split(/[\\/]/).pop()
  label.title=row.output
  notice.querySelector('.square').onclick=()=>notice.remove()
  bind(notice,row,p)
  document.body.append(notice)
  let timer
  const start=()=>{clearTimeout(timer);timer=setTimeout(()=>{if(!notice.matches(':hover,:focus-within'))notice.remove()},11000)}
  notice.onmouseleave=notice.onfocusout=start;start()
 }
 async function history(p){
  modal(tr('导出历史'),`<div id="historyOutputs" class="rescueList">${tr('正在读取…')}</div>`)
  const box=$('#historyOutputs')
  try{
   const rows=await send('receipt',p,{action:'list'})
   if(!box.isConnected)return
   box.innerHTML=rows.length?'':tr('还没有导出记录')
   for(const row of rows){
    const section=document.createElement('section')
    section.innerHTML='<strong>'+esc(title(row.format))+'</strong>　<small>'+new Date(row.time).toLocaleString(uiLanguage.locale,{hour12:false})+'</small><div class="readPath">'+esc(row.output)+'</div><div class="row">'+actions(row)+'</div>'
    bind(section,row,p)
    box.append(section)
   }
  }catch(e){box.textContent=e.message}
 }
 function panel(){
  return `<div class="outputBar"><button class="chip" data-act="quickExport" title="${tr('保存到默认导出位置，自动避免覆盖')}">${tr('快速导出 {0}',title(last().format))}</button><i class="spacer"></i><button data-act="imageOptions">${tr('尺寸与预设…')}</button><button data-act="exportHistory">${tr('历史')}</button></div>`+
   '<div class="readPath destination"></div>'
 }
 function destination(p){
  const target=dialog.querySelector('.destination')
  if(target)send('locations',p,{action:'status'}).then(state=>{
   if(target.isConnected)target.textContent=state.exports
  }).catch(e=>target.textContent=e.message)
 }
 function options(p){
  modal(tr('导出图像'),'<div class="moviePreview"><canvas></canvas></div>'+
   `<div class="movieOptions"><label>${tr('预设')}<select id="outputPreset"><option value="original">${tr('高清展示 · 原尺寸')}</option><option value="social">${tr('社交分享 · 长边 2048 以内')}</option><option value="custom">${tr('自定义')}</option></select></label>`+
   `<label>${tr('格式')}<select id="outputFormat"><option value="png">PNG</option><option value="jpg">JPEG</option><option value="webp">WebP</option><option value="tiff">TIFF</option></select></label></div>`+
   '<div class="outputSize">'+input('outputW',tr('宽度 (px)'),p.w,'number','min="1" max="8192" required')+icon('link',15)+input('outputH',tr('高度 (px)'),p.h,'number','min="1" max="8192" required')+'</div>'+
   '<p id="outputSummary"></p><div class="readPath destination"></div>',ok('customExport',tr('导出…')))
  const canvas=$('.moviePreview canvas'),width=$('#outputW'),height=$('#outputH'),summary=$('#outputSummary')
  const format=$('#outputFormat'),preset=$('#outputPreset'),submit=dialog.querySelector('[data-act=customExport]')
  const scale=Math.min(1,768/p.w,280/p.h)
  canvas.width=Math.max(1,Math.round(p.w*scale));canvas.height=Math.max(1,Math.round(p.h*scale))
  let ticket=0
  function sync(){
   const w=+width.value,h=+height.value,fmt=format.value,seq=++ticket
   submit.disabled=!validDimensions(w,h)
   if(submit.disabled){summary.textContent=tr('单边 1–8192 像素，总计不超过 1600 万像素');return}
   const ctx=canvas.getContext('2d')
   ctx.clearRect(0,0,canvas.width,canvas.height)
   if(fmt==='jpg'){ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height)}
   ctx.drawImage(p.frame,0,0,canvas.width,canvas.height)
   const text=w+' × '+h+' px · sRGB · '+(fmt==='jpg'?tr('白底'):tr('保留透明度'))+' '+tr('· 合成图像')
   summary.textContent=text
   const bytes=n=>n<1048576?Math.ceil(n/1024)+' KB':(n/1048576).toFixed(1)+' MB'
   if(fmt==='tiff'||fmt==='webp'){
    summary.textContent=text+' '+tr('· 未压缩')+' '+bytes(w*h*4)
    return
   }
   canvas.toBlob(blob=>{
    if(seq!==ticket||!blob)return
    summary.textContent=text+' '+tr('· 估计')+' '+bytes(Math.max(128,blob.size*(w*h)/(canvas.width*canvas.height)))
   },fmt==='jpg'?'image/jpeg':'image/png',.95)
  }
  function validDimensions(w,h){return Number.isInteger(w)&&Number.isInteger(h)&&w>=1&&h>=1&&w<=8192&&h<=8192&&w*h<=16000000}
  preset.onchange=()=>{
   const s=preset.value==='social'?Math.min(1,2048/Math.max(p.w,p.h)):1
   if(preset.value!=='custom'){
    width.value=Math.max(1,Math.round(p.w*s));height.value=Math.max(1,Math.round(p.h*s))
    format.value=preset.value==='social'?'jpg':'png'
   }
   sync()
  }
  width.oninput=()=>{preset.value='custom';height.value=Math.max(1,Math.round(+width.value*p.h/p.w));sync()}
  height.oninput=()=>{preset.value='custom';width.value=Math.max(1,Math.round(+height.value*p.w/p.h));sync()}
  format.onchange=sync;sync();destination(p)
 }
 function batch(){
  const query=current.kind==='directory'?current.query.trim().toLowerCase():''
  entries=getItems().filter(r=>!r.missing&&(!query||r.path.toLowerCase().includes(query)))
  modal(tr('批量导出'),`<div class="row"><label class="batchTick"><input type="checkbox" id="allFiles">${tr('全选')}</label><i class="spacer"></i>`+
   `<select id="batchFormat" aria-label="${tr('导出格式')}"><option value="png">PNG</option><option value="jpg">${tr('JPEG · 白底')}</option><option value="webp">WebP</option><option value="tiff">TIFF</option><option value="psd">${tr('PSD · 仅无损分层')}</option><option value="ora">${tr('OpenRaster · 仅无损分层')}</option></select></div>`+
   `<p>${tr('使用各工程的磁盘保存版和默认导出位置，同名文件自动编号。无法保留分层时跳过。')}</p>`+
   '<div class="rescueList batchFiles">'+entries.map((r,i)=>'<label class="batchTick"><input type="checkbox" value="'+i+'"><span>'+esc(r.name)+'<small class="readPath">'+esc(r.path)+'</small></span></label>').join('')+'</div>',ok('batchStart',tr('导出')))
  const all=$('#allFiles'),ticks=$$('.batchFiles input'),go=dialog.querySelector('[data-act=batchStart]')
  const count=()=>{
   const n=ticks.filter(b=>b.checked).length
   all.indeterminate=!!n&&n!==ticks.length;all.checked=n>0&&n===ticks.length
   go.disabled=n===0;go.textContent=tr('导出 {0} 项',n)
  }
  all.onchange=()=>{for(const b of ticks)b.checked=all.checked;count()}
  $('.batchFiles').onchange=count;count()
 }
 async function runJob(p,items,start){
  if(active)throw Error(tr('请先等待当前导出完成。'))
  const task=active={p,stop:false}
  const notice=document.createElement('aside')
  notice.className='outcome';notice.id='imageProgress'
  notice.innerHTML=`<div class="row"><span class="cut"></span><i class="spacer"></i><button>${tr('取消')}</button></div><progress max="100"></progress>`
  const timer=setTimeout(()=>document.body.append(notice),220)
  const progress=notice.querySelector('progress'),cancel=notice.querySelector('button')
  cancel.onclick=()=>{task.stop=true;cancel.disabled=true;cancel.textContent=tr('取消中…')}
  const failed=[],results=[]
  try{
   for(const [i,row] of items.entries()){
    if(task.stop)break
    notice.querySelector('span').textContent=tr('正在导出 {0} / {1}',i+1,items.length)+' · '+row.name
    try{
     let result=await start(row)
     if(!result)break
     while(result.status==='running'){
      if(result.percent||i>0)progress.value=(i+result.percent/100)*100/items.length
      await new Promise(resolve=>setTimeout(resolve,150))
      result=await send(task.stop?'exportCancel':'exportStatus',p)
     }
     if(result.status==='error')throw Error(result.message)
     if(result.status==='done')results.push(result)
    }catch(e){failed.push({row,error:e.message})}
   }
  }finally{clearTimeout(timer);notice.remove();active=null}
  if(failed.length||!p){
   again=failed.length?()=>runJob(p,failed.map(f=>f.row),start).catch(e=>toast(e.message)):null
   const failures=failed.map(f=>'<section>'+esc(f.row.name)+'<div class="readPath">'+esc(f.error)+'</div></section>').join('')
   modal((task.stop?tr('已取消 ·')+' ':'')+tr('已导出 {0} / {1} 项',results.length,items.length),'<div class="rescueList" id="batchResult">'+failures+'</div>',again?ok('retryExport',tr('重试失败项')):'')
   const list=$('#batchResult')
   for(const {receipt:row} of results){
    const section=document.createElement('section')
    section.innerHTML='<div class="readPath">'+esc(row.output)+'</div><div class="row">'+actions(row)+'</div>'
    bind(section,row,p);list.append(section)
   }
  }else if(task.stop&&!results.length)toast(tr('已取消导出'))
  return results[0]
 }
 function handle(a,p){
  switch(a){
   case 'quickExport':dialog.close();quick(p);break
   case 'exportHistory':history(p);break
   case 'imageOptions':options(p);break
   case 'customExport':{
    const w=+$('#outputW').value,h=+$('#outputH').value
    formatExport(p,$('#outputFormat').value,null,{longEdge:Math.max(w,h),output_size:[w,h]})
    break
   }
   case 'batch':batch();break
   case 'batchStart':{
    const selected=$$('.batchFiles input:checked').map(el=>entries[+el.value])
    const format=$('#batchFormat').value
    dialog.close();runJob(null,selected,row=>send('batchItem',null,{path:row.path,format})).catch(e=>toast(e.message));break
   }
   case 'retryExport':dialog.close();again?.();break
   default:return false
  }
  return true
 }
 return {panel,destination,remember,handle,complete,runJob,bind,actions,video:()=>readPreset('lastVideo'),busy:()=>!!active,owner:p=>active?.p===p}
}
