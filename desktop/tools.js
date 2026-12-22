'use strict'

// Public names and permissions come from the engine. These are presentation defaults
// for a human using the selected layer, foreground colour and canvas rectangle.
globalThis.photoMindTools=(()=>{
 const groups=[
  [tr('绘画'),'pen',{
   impasto:tr('厚涂笔触'),relief_stroke:tr('浮雕笔触'),broken_stroke:tr('断续笔触'),ribbon:tr('多色排笔'),follow_stroke:tr('沿原笔添画'),
   stroke:tr('画笔'),strokes:tr('多条笔迹'),bezier:tr('贝塞尔曲线'),erase:tr('橡皮擦'),blend_edge:tr('柔化边缘')
  }],
  [tr('铺色'),'strokes',{
   overpaint:tr('自动铺笔'),brush_fill:tr('笔刷填充'),flow_fill:tr('顺形铺色'),gradient:tr('渐变'),shade:tr('多色渐变'),fill:tr('整层填色'),
   flood:tr('油漆桶'),ellipse:tr('椭圆'),polygon:tr('多边形')
  }],
  [tr('修改'),'edit',{
   resize:tr('图像与画布大小'),filter:tr('滤镜'),update:tr('修改笔迹'),tint:tr('保留明暗着色'),recolor:tr('调整渐变色'),transform:tr('变换笔迹'),push:tr('局部推移'),
   mesh:tr('网格变形'),duplicate:tr('复制笔迹'),tag:tr('标记笔迹'),delete:tr('删除笔迹'),restore_marks:tr('恢复笔迹'),restore_region:tr('恢复局部')
  }],
  [tr('图层'),'layers',{
   layer:tr('新建图层'),group:tr('新建图层组'),adjustment:tr('新建调整图层'),configure:tr('图层属性'),activate:tr('切换绘画图层'),
   transform_layer:tr('变换图层'),move_layer:tr('移动图层顺序'),tune:tr('调整滤镜强度'),restore_layer_content:tr('恢复图层内容'),remove_layer:tr('删除图层')
  }],
  [tr('观察'),'eye',{try_brushes:tr('对比笔刷'),palette:tr('提取配色'),sample:tr('查看像素颜色'),find:tr('查找笔迹'),probe:tr('分析像素来源'),history:tr('查看版本'),summary:tr('工程信息')}]
 ]
 const labels=Object.assign({},...groups.map(g=>g[2]))
 const fields={
  highlight:tr('高光色'),brushes:tr('笔刷组合'),
  budget:tr('笔数上限'),brush:tr('画笔'),sizes:tr('笔径（像素）'),variation:tr('颜色变化'),protect:tr('细节保护'),threshold:tr('补笔阈值'),
  direction:tr('方向（度）'),seed:tr('随机种子'),color:tr('颜色'),path:tr('路径'),paths:tr('多条路径'),ink:tr('颜色'),size:tr('笔径（像素）'),
  focus:tr('细笔选区'),box:tr('范围'),colors:tr('颜色组'),width:tr('宽度'),count:tr('数量'),secondary:tr('副色'),opacity:tr('不透明度'),
  layer:tr('目标图层'),stops:tr('色标'),color1:tr('起始颜色'),color2:tr('结束颜色'),start:tr('起点'),end:tr('终点'),amount:tr('强度'),
  relief:tr('肌理强度'),ridges:tr('笔脊数'),height:tr('高度'),offset:tr('偏移'),source:tr('原笔编号'),name:tr('名称'),angle:tr('旋转角度'),
  kind:tr('滤镜类型'),radial:tr('径向'),smooth:tr('平滑过渡'),tolerance:tr('容差'),cx:tr('中心 X'),cy:tr('中心 Y'),rx:tr('横向半径'),ry:tr('纵向半径'),
  remove_new:tr('移除当时还不存在的所选笔迹'),revision:tr('历史版本'),ids:tr('笔迹编号'),index:tr('位置（从底层起）'),scale:tr('缩放'),origin:tr('基点'),translate:tr('位移'),center:tr('中心'),
  delta:tr('偏移'),offsets:tr('控制点位移'),radius:tr('半径'),strength:tr('力度'),visible:tr('显示'),spread:tr('散开距离'),pitch:tr('间距'),
  p0:tr('起点'),p1:tr('控制点 1'),p2:tr('控制点 2'),p3:tr('终点'),mode:tr('混合模式'),x:tr('横坐标'),y:tr('纵坐标')
 }
 const markKinds=[['',tr('笔触和多边形')],['stroke',tr('笔触')],['polygon',tr('多边形')],['gradient',tr('渐变')],['shade',tr('多色渐变')]]
 const fieldOf=(r,key)=>Object.hasOwn(r.bindings||{},key)?r.bindings[key]:key
 const slot=(r,field)=>r.op?(Object.hasOwn(r.defaults,field)?field:null):Object.keys(r.bindings||{}).find(k=>r.bindings[k]===field)
 const oneSource=r=>r&&slot(r,'source')!=null
 const isGradient=kind=>kind==='gradient'||kind==='shade'
 const filters={saturation:tr('饱和度'),brightness:tr('亮度'),contrast:tr('对比度'),sharpness:tr('锐度'),blur:tr('模糊')}
 const tips=desktopTips
 const projectBox=p=>p?.rect?[p.rect[0],p.rect[1],p.rect[0]+p.rect[2],p.rect[1]+p.rect[3]]:null
 function defaults(op,p){
  const box=projectBox(p)||[0,0,p?.w||1024,p?.h||768]
  const [x,y,r,b]=box,w=r-x,h=b-y
  const xy=(u,v)=>[Math.round(x+(w-1)*u),Math.round(y+(h-1)*v)]
  const [cx,cy]=xy(.5,.5),start=xy(.18,.62),end=xy(.82,.38)
  const path=[start,xy(.32,.44),xy(.51,.4),xy(.68,.47),end]
  const poly=[xy(.2,.68),xy(.45,.24),xy(.82,.45),xy(.66,.77)]
  const color=fg,colors=[fg,bg],size=brush
  const layer=p?.layers?.find(l=>l.id===p.sel),ref=layer?.ref||''
  const last=layer?.pen,ids=last?[last]:[],revision=p?.history?.[p.index-1]?.revision||''
  const center=[cx,cy],translate=[Math.round(w*.04),0]
  const transform={translate,angle:0,scale:[1,1],origin:center}
  const blank=[0,0],row=[blank,blank,blank]
  switch(op){
   case 'stroke':return {color,size,brush:tip,opacity:alpha/100,path,seed:0}
   case 'strokes':return {colors,sizes:[size,size],brush:'filbert',paths:[path,path.map(([u,v])=>[u,v+size])]}
   case 'impasto':return {color,secondary:bg,size:Math.max(24,size),relief:.65,ridges:4,path}
   case 'relief_stroke':return {color,secondary:bg,size:Math.max(24,size),height:3,ridges:7,path}
   case 'broken_stroke':return {color,size,brush:'filbert',path}
   case 'ribbon':return {colors,width:size*2,count:9,path}
   case 'follow_stroke':return {color,size,offset:Math.round(size*.7),source:last||''}
   case 'erase':return {size,path}
   case 'blend_edge':return {size,strength:.6,path}
   case 'bezier':return {color,size,p0:start,p1:xy(.3,.14),p2:xy(.64,.84),p3:end}
   case 'overpaint':return {brush:'loaded_oil',budget:1600,sizes:[32,14,6],threshold:8,protect:.65,box:projectBox(p)}
   case 'brush_fill':return {color,brush:'filbert',size,direction:30,path:poly}
   case 'flow_fill':return {colors,size,start:[xy(.25,.27),xy(.5,.17),xy(.75,.27)],end:[xy(.25,.73),xy(.5,.83),xy(.75,.73)]}
   case 'fill':return {color}
   case 'flood':return {color,tolerance:10,x:cx,y:cy}
   case 'ellipse':return {color,cx,cy,rx:Math.max(1,Math.round(w*.21)),ry:Math.max(1,Math.round(h*.21))}
   case 'polygon':return {color,path:poly}
   case 'gradient':return {color1:fg,color2:bg,start,end,radial:false}
   case 'shade':return {stops:colors,start,end,smooth:true}
   case 'filter':return {kind:'saturation',amount:.5}
   case 'update':return {ids,color}
   case 'tint':return {ids,color,amount:.85}
   case 'recolor':return {ids:[],stops:colors}
   case 'transform':return {ids,...transform}
   case 'push':return {ids,center,delta:translate,radius:Math.round(Math.min(w,h)/3)}
   case 'mesh':return {ids,box,offsets:[row,[blank,[0,Math.round(h*.05)],blank],row]}
   case 'duplicate':case 'delete':return {ids}
   case 'tag':return {name:tr('笔迹组'),ids}
   case 'restore_marks':return {ids,revision,remove_new:false}
   case 'restore_region':return {layer:ref,revision,box}
   case 'restore_layer_content':return {layer:ref,revision}
   case 'layer':return {name:tr('新图层')}
   case 'group':return {name:tr('图层组')}
   case 'adjustment':return {name:tr('调整图层'),kind:'contrast',amount:1.15}
   case 'activate':case 'remove_layer':return {layer:ref}
   case 'configure':return {layer:ref,opacity:.75,visible:true}
   case 'transform_layer':return {layer:ref,...transform}
   case 'move_layer':return {layer:ref,index:0}
   case 'tune':return {ids:layer?.adjustment?ref:[],amount:1.2}
   case 'try_brushes':return {path,color,size,brushes:['filbert','loaded_oil','wet_oil','dry_knife','impasto'],box,layer:ref}
   case 'sample':case 'probe':return {x:cx,y:cy}
   case 'palette':return {box,count:6}
   case 'find':return {box,kind:'',visible:false}
   default:return {}
  }
 }
 function option(value,label,picked){
  return `<option value="${esc(value)}" ${String(value)===String(picked)?'selected':''}>${esc(label)}</option>`
 }
 const pathField=r=>slot(r,'path')
 function control(p,key,value,required,r,isPath){
  const field=fieldOf(r,key),meta=r.meta
  const rule=Object.hasOwn(r.controls||{},key)?r.controls[key]:{}
  const name=rule.title||(Object.hasOwn(meta?.captions||{},key)&&meta.captions[key])||
   (Object.hasOwn(fields,field)?fields[field]:Object.hasOwn(fields,key)?fields[key]:key)
  const data=`${isPath?'data-path ':''}data-key="${esc(key)}" data-required="${!!required}" aria-label="${esc(name)}"`
  const list=rule.enum?.map(v=>[v,v])||(Object.hasOwn(meta?.options||{},key)&&meta.options[key])||
   (field==='brush'&&meta?.brushes.includes(value)?meta.brushes.map(b=>[b,tips[b]||b]):
    field==='kind'&&Object.hasOwn(filters,value)?Object.entries(filters):
    field==='layer'&&p?.layers?.some(l=>l.ref===value)?p.layers.map(l=>[l.ref,l.name]):
    field==='revision'&&p?.history?p.history.slice(0,p.index).map((v,i)=>[v.revision,`${i+1} · ${v.label}`]).reverse():null)
  const caption=`<span>${esc(name)}${required?' *':''}</span>`
  if(list?.length)return `<label>${caption}<select ${data} data-type="string">${list.map(([k,v])=>option(k,v,value)).join('')}</select></label>`
  if(rule.type==='boolean'||typeof value==='boolean')return `<label>${caption}<select ${data} data-type="json">${option(true,tr('是'),value)}${option(false,tr('否'),value)}</select></label>`
  const raw=value==null?'':typeof value==='string'?value:JSON.stringify(value)
  const number=rule.type==='number'||rule.type==='integer'||typeof value==='number'
  const type=number?'number':typeof value==='string'||rule.type==='string'?'string':'json'
  const swatch=/^#[a-f\d]{6}([a-f\d]{2})?$/i.test(raw)
  const place=isPath?tr('绘制路径或输入坐标'):field==='ids'?tr('笔迹编号数组'):required?tr('必填'):tr('默认值')
  const attr=`${data} data-type="${type}" value="${esc(raw)}" placeholder="${place}"`
  const {minimum:min,maximum:max}=rule
  const bounds=number?`step="${rule.type==='integer'?'1':'any'}"${min!=null?' min="'+min+'"':''}${max!=null?' max="'+max+'"':''}`:''
  const basic=`<input ${attr} type="${number?'number':'text'}" ${bounds}>`
  if(number&&min!=null&&max>min){
   return `<label>${caption}<span class="toolValue toolRange"><input type="range" data-range aria-label="${esc(name)}" ${bounds} value="${esc(raw)}">${basic}</span></label>`
  }
  if(Array.isArray(value)&&value.length&&value.length<=8){
   const numeric=value.every(Number.isFinite)
   const shades=value.every(c=>typeof c==='string'&&/^#[a-f\d]{6}$/i.test(c))
   if(numeric||shades){
    const inputs=value.map((v,i)=>`<input data-part="${i}" type="${numeric?'number':'color'}" value="${v}" aria-label="${esc(name)} ${i+1}" ${numeric?'step="any" required':''}>`).join('')
    return `<div class="toolTuple wide"><span>${esc(name)}</span><div>${inputs}<input type="hidden" ${attr}></div></div>`
   }
  }
  if(isPath||['paths','source','ids','offsets','brushes'].includes(field)){
   const n=Array.isArray(value)?value.length:0
   const summary=isPath&&n?tr('{0} 个路径点',n):field==='paths'&&n?tr('{0} 条路径',n):field==='ids'||field==='source'?tr('查看笔迹编号'):name
   return `<details class="toolArray wide"><summary>${esc(summary)}</summary>${basic}</details>`
  }
  return `<label class="${Array.isArray(value)?'wide':''}">${caption}<span class="toolValue">
   ${swatch?`<input type="color" aria-label="${tr('{0}色板',esc(name))}" value="${raw.slice(0,7)}" data-swatch>`:''}
   ${basic}</span></label>`
 }
 function form(p,r){
  const keys=[...r.required,...Object.keys(r.defaults)],path=pathField(r)
  return keys.map(key=>{
   const field=fieldOf(r,key),rule=Object.hasOwn(r.controls||{},key)?r.controls[key]:{}
   let value=Object.hasOwn(r.defaults,key)?r.defaults[key]:undefined
   if(Object.hasOwn(r.example||{},key))value=r.example[key]
   if(['box','focus'].includes(field)&&p?.rect)value=projectBox(p)
   if(key===path&&value===undefined)value=defaults('stroke',p).path
   if(field==='source'&&value===undefined&&p)value=defaults('follow_stroke',p).source
   if(value===undefined){
    if(rule.enum)value=rule.enum[0]
    else if(rule.format==='color'||field==='color')value=fg
    else if(field==='size')value=clamp(brush,rule.minimum??1,rule.maximum??500)
    else if(field==='brush')value=tip
   }
   if(Object.hasOwn(r.values||{},key))value=r.values[key]
   return control(p,key,value,r.required.includes(key),r,key===path)
  }).join('')
 }
 function syncSwatch(el){
  if(el.hasAttribute('data-range'))el.nextElementSibling.value=el.value
  else if(el.previousElementSibling?.hasAttribute('data-range')&&el.value!=='')el.previousElementSibling.value=el.value
  if(el.hasAttribute('data-path')&&el.closest('.toolArray')){
   try{
    const points=JSON.parse(el.value)
    if(Array.isArray(points))el.closest('.toolArray').querySelector('summary').textContent=tr('{0} 个路径点',points.length)
   }catch{}
  }
  if(el.hasAttribute('data-part')){
   const rest=[...el.parentElement.querySelectorAll('[data-part]')]
   el.parentElement.querySelector('[data-key]').value=JSON.stringify(rest.map(n=>n.type==='number'?+n.value:n.value))
  }else if(el.hasAttribute('data-swatch')){
   const other=el.nextElementSibling
   other.value=el.value+(other.value.length===9?other.value.slice(7):'')
  }else if(el.previousElementSibling?.hasAttribute('data-swatch')&&/^#[a-f\d]{6}/i.test(el.value)){
   el.previousElementSibling.value=el.value.slice(0,7)
  }
 }
 function values(node,report=true){
  const params=Object.create(null)
  const valid=el=>report?el.reportValidity():el.validity.valid
  for(const el of node.querySelectorAll('[data-part]'))if(!valid(el))throw Error(tr('请检查「{0}」',el.getAttribute('aria-label')))
  for(const el of node.querySelectorAll('[data-key]')){
   const key=el.dataset.key,text=el.value.trim(),title=el.getAttribute('aria-label')
   if(!text){
    if(el.dataset.required==='true'||el.type==='number')throw Error(tr('请输入「{0}」',title))
    continue
   }
   if(el.dataset.type==='string')params[key]=text
   else if(el.dataset.type==='number'){
    if(!valid(el)||!Number.isFinite(+text))throw Error(tr('请检查「{0}」',title))
    params[key]=+text
   }else{
    try{params[key]=JSON.parse(text)}catch{
     if(/^[\[{]/.test(text))throw Error(tr('请检查「{0}」的格式',title))
     params[key]=text
    }
   }
  }
  return params
 }
 function specFor(r,defaults=r.defaults){
  return {actions:r.actions,defaults,...(r.controls?{controls:r.controls}:{}),...(r.example?{example:r.example}:{})}
 }
 function showSource(node,source){
  if(!node)return
  node.ontoggle=()=>{
   if(!node.open)return
   node.querySelector('pre').textContent=JSON.stringify(source,null,2)
   node.ontoggle=null
  }
 }
 function invocation(r,params){
  if(r.op)return {op:r.op,...params}
  // A pinned call can omit unchanged defaults, including large saved paths.
  const changes=Object.entries(params).filter(([k,v])=>!Object.hasOwn(r.defaults,k)||
   (typeof v==='object'?JSON.stringify(v)!==JSON.stringify(r.defaults[k]):v!==r.defaults[k]))
  return {...r.use,params:Object.fromEntries(changes)}
 }
 function request(p,r,params){
  const layer=selected()
  const target=r.portable===false?{}:{layer:layer?.ref,selection:projectBox(p)}
  const entry=r.op?{action:invocation(r,params)}:r.spec?{spec:r.spec,params}:
   {scope:r.scope,recipe:invocation(r,params)}
  return {...target,...entry,label:r.name}
 }

 const button=(op,label,sym='',cls='')=>`<button type="button" class="${cls}" data-tool="${op}">${sym?icon(sym,15):''}${label}</button>`
 const sources={workspace:tr('个人工具'),project:tr('工程工具'),agent:tr('本工程的 Agent')}
 const sourceName=scope=>sources[scope]
 function builtin(op,meta,p){
  const observe=meta.observe.includes(op)
  const group=groups.find(g=>Object.hasOwn(g[2],op))||[tr('其他'),'command']
  return {id:'builtin:'+op,op,name:labels[op]||op,group:group[0],icon:group[1],required:[],defaults:defaults(op,p),
   observe,portable:meta.portable.includes(op),meta}
 }
 function saved(row){
  const origin=row.pack?row.pack+' · '+sourceName(row.scope):sourceName(row.scope)
  return {...row,portable:true,group:origin,id:row.scope+':'+(row.pack?row.pack+':':'')+row.name,icon:'box'}
 }
 function draftSpec(r,params){
  if(!r.op){
   const entries=Object.entries(params).filter(([k])=>!['path','source','box','focus'].includes(fieldOf(r,k)))
   const spec=specFor(r,{...r.defaults,...Object.fromEntries(entries)})
   // Keep the author's sample gesture. Never record a new drawing path or
   // silently restore an old optional example over the artist's chosen values.
   if(spec.example)spec.example=Object.fromEntries(Object.entries(spec.example).filter(([k])=>!Object.hasOwn(spec.defaults,k)))
   return spec
  }
  const step={op:r.op},defaults=Object.create(null)
  for(const [key,value] of Object.entries(params)){
   step[key]='@'+key
   // Leave a new stroke path and the current selection to the next artist.
   if(key!=='source'&&(key!=='path'||['polygon','brush_fill'].includes(r.op)))defaults[key]=['box','focus'].includes(key)?null:value
  }
  return {actions:[step],defaults}
 }
 const hints={
  resize:tr('缩放画面或更改打印分辨率。只想扩边或裁切时，选择画布大小。'),
  overpaint:tr('根据当前画面分多轮铺笔，保留原始图层。'),impasto:tr('用多道带有明暗变化的笔迹叠出厚涂质感。'),
  relief_stroke:tr('沿路径画一笔有亮面和阴影的颜料。'),follow_stroke:tr('以原笔迹为基准，在旁边添画一笔。'),
  restore_marks:tr('把所选笔迹还原到指定版本。若当时还没有这几笔，可选择移除它们。'),
  transform_layer:tr('整层变换支持笔迹、形状、渐变和位图。含滤镜时可用「变换笔迹」修改局部。'),
  try_brushes:tr('在同一处对比笔刷，原画保持不变。'),update:tr('按原编号修改笔迹，保留图层和绘制顺序。'),tint:tr('给笔迹换色，保留原有的明暗变化。'),
  probe:tr('逐笔对照移除前后的像素颜色。'),find:tr('框选范围内的笔迹可以带到其他工具继续修改。'),
  palette:tr('提取画面中常见的颜色，点击色块即可取色。'),restore_region:tr('从选定的历史版本恢复当前图层的局部。')
 }
 const star=on=>`<svg width="17" height="17" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" fill="${on?'currentColor':'none'}" aria-hidden="true"><path d="m12 2 3.08 6.22 6.92 1-5 4.86L18.18 21 12 17.73 5.82 21 7 14.08 2 9.22l6.92-1Z"/></svg>`
 function open(p,{initial='',filter='all',editor=null}={}){
  if(p?.live||p?.kind==='settings'||gesture||p?.pending||p?.calculating||$('#replay'))return
  const project=p?.native?p:null
  const send=(cmd,body)=>desktop.send(cmd,project,body)
  let catalog,items=[],shown=[],chosen=null,serial=0,edited=false,loadNo=0
  let picked=[],pickedGradient=false,markPages=[0],markNext=null
  // Only explicitly checked IDs travel between pages of the same search.
  const checkedMarks=new Set()
  let stars
  try{stars=new Set(JSON.parse(read('toolStars','[]')).filter(s=>typeof s==='string'))}catch{stars=new Set()}
  modal(tr('工具库'),`<div id="toolShelf">
   <aside><div class="toolSearch">${icon('zoom',15)}<input type="search" id="toolSearch" aria-label="${tr('搜索工具')}" placeholder="${tr('搜索工具')}" autofocus></div>
    <div id="toolFilters">${button('all',tr('全部'))}${button('saved',tr('已保存'))}${button('packs',tr('插件'))}${button('stars',tr('收藏'))}</div>
    <div id="toolList" aria-label="${tr('工具列表')}"></div></aside>
   <section id="toolDetail"><main><p>${tr('正在读取工具…')}</p></main></section>
   </div>`)
  const shell=$('#toolShelf'),body=$('#toolDetail'),list=$('#toolList'),search=$('#toolSearch')
  const bar=dialog.querySelector('.bar')
  bar.querySelector('.square').insertAdjacentHTML('beforebegin',`<div class="shelfActions">${project&&selected()?.pen?button('extract',tr('提取画笔'),'pen'):''}${button('import',tr('导入'),'folder')}${button('new',tr('新建工具'),'plus')}</div>`)
  const alive=()=>dialog.open&&shell.isConnected&&p===current
  const warn=error=>{
   if(!alive())return
   const node=$('#toolError')||body.querySelector('p')
   if(node)node.textContent=error.type==='FileExistsError'?tr('名称已被使用，请换一个。'):error.message||String(error)
  }
  const busy=async(el,job)=>{
   el.disabled=true
   try{await job()}catch(error){warn(error)}
   finally{if(el.isConnected)el.disabled=false}
  }
  function groupList(){
   for(const node of $$('#toolFilters button'))node.classList.toggle('active',node.dataset.tool===filter)
   const words=search.value.trim().toLowerCase().split(/\s+/)
   shown=items.filter(r=>{
    if(filter==='saved'&&(!r.scope||r.pack)||filter==='packs'&&!r.plugin&&!r.pack||filter==='stars'&&!stars.has(r.id))return false
    const text=[r.name,r.op||'',r.group,r.description||''].join(' ').toLowerCase()
    return words.every(w=>text.includes(w))
   })
   const blocks=new Map()
   for(const [i,r] of shown.entries()){
    const group=filter==='all'&&stars.has(r.id)?tr('收藏'):r.group
    if(!blocks.has(group))blocks.set(group,[])
    blocks.get(group).push(`<button type="button" data-choice="${i}" data-op="${esc(r.op||'')}" aria-pressed="${chosen?.id===r.id}">
     ${icon(r.icon,16)}<span>${esc(r.name)}</span>${stars.has(r.id)?star(true):''}</button>`)
   }
   // Local files are inert until the user chooses one, even while searching.
   if(filter==='packs'||filter==='all'&&search.value)catalog?.packs.forEach(({scope,pack,opened},i)=>{
    if(opened||!words.every(w=>pack.toLowerCase().includes(w)))return
    const group=sourceName(scope)
    if(!blocks.has(group))blocks.set(group,[])
    blocks.get(group).push(`<button type="button" data-package="${i}" title="${esc(pack)}">${icon('folder',16)}<span>${esc(pack)}</span></button>`)
   })
   list.innerHTML=[...blocks].sort(([a],[b])=>Number(b===tr('收藏'))-Number(a===tr('收藏')))
    .map(([g,rows])=>`<h4>${esc(g)}</h4>${rows.join('')}`).join('')||`<p>${search.value||filter==='packs'?tr('没有匹配的工具'):filter==='saved'?tr('还没有保存的工具'):tr('点击星标收藏常用工具')}</p>`
  }
  async function browsePackage(file){
   const {pack,scope}=file,turn=++serial
   const {tools}=await send('toolCatalog',{pack,scope})
   if(!alive()||turn!==serial)return
   if(!tools.length){toast(tr('没有匹配的工具'));return}
   const rows=tools.map(tool=>saved({...tool,scope,pack}))
   items=items.filter(r=>r.scope!==scope||r.pack!==pack).concat(rows)
   file.opened=true
   groupList()
   await show(rows[0])
  }
  async function reload(select){
   const turn=++loadNo
   const {saved:records,ignored,...data}=await send('toolCatalog')
   if(!alive()||turn!==loadNo)return
   catalog=data
   $('#toolFilters [data-tool=packs]').hidden=!desktop.plugins.hasTools&&!catalog.packs.length
   if(ignored.length)toast(tr('目录无法读取 · {0}',ignored.map(sourceName).join(', ')))
   const ops=new Set([...catalog.actions,...catalog.observe])
   const order=[...Object.keys(labels).filter(k=>ops.has(k)),...[...ops].filter(k=>!Object.hasOwn(labels,k))]
   const packs=desktop.plugins.tools().map(r=>({...r,portable:true,group:tr('插件 ·')+' '+r.label,
    id:'pack:'+r.plugin+':'+r.name,icon:'box'}))
   items=[...records.map(saved),...order.map(k=>builtin(k,catalog,project)),...packs]
   const files=new Map(catalog.packs.map(file=>[file.scope+':'+file.pack,file]))
   for(const id of stars){
    const split=id.lastIndexOf(':'),file=files.get(id.slice(0,split))
    if(file)items.push(saved({...file,name:id.slice(split+1)}))
   }
   groupList()
   await show(shown.find(r=>r.id===select)||shown.find(r=>stars.has(r.id))||shown[0])
  }
  function templateForm(r){
   const isProject=!!project
   const canEdit=!r.observe&&r.portable!==false
   const canInspect=isProject&&r.observe
   const label=r.observe?tr('查看结果'):!project?tr('新建画布并试画'):r.portable?tr('试画'):tr('预览修改')
   const desc=r.description||hints[r.op]||''
   const requiresIds=Array.isArray(r.defaults.ids)
   const needsSource=oneSource(r)
   const compatible=picked.length&&(r.op==='recolor'?pickedGradient:!pickedGradient)
   if(requiresIds&&compatible)r.values={...r.values,ids:picked}
   if(needsSource&&compatible)r.values={...r.values,[slot(r,'source')]:picked[0]}
   const target=project&&r.portable&&r.op!=='overpaint'&&!r.actions?.some(a=>a.op==='overpaint'||a.layer)?selected():null
   const info=target?(tr('目标图层 ·')+' '+target.name+(project.rect?tr('（选区）'):'')):r.scope?sourceName(r.scope):''
   const path=pathField(r)
   const handoff=catalog.agent&&canEdit&&!r.op&&r.scope!=='agent'
   const action=r.observe?'inspect':'try'
   return `<main>
    <div class="toolTitle">${icon(r.icon,22)}<h2>${esc(r.name)}</h2><i class="spacer"></i>
     ${handoff?button('handoff',tr('交给 Agent'),'link'):''}
     <button type="button" class="square" data-tool="pin" aria-label="${tr('收藏工具')}" title="${tr('收藏工具')}" aria-pressed="${stars.has(r.id)}">${star(stars.has(r.id))}</button>
    </div>
    ${desc?`<p class="toolDesc">${esc(desc)}</p>`:''}
    ${info?`<p class="toolTarget" title="${esc(r.scope?catalog[r.scope]:info)}">${esc(info)}</p>`:''}
    ${needsSource?`<div class="toolTargets"><span>${compatible?tr('已选择原笔'):project&&selected()?.pen?tr('沿最后一笔'):tr('请选择原笔')}</span>${button('selectMarks',tr('查找笔迹'),'select')}</div>`:''}
    ${requiresIds?`<div class="toolTargets"><span>${compatible?tr('已选 {0} 笔',picked.length):r.defaults.ids.length?tr('当前图层的最后一笔'):tr('请先选择笔迹')}</span>${button('selectMarks',tr('查找笔迹'),'select')}</div>`:''}
    ${r.unavailable?`<p>${esc(r.unavailable)}</p>`:`<div class="toolFields">${form(project,r)}</div>`}
    ${!r.portable&&!isProject?`<p>${tr('请先打开工程。')}</p>`:''}
    ${path?`<p class="pathHelp">${tr('试画后可以直接在画布上重画路径。')}</p>`:''}
    <div id="toolOutput"></div>
    ${r.plugin&&handoff?`<details class="toolCode"><summary>${tr('共享插件画法')}</summary>
      <p>${tr('将插件内全部原始画法复制到本工程的 Agent 目录。不含脚本和当前参数调整。')}</p>
      ${button('shareTools',tr('复制画法包'),'copy')}<pre role="status"></pre></details>`:''}
    ${r.op||r.use?`<details class="toolCode" id="toolCall"><summary>${tr('查看调用参数')}</summary><pre></pre>${r.use?button('copyCall',tr('复制指令'),'copy'):''}</details>`:''}
    ${!r.op?`<details class="toolCode" id="toolDefinition"><summary>${tr('查看 {0} 个动作',r.actions.length)}</summary><pre></pre></details>`:''}
    </main>
    <footer><span id="toolError" role="status"></span><div class="row">
     ${r.scope?button('export',tr('导出'),'export'):''}
     ${canEdit?button('derive',r.scope?tr('另存为'):tr('存为工具'),'copy'):''}
     <i class="spacer"></i>
     ${(r.scope||r.plugin)&&project&&desktop.isPen(r)?button('pen',tr('用作画笔'),'pen'):''}
     ${r.op==='resize'&&project?button('paperSize',tr('画布大小…'))+button('imageSize',tr('图像大小…'),'','primary'):
      !r.unavailable&&(canInspect||!r.observe&&(project||r.portable))?button(action,label,r.observe?'eye':'play','primary'):''}
    </div></footer>`
  }
  async function show(r){
   const turn=++serial
   chosen=r;edited=false
   list.querySelector('[aria-pressed=true]')?.setAttribute('aria-pressed','false')
   const selectedRow=r&&list.querySelector('[data-choice="'+shown.findIndex(row=>row.id===r.id)+'"]')
   if(selectedRow){
    selectedRow.setAttribute('aria-pressed','true')
    selectedRow.scrollIntoView({block:'nearest'})
   }
   if(!r){
    body.innerHTML=`<main><p>${tr('可搜索名称、用途或命令。也可以导入一个绘画工具。')}</p></main>`
    return
   }
   let entry={...r,meta:catalog}
   if(r.op==='find'){
    const choices=markKinds.filter(([k])=>!returnTo||
     (oneSource(returnTo)?k==='stroke':isGradient(k)===(returnTo.op==='recolor')))
    entry.meta={...catalog,options:{kind:choices},captions:{kind:tr('笔迹类型'),visible:tr('仅查可见笔迹')}}
   }
   if(project&&['tune','transform_layer'].includes(r.op)){
    body.innerHTML=`<main><p>${tr('正在查找可编辑的图层…')}</p></main>`
    const {options}=await send('toolTargets',{op:r.op})
    if(!alive()||turn!==serial)return
    const key=r.op==='tune'?'ids':'layer'
    const rows=options.map(([id,name,kind])=>[id,kind?name+' · '+(filters[kind]||kind):name])
    const match=options.find(([id])=>id===selected()?.ref)
    entry.meta={...catalog,options:{[key]:rows},captions:{[key]:key==='ids'?tr('滤镜或调整图层'):tr('目标图层')}}
    entry.defaults={...entry.defaults,[key]:match?.[0]||rows[0]?.[0]||''}
    if(!rows.length)entry.unavailable=key==='ids'?tr('请先添加滤镜或调整图层。'):tr('没有可整体变换的图层。请选择「变换笔迹」修改局部。')
    else if(!match&&key==='layer')entry.description=tr('当前图层无法整体变换，请在下方选择其他图层，或用「变换笔迹」修改局部。')
   }
   if(project&&r.op?.startsWith('restore_')&&!project.index)entry.unavailable=tr('当前工程还没有更早的版本。')
   if(r.plugin){
    body.innerHTML=`<main><p>${tr('正在读取工具…')}</p></main>`
    const data=await desktop.plugins.command({op:'tool',id:r.plugin,version:r.version,name:r.name})
    if(!alive()||turn!==serial)return
    const prepared=await send('prepareTool',{...specFor(data),description:data.description})
    if(!alive()||turn!==serial)return
    entry={...entry,...prepared,name:r.name,spec:specFor(prepared)}
   }else if(r.scope){
    body.innerHTML=`<main><p>${tr('正在读取工具…')}</p></main>`
    const full=await send('readRecipe',{name:r.name,scope:r.scope,pack:r.pack})
    if(!alive()||turn!==serial)return
    entry={...entry,...full}
   }
   chosen=entry
   body.innerHTML=templateForm(entry)
   const call=$('#toolCall')
   if(call)call.ontoggle=()=>{if(call.open)renderCall()}
   if(!entry.op)showSource($('#toolDefinition'),specFor(entry))
  }
  function renderCall(){
   const code=$('#toolCall[open] pre')
   if(!code)return
   try{
    code.textContent=JSON.stringify(invocation(chosen,values(body.querySelector('.toolFields'),false)),null,2)
   }catch{code.textContent=''}
  }
  function specEditor(entry,init){
   serial++;chosen=entry;edited=true
   const scope=init.scope||entry?.scope|| (catalog.project?'project':'workspace')
   const choices=Object.keys(sources).filter(k=>catalog[k]).map(k=>option(k,sourceName(k),scope))
   const location=`<label>${tr('保存位置')}<select id="toolScope">${choices.join('')}</select></label>`
   body.innerHTML=`<main><div class="toolTitle">${icon('edit',20)}<h2>${init.title}</h2></div>
    <div class="toolFields">
     ${input('toolName',tr('名称'),init.name,'text','maxlength="64" required')}
     ${location}
     <label class="wide">${tr('说明')}<input id="toolDesc" value="${esc(init.description||'')}" maxlength="160" placeholder="${tr('可选')}"></label>
     ${init.fresh?`<label class="wide">${tr('起始工具')}<select id="toolPreset">${items.filter(r=>r.op&&r.portable).map(r=>option(r.op,r.name,'impasto')).join('')}</select></label>`:''}
    </div>
    <div id="toolStarter"></div>
    <details class="toolCode" id="toolSource"><summary>${tr('编辑动作与参数')}</summary>
     <textarea id="toolJson" aria-label="${tr('工具 JSON')}" spellcheck="false"></textarea>
     <p>${tr('用 @参数名 引用可调整的值。支持 1–64 个绘画动作。')}</p>
    </details>
   </main><footer><span id="toolError" role="status"></span><div class="row">${button('back',tr('返回'),'back')}<i class="spacer"></i>${button('test',tr('试画'),'play')}${button('save',tr('保存工具'),'save','primary')}</div></footer>`
   const suggest=spec=>{
    $('#toolJson').value=JSON.stringify(spec,null,2)
    const steps=spec.actions.map(a=>labels[a.op]||a.op)
    $('#toolStarter').innerHTML=`<div>${esc(steps.join('  →  '))}</div><small>${Object.keys(spec.defaults).map(k=>esc(Object.hasOwn(fields,k)?fields[k]:k)).join(' · ')}</small>`
   }
   suggest(init.spec)
   if(init.fresh)$('#toolPreset').onchange=e=>{
    const op=e.target.value
    suggest(draftSpec({op},defaults(op,project)))
   }
   $('#toolName').focus();$('#toolName').select()
  }

  function sourceFields(){
   const raw=$('#toolJson').value.trim()
   const spec=JSON.parse(raw)
   if(!spec||!Array.isArray(spec.actions)||Object.keys(spec).some(k=>!['actions','defaults','controls','example'].includes(k)))
    throw Error(tr('工具需要 actions 和 defaults。'))
   const name=$('#toolName').value.trim()
   return {name,scope:$('#toolScope').value,...spec,description:$('#toolDesc').value.trim()}
  }
  async function runTool(entry,params){
   if(!alive())return
   const next={...entry,values:params}
   dialog.close()
   const tab=project||await desktop.create(tr('工具试画'),1024,768,'白色')
   if(!tab||tab.closed||tab!==current)return
   desktop.showPanel(tab,next)
   if(tab.recipe===next)await desktop.trial(tab)
  }
  let returnTo=null
  function refreshMarks(){
   const total=checkedMarks.size
   $('#markCount').textContent=tr('已选 {0} 笔',total)
   $('#toolDetail [data-tool=useMarks]').disabled=!total
   $('#toolDetail [data-tool=clearMarks]').hidden=!total
  }
  async function inspect(r,pages=[0]){
   const turn=++serial
   const params=values(body.querySelector('.toolFields'))
   if(r.op==='find')params.offset=pages.at(-1)
   const {value,image}=await send('inspectTool',{op:r.op,params})
   if(!alive()||turn!==serial)return
   const box=$('#toolOutput')
   if(r.op==='find'){
    markPages=pages;markNext=value.next
    const single=oneSource(returnTo)
    if(!$('#markCount')&&value.ids.length){
     checkedMarks.clear()
     const inspect=body.querySelector('[data-tool=inspect]')
     inspect.hidden=true
     inspect.insertAdjacentHTML('afterend',`<div id="markActions" class="row">
      <span id="markCount" role="status"></span>${button('clearMarks',tr('清空'))}<i class="spacer"></i>
      ${button('useMarks',returnTo?tr('带回所选笔迹'):tr('修改所选笔迹'),'edit','primary')}</div>`)
     refreshMarks()
    }
    box.innerHTML=`<div class="toolTargets">
     <span>${value.ids.length?tr('本页 {0} 笔',value.ids.length):tr('没有匹配的笔迹')}</span><i class="spacer"></i>
     ${markPages.length>1?button('previous',tr('上一页')):''}${markNext!=null?button('more',tr('下一页')):''}
     </div>`+
     value.ids.map((id,i)=>{
      const [layer,bounds,color,,diameter]=value.rows[i]
      const info=diameter?Math.round(diameter*10)/10+' px':labels[params.kind]||tr('多边形')
      return `<label class="toolMark" title="${esc(bounds.join(', ')+' · '+id)}">
       <input type="${single?'radio':'checkbox'}" name="target" data-mark="${esc(id)}" ${checkedMarks.has(id)?'checked':''}>
       <code>${i}</code><i style="background:${/^#[a-f0-9]{6}$/i.test(color)?color:'transparent'}"></i>
       <span>${esc(layer)}</span><span>${esc(info)}</span></label>`
     }).join('')
   }else if(r.op==='try_brushes'){box.replaceChildren()}else if(r.op==='palette'||r.op==='sample'){
    const hex=n=>n.toString(16).padStart(2,'0')
    const colors=r.op==='palette'?value:['#'+value.slice(0,3).map(hex).join('')]
    box.innerHTML=colors.map(c=>`<button class="pickToolColor" data-color="${esc(c)}"><i style="background:${/^#[\da-f]{6}$/i.test(c)?c:'transparent'}"></i>${esc(c)}</button>`).join('')||`<p>${tr('这里没有可见颜色。')}</p>`
   }else if(r.op==='probe'){
    box.innerHTML=`<p>${tr('共 {0} 个候选笔迹 · 当前颜色',value.candidates)} ${esc(value.rgba.join(', '))}</p>`+
     value.tested.map(it=>`<p><code>${esc(it.id)}</code><br>${it.changed?tr('移除后')+' '+esc(it.without_rgba.join(', ')):tr('移除后颜色不变')}</p>`).join('')
   }else if(r.op==='history'){
    box.innerHTML=value.reverse().map(v=>`<p>${esc(v.label)}<br><code>${esc(v.id)}</code></p>`).join('')
   }else box.innerHTML=`<p>${value.size.join(' × ')} px · ${tr('{0} 个图层',value.layers.length)} · ${tr('{0} 个版本',value.history)}</p>
    <details><summary>${tr('工程数据')}</summary><pre>${esc(JSON.stringify(value,null,2))}</pre></details>`
   if(image)box.prepend(image)
   box.scrollIntoView({block:'nearest'})
  }
  async function action(op){
   if(!catalog||!alive())return
   const r=chosen
   if($('#toolError'))$('#toolError').textContent=''
   if(['all','saved','packs','stars'].includes(op)){
    filter=op;groupList()
    if(!edited)await show(shown.find(it=>it.id===r?.id)||shown[0])
    return
   }
   if(op==='extract'){
    const layer=selected(),turn=++serial
    const spec=await send('extractBrush',{mark:layer.pen})
    if(alive()&&turn===serial)specEditor(r,{name:tr('画笔-')+layer.pen.slice(0,6),title:tr('从最后一笔提取画笔'),description:tr('取自「{0}」',layer.name.slice(0,60)),spec})
    return
   }
   if(op==='test'){
    const data=sourceFields(),turn=++serial
    const prepared=await send('prepareTool',data)
    if(!alive()||turn!==serial)return
    await runTool({...prepared,name:data.name||tr('未命名工具'),draftName:data.name,scope:data.scope,meta:catalog,spec:specFor(prepared)}, {})
    return
   }
   if(op==='new'){
    specEditor(r,{name:'',title:tr('新建工具'),fresh:true,spec:draftSpec({op:'impasto'},defaults('impasto',project))});return
   }
   if(op==='import'){
    const data=await send('importTool')
    if(data&&alive())specEditor(r,{...data,title:tr('导入工具'),spec:specFor(data)})
    return
   }
   if(op==='back'){await show(r||shown[0]);return}
   if(op==='save'){
    const data=sourceFields()
    if(!data.name)throw Error(tr('请输入工具名称。'))
    const saved=await send('saveRecipe',data)
    if(!alive())return
    filter='saved';search.value=''
    await reload(data.scope+':'+saved.name)
    if(alive()&&$('#toolError'))$('#toolError').textContent=tr('已保存')
    return
   }
   if(!r)return
   if(op==='pin'){
    if(stars.has(r.id))stars.delete(r.id)
    else stars.add(r.id)
    save('toolStars',JSON.stringify([...stars]))
    const pin=body.querySelector('[data-tool=pin]')
    pin.setAttribute('aria-pressed',stars.has(r.id))
    pin.innerHTML=star(stars.has(r.id))
    groupList()
    if(filter==='stars'&&!stars.has(r.id))await show(shown[0])
   }
   if(op==='copyCall'){
    const code=$('#toolCall pre')
    if(!code?.textContent)return
    const selection=getSelection()
    selection.selectAllChildren(code)
    const copied=document.execCommand('copy')
    if(copied)selection.removeAllRanges()
    $('#toolError').textContent=copied?tr('已复制'):tr('请按 Ctrl C')
    return
   }
   if(op==='shareTools'){
    const result=await send('shareTools',{id:r.plugin,version:r.version})
    if(!alive()||chosen!==r)return
    const output=body.querySelector('[data-tool=shareTools] + pre')
    output.textContent=tr('已共享 {0} 个画法',result.tools.length)+'\npack:'+result.pack+'\ntool:'+r.name+':'+result.pack
    return
   }
   if(op==='derive'||op==='handoff'){
    const spec=draftSpec(r,values(body.querySelector('.toolFields')))
    const share=op==='handoff'
    specEditor(r,{name:r.name+(r.scope&&!r.pack&&!share?tr('-副本'):''),title:share?tr('交给 Agent'):tr('存为工具'),
     scope:share?'agent':null,description:r.description,spec})
   }
   if(op==='export'){
    const out=await send('exportTool',{scope:r.scope,pack:r.pack,name:r.name,revision:r.revision})
    if(out&&alive()&&r===chosen)$('#toolError').textContent=tr('已导出 · {0}',out.name)
   }
   if(r.op==='resize'&&project&&['paperSize','imageSize'].includes(op)){
    dialog.close();run('resize:'+(op==='paperSize'?'canvas':'image'));return
   }
   if(op==='try')await runTool(r,values(body.querySelector('.toolFields')))
   if(op==='inspect')await inspect(r)
   if(op==='more'&&markNext!=null)await inspect(r,[...markPages,markNext])
   if(op==='previous'&&markPages.length>1)await inspect(r,markPages.slice(0,-1))
   if(op==='clearMarks'){
    checkedMarks.clear()
    for(const el of $$('#toolOutput [data-mark]:checked'))el.checked=false
    refreshMarks()
   }
   if(op==='pen'){desktop.takeBrush(project,r,values(body.querySelector('.toolFields')));dialog.close()}
   if(op==='selectMarks'){
    if(!project)throw Error(tr('请先打开工程，再选择笔迹。'))
    returnTo={...r,values:values(body.querySelector('.toolFields'))}
    filter='all';search.value='';groupList()
    const searchTool=items.find(it=>it.op==='find')
    const preferred=oneSource(r)?'stroke':r.op==='recolor'?'gradient':''
    await show({...searchTool,values:{kind:preferred}})
    if(chosen?.op==='find')await inspect(chosen)
   }
   if(op==='useMarks'){
    if(!checkedMarks.size)throw Error(tr('请勾选要修改的笔迹。'))
    picked=[...checkedMarks]
    pickedGradient=isGradient(body.querySelector('[data-key=kind]').value)
    const dest=returnTo||items.find(it=>it.op===(pickedGradient?'recolor':'update'))
    returnTo=null;filter='all';search.value='';groupList()
    await show(dest)
   }
  }
  function click(e){
   const target=e.target.closest('button')
   if(!target||!alive())return
   if(target.dataset.package!==undefined){
    returnTo=null
    busy(target,()=>browsePackage(catalog.packs[+target.dataset.package]));return
   }
   if(target.dataset.choice!==undefined){
    returnTo=null
    show(shown[+target.dataset.choice]).catch(warn)
   }
   if(target.dataset.tool==='pin')action('pin').catch(warn)
   else if(target.dataset.tool)busy(target,()=>action(target.dataset.tool))
   if(target.dataset.color&&/^#[a-f\d]{6}$/i.test(target.dataset.color)){
    setFG(target.dataset.color);toast(tr('前景色已更新'))
    target.classList.add('active')
   }
  }
  search.oninput=()=>{
   returnTo=null;groupList()
   if(!edited)show(shown[0]).catch(warn)
  }
  search.onkeydown=e=>{
   if(e.isComposing)return
   if(e.key==='ArrowDown'||e.key==='ArrowUp'||e.key==='Enter'){
    e.preventDefault();e.stopPropagation()
    if(e.key==='Enter'){body.querySelector('footer .primary')?.click();return}
    const nodes=[...list.querySelectorAll('[data-choice]')]
    const pos=nodes.findIndex(b=>b.getAttribute('aria-pressed')==='true')
    const next=nodes[pos+(e.key==='ArrowUp'?-1:1)]
    if(next){next.click();list.querySelector('[aria-pressed=true]')?.scrollIntoView({block:'nearest'})}
   }
  }
  body.oninput=e=>{
   if(e.target.hasAttribute('data-mark')){
    const el=e.target
    if(el.type==='radio')checkedMarks.clear()
    if(el.checked)checkedMarks.add(el.dataset.mark)
    else checkedMarks.delete(el.dataset.mark)
    refreshMarks()
    return
   }
   syncSwatch(e.target)
   if(!edited&&chosen&&e.target.closest('.toolFields')){
    ++serial
    const result=$('#toolOutput')
    if(result)result.innerHTML=''
    if($('#markActions')){
     $('#markActions').remove()
     body.querySelector('[data-tool=inspect]').hidden=false
    }
    renderCall()
   }
  }
  shell.onclick=click
  bar.querySelector('.shelfActions').onclick=click
  onModalEnd(()=>{
   serial++;loadNo++
   if(shell.isConnected)dialog.replaceChildren()
  })
  reload(initial).then(()=>{
   if(editor&&alive())specEditor(chosen,{...editor,title:tr('保存工具')})
  }).catch(warn)
 }
 return {open,form,values,request,syncSwatch,draftSpec,pathField,specFor,showSource}
})()
