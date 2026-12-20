'use strict'

// A single lookup for keyboard dispatch, menu hints and preferences.
// The optional editor only proposes changes while its page is open.
function createKeymap(tools,native){
 const commands=[]
 function group(section,items){
  for(const [id,label,...defaults] of items.filter(Boolean))commands.push({id,label,section,defaults})
 }
 group('常用',[
  ['session','新建会话','Alt+N'],['blank','新建画布','Alt+B'],['open',native?'打开工程或图像':'打开图像或草稿','Ctrl+O'],
  native&&['save','保存工程','Ctrl+S'],native&&['saveAs','另存为','Ctrl+Shift+S'],
  ['export','导出',native?'Ctrl+Alt+Shift+S':'Ctrl+S'],
  native&&['closeTab','关闭标签','Ctrl+W'],native&&['reopenTab','重新打开关闭的工程','Ctrl+Shift+T'],
  native&&['toolShelf','工具库','Ctrl+K'],native&&['plugins','管理插件','Ctrl+Shift+X'],['settings','打开设置','Ctrl+,']
 ])
 group('编辑',[
  ['undo','撤销','Ctrl+Z'],['redo','重做','Ctrl+Shift+Z','Ctrl+Y'],
  ['selectAll','全选','Ctrl+A'],['clear','取消选择','Ctrl+D'],
  ['add','新建图层','Ctrl+Shift+N'],['duplicate','复制图层','Ctrl+J'],
  native&&['resize:image','图像大小','Ctrl+Alt+I'],native&&['resize:canvas','画布大小','Ctrl+Alt+C']
 ])
 group('工具',[
  ...Object.entries(tools).map(([id,[label,key]])=>['tool:'+id,label,key,...(id==='move'?['V']:[])]),
  ['smaller','减小笔径','['],['larger','增大笔径',']'],['swap','交换前景色和背景色','X'],
  ['defaultColors','默认前景色和背景色','D'],['commands','画布快捷操作','/']
 ])
 group('视图',[
  ['fit','适应窗口','Ctrl+0','0'],['scale:100','原始大小','Ctrl+1','1'],
  ['in','放大','Ctrl+=','Ctrl+Shift+='],['out','缩小','Ctrl+-'],
  native&&['compare','试画与原稿对比','\\'],['play','回放'],['side','显示或隐藏面板'],['bar','显示或隐藏指令栏']
 ])
 const gestures=[
  ['取消本次操作','Esc'],['切换专注模式','Tab'],['平移画布','空格 + 拖动'],
  ['临时取色','Alt + 单击'],...(native?[['选画笔','画布上单击右键'],['切换标签','Ctrl + Tab']]:[])
 ]
 const reserved=new Set(['Ctrl+F','Ctrl+C','Ctrl+V','Ctrl+X','Alt+F4','Ctrl+Alt+Delete'])
 const valid=key=>/^(?:Ctrl\+)?(?:Alt\+)?(?:Shift\+)?(?:[A-Z0-9,./;'\x60\[\]\\=-]|F(?:[1-9]|1[0-2]))$/.test(key)&&!reserved.has(key)
 const punctuation={Backquote:'\x60',Minus:'-',Equal:'=',BracketLeft:'[',BracketRight:']',Backslash:'\\',Semicolon:';',Quote:"'",Comma:',',Period:'.',Slash:'/'}
 function chord(e){
  const key=punctuation[e.code]||(e.code?.startsWith('Digit')?e.code.slice(5):e.key==='+'?'=':e.key.toUpperCase())
  return (e.ctrlKey||e.metaKey?'Ctrl+':'')+(e.altKey?'Alt+':'')+(e.shiftKey?'Shift+':'')+key
 }
 const ids=new Set(commands.map(c=>c.id))
 let overrides={},keys=new Map(),bindings=new Map()
 function resolve(values){
  if(!values||Object.keys(values).some(id=>!ids.has(id)))throw Error('快捷键配置中有未知操作')
  const next=new Map(),lookup=new Map()
  for(const {id,defaults} of commands){
   const list=Object.hasOwn(values,id)?(values[id]===''?[]:[values[id]]):defaults
   for(const key of list){
    if(typeof key!=='string'||!valid(key))throw Error('不支持的按键 · '+id)
    if(lookup.has(key))throw Error('快捷键冲突 · '+key)
    lookup.set(key,id)
   }
   next.set(id,list)
  }
  return {next,lookup}
 }
 function apply(values){
  const {next,lookup}=resolve(values)
  overrides={...values};keys=next;bindings=lookup
 }
 apply({})
 const show=id=>(keys.get(id)||[]).join(' / ')
 function reference(){
  let section='',html=''
  for(const c of commands){
   if(section!==c.section){section=c.section;html+='<h3>'+section+'</h3>'}
   html+='<div class="prefrow">'+esc(c.label)+'<kbd>'+esc(show(c.id)||'未设置')+'</kbd></div>'
  }
  return html+fixed()
 }
 const fixed=()=>'<h3>操作手势</h3>'+gestures.map(([name,key])=>'<div class="prefrow">'+name+'<kbd>'+key+'</kbd></div>').join('')
 return {commands,chord,valid,apply,resolve,show,fixed,reference,get values(){return {...overrides}},
  match:e=>bindings.get(chord(e)),title:(id,name)=>name+(show(id)?'  '+show(id):''),
  hint:id=>show(id)?'<kbd>'+esc(keys.get(id)[0])+'</kbd>':''}
}
