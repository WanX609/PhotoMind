// One real WebView launch per stage, with an isolated desktop profile.
(async()=>{
 const {stage,locale,filter,example,loadMs,languageWaited,languageChars}=window.__languageTest
 const report={stage,locale,ok:false,errors:[],width:innerWidth,loadMs,languageWaited,languageChars}
 const assert=(v,msg)=>{if(!v)throw Error(msg)}
 const delay=ms=>new Promise(r=>setTimeout(r,ms))
 const wait=async(fn,why)=>{
  const start=performance.now()
  while(!fn()){
   if(performance.now()-start>12000)throw Error(why+' '+($('#toast')?.textContent||''))
   await delay(25)
  }
 }
 const capture=async id=>{
  await delay(120)
  await desktop.send('capture',null,{name:'locale-'+stage+'-'+id})
 }
 function fits(selector){
  const n=$(selector)
  assert(n?.clientWidth&&n.scrollWidth<=n.clientWidth+1,selector+' overflow '+n?.scrollWidth+'/'+n?.clientWidth)
 }
 window.addEventListener('error',e=>report.errors.push(e.message))
 window.addEventListener('unhandledrejection',e=>report.errors.push(String(e.reason)))
 const id='photomind.languages'
 const ja=id+'.ja',ko=id+'.ko'
 async function add(key){
  const preview=await plugin('official',{id:key})
  await plugin('install',{id:key,ticket:preview.ticket})
  return plugin('enable',{id:key})
 }
 function tags(data,key){
  return data.state.active.find(p=>p.id===key)?.languages.join(',')
 }
 async function plugin(op,args={}){
  const data=await desktop.plugins.command({op,id,...args})
  if(data.state)desktop.plugins.use(data.state.active,data.state.bindings)
  return data
 }
 async function reject(call){
  let blocked=false
  try{await call()}catch{blocked=true}
  assert(blocked,'expected rejection')
 }
 async function settings(next){
  connection('appearance')
  await wait(()=>$('#uiLanguage'),'missing language picker')
  const picker=$('#uiLanguage')
  assert(picker.value===uiLanguage.preference,'preference not selected')
  fits('.prefContent')
  fits('.languageRow')
  report.languages=Array.from(picker.options,o=>o.value)
  report.notice=$('#languageNotice').textContent
  if(next){
   picker.value=next
   assert(picker.value===next,'missing choice '+next)
   picker.dispatchEvent(new Event('change',{bubbles:true}))
   await wait(()=>!picker.disabled&&uiLanguage.preference===next,'preference not saved')
   assert(uiLanguage.locale===locale,'unrequested reload')
   if(next!=='system')assert($('#languageNotice').textContent,'missing restart information')
  }
  await capture('settings')
 }
 async function paint(){
  const name='图层 {0} · '+stage
  const p=await desktop.create(name,640,400,'白色')
  assert(current===p&&p.native&&p.layers.at(-1).name===tr('图层 1'),'new layer '+p.layers.at(-1)?.name)
  await capture('editor')
  for(const s of ['#head','.options','.status'])fits(s)
  run('tip',$('[data-act="tip"]'))
  const brushButton=$('.brushMenu [data-keyword="dry_knife"]')
  assert(brushButton?.textContent.trim()===desktopTips.dry_knife,'brush label')
  brushButton.click()
  assert(tip==='dry_knife'&&$('.tipName').textContent===desktopTips[tip],'brush key')
  const v=$('#viewport'),grab=v.setPointerCapture
  v.setPointerCapture=()=>{}
  function event(kind,x,y){
   const rect=v.getBoundingClientRect()
   v.dispatchEvent(new PointerEvent(kind,{pointerId:1,pointerType:'mouse',bubbles:true,
    clientX:rect.left+p.left+x*p.zoom,clientY:rect.top+p.top+y*p.zoom,button:0}))
  }
  event('pointerdown',20,45);event('pointermove',180,80);event('pointerup',280,130)
  v.setPointerCapture=grab
  await p.queue
  assert(p.layers.at(-1).count===1,'stroke')
  for(const shiftKey of [false,true]){
   v.dispatchEvent(new KeyboardEvent('keydown',{key:shiftKey?'Z':'z',ctrlKey:true,shiftKey,bubbles:true,cancelable:true}))
   await p.queue
   assert(p.layers.at(-1).count===(shiftKey?1:0),'history '+shiftKey)
  }
  assert(localCommand(tr('新建图层'))==='add'&&localCommand('新建图层')==='add','local command')
  assert(await desktop.saveProject(p,false,'Codex'),'save')
  assert(p.name===name,'changed project title '+p.name)
  report.file=p.path
  run('export')
  await capture('export')
  run('deliver:png')
  await p.queue;await p.exportTask
  connection('locations')
  await wait(()=>$('#ExportsPath'),'missing export path')
  const dest=$('#ExportsPath')
  const expected=p.path.slice(0,p.path.lastIndexOf('\\')+1)+'导出'
  assert(dest.textContent===expected,'translated export path: '+dest.textContent)
  assert(dest.closest('.locationGroup').querySelector('p').textContent===
    tr('图片、视频和交付包都存到这里，同名文件自动编号。'),'wrong destination hint')
  report.painted=true
 }
 try{
  await wait(()=>desktop.enginePath()&&$('.tabs .tab'),'startup')
  const native=await desktop.send('measure')
  report.ready=native.ms
  report.privateWorkingSetMiB=native.privateWorkingSetMiB
  report.worker=native.worker
  assert(!native.worker,'language started engine')
  if(locale==='zh-CN')assert(languageChars<512,'source locale loaded a catalog')
  assert(document.documentElement.lang===locale&&uiLanguage.locale===locale,'native and web language')
  assert(filter===tr('PhotoMind 原生工程')+'|*.photomind'&&example===tr('重新定位 {0}','{1}.photomind'),'native lookup')
  assert(tr('未知标签')==='未知标签'&&tr('保存「{0}」的修改？','{1}').includes('{1}'),'fallback or nested formatting')
  for(const cmd of ['新建透明画布','new transparent canvas','新規透明キャンバス','새 투명 캔버스']){
   const [,w,h,bg,brief]=canvasRequest(cmd+' 640×400',sizes[0])
   assert(w===640&&h===400&&bg==='透明'&&!brief,'setup '+cmd)
   const painting=cmd+' 640×400 — 青い花 {1} · sketch'
   assert(canvasRequest(painting,sizes[0]).at(-1)===painting,'lost creative brief')
  }
  const named=canvasRequest('Create a new canvas 640x400 named "Lake at dusk"',sizes[0])
  assert(named[0]==='Lake at dusk'&&!named.at(-1),'quoted title')
  report.heading=$('.tabs .tab').textContent.trim()
  assert(report.heading===tr('主会话'),'home title: '+report.heading)
  if([2,3,5].includes(stage)){
   connection('plugins')
   await wait(()=>$('#packSearch'),'plugin search')
   const search=$('#packSearch').placeholder,more=$('[data-plugin="directory"]').textContent
   assert(search===tr('搜索插件')&&more===tr('获取更多插件'),'untranslated plugin controls')
   if(stage!==2)assert((stage===3?/[ぁ-んァ-ヶ]/:/[가-힣]/).test(search+more),'unexpected English fallback')
   fits('.packFind')
   report.pluginSearch=search
  }
  if(stage===1){
   await reject(()=>desktop.send('language',null,{locale:'../en'}))
   await reject(()=>desktop.send('language',null,{locale:'ja'}))
   await settings('en')
  }else if(stage===2){
   assert(tr('{0} 个图层',1)==='1 layer'&&tr('{0} 个图层',2)==='2 layers','plurals')
   assert(tr.context('settings','应用')==='Application'&&tr('应用')==='Apply','context')
   assert(localCommand('NEW LAYER')==='add','case-insensitive command')
   await wait(()=>$('#pluginPane [data-pack="'+ja+'"]'),'catalog')
   assert(!$('#pluginPane [data-pack="'+id+'"]')&&$('#pluginPane [data-pack="'+ko+'"]'),'legacy catalog entry')
   await capture('plugins')
   const row=op=>$('#pluginPane [data-pack="'+ja+'"] [data-plugin="'+op+'"]')
   row('official').click()
   await wait(()=>$('#pluginPane [data-plugin="install"]'),'language pack review')
   assert($('#pluginPane details').textContent.includes('日本語'),'language names missing')
   $('#pluginPane [data-plugin="install"]').click()
   await wait(()=>row('enable'),'auto-enabled')
   await reject(()=>desktop.send('language',null,{locale:'ko'}))
   row('enable').click()
   await wait(()=>row('disable'),'enable')
   await reject(()=>desktop.send('language',null,{locale:'ko'}))
   const on=await plugin('list'),pack=on.state.active.find(p=>p.id===ja)
   assert(JSON.stringify(on.state).length<10000&&!pack.view&&tags(on,ja)==='ja','large contribution')
   await reject(()=>plugin('activate',{id:ja,version:pack.version}))
   $('#pluginPane [data-pack="'+ja+'"] [data-act="settings"]').click()
   await wait(()=>$('#uiLanguage'),'go to display language')
   const mixed=await add(id)
   assert(tags(mixed,id)==='ko'&&tags(mixed,ja)==='ja','split pack must win regardless of install order')
   assert(tags(await plugin('remove',{id:ja}),id)==='ja,ko','legacy fallback')
   await settings('ja')
  }else if(stage===13){
   const version=data=>data.state.active.find(p=>p.id===id)?.version
   const before=version(await plugin('list'))
   const update=async()=>{
    const next=await plugin('check')
    assert(next.update&&!next.expanded&&next.pack.version!==before,'missing independent update')
    const data=await plugin('install',{ticket:next.ticket})
    assert(version(data)===next.pack.version&&data.state.installed.find(r=>r.pack.id===id)?.previous===before,'update did not preserve state')
    assert(uiLanguage.notice()===tr('语言包将在下次启动时更新。'),'missing language update notice')
    return version(data)
   }
   const after=await update()
   assert(version(await plugin('rollback'))===before&&!uiLanguage.notice(),'rollback failed')
   assert(await update()===after,'reinstall failed')
   report.updated=[before,after]
  }else if(stage===3){
   await settings('ko')
  }else if(stage===4){
   run('directory')
   const name='图层 {0} · 1'
   const card=()=>$$('.projectEntry').find(c=>c.querySelector('.detail .cut').textContent===name)
   await wait(()=>card(),'previous project')
   card().querySelector('.sample').click()
   await wait(()=>current.native&&current.name===name,'reopen in Korean')
   assert(current.layers.at(-1).name==='图层 1'&&current.layers.at(-1).count===1&&!dirty(current),'layer name or stroke changed')
   await settings('system')
  }else if(stage===5){
   await settings('ja')
   await plugin('disable')
  }else if(stage===6){
   await settings()
   assert(uiLanguage.preference==='ja'&&!report.languages.includes('ko')&&report.notice,'disabled pack')
   await plugin('enable')
   assert(uiLanguage.notice()===tr('重启 PhotoMind 后生效。'),'stale warning after re-enabling')
  }else if(stage===7){
   await settings()
   assert(uiLanguage.preference==='ja'&&report.notice,'missing package recovery')
  }else if(stage===8){
   await settings()
   assert(!report.notice,'restored package')
   await plugin('remove')
  }else if(stage===9){
   await settings('zh-CN')
   assert(report.notice,'removed pack recovery')
  }else if(stage===14){
   await add(id)
   const mixed=await add(ja)
   assert(tags(mixed,id)==='ko'&&tags(mixed,ja)==='ja','duplicate Japanese provider')
   const all=await add(ko)
   assert(tags(all,id)===''&&tags(all,ko)==='ko'&&tags(all,ja)==='ja','ambiguous language choices')
   await settings('ja')
  }else if(stage===15){
   assert(tr('与本机 Agent 共享')==='ローカルのエージェントと共有','wrong provider')
   await settings()
   assert(!report.notice,'unexpected fallback')
  }else if(stage===16){
   assert(tr('与本机 Agent 共享')==='Share with local agents','corrupt pack did not fall back')
   await settings('ko')
  }else if(stage===17){
   assert(tr('与本机 Agent 共享')==='로컬 에이전트와 공유','wrong Korean provider')
   const remaining=await plugin('remove')
   assert(tags(remaining,ko)==='ko'&&tags(remaining,ja)==='ja','lost replacement')
   await plugin('disable',{id:ja})
   await settings()
   assert(!report.languages.includes('ja')&&report.languages.includes('ko')&&!report.notice,'coupled packs')
  }else if(stage>=10){
   await settings()
   if(stage>10)assert(uiLanguage.preference==='system','invalid preference not ignored')
  }
  if(stage<=4)await paint()
  assert(!report.errors.length,report.errors.join(', '))
  report.ok=true
 }catch(e){
  report.failure=String(e)+' '+(e.stack||'')
  await capture('failure').catch(()=>{})
 }
 window.__report=report
})()
