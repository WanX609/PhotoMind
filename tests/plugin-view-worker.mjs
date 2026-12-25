import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import vm from 'node:vm'

// Exercise the actual request table, plugin command adapter and view lifecycle
// without a browser, native grants, global clocks or a sleeping test runner.
const read=name=>readFileSync(new URL('../desktop/'+name,import.meta.url),'utf8')
const host=read('desktop.js')
const section=(start,end)=>host.slice(host.indexOf(' function '+start+'('),host.indexOf(end,host.indexOf(' function '+start+'(')))
const adapter=section('send',' let accepting=')+section('resolvePacket',' function during(')
const pack={id:'test.delay',version:'1.0.0',view:'editor.status'}
const flush=()=>new Promise(resolve=>setImmediate(resolve))
function harness(){
 let now=0,next=0
 const exits=new Set(),timers=new Map(),listeners=new Set(),messages=[],workers=[],failures=[],renders=[]
 const doc={
  hidden:false,
  addEventListener(name,fn){if(name==='visibilitychange')listeners.add(fn);if(name==='pm-view-exit')exits.add(fn)},
  removeEventListener(name,fn){if(name==='visibilitychange')listeners.delete(fn);if(name==='pm-view-exit')exits.delete(fn)}
 }
 class Worker {
  constructor(){workers.push(this)}
  postMessage(message){this.message=message}
  respond(){this.onmessage({data:JSON.stringify({serial:this.message.serial,result:{text:'ok'}})})}
  terminate(){this.closed=true}
 }
 const context=vm.createContext({
  port:{postMessage:packet=>messages.push(packet)},waiting:new Map(),counter:0,
  AbortController,AbortSignal,Worker,document:doc,performance:{now:()=>now},tr:text=>text,
  navigator:{language:'zh-CN'},uiLanguage:{locale:'en'},
  setTimeout(fn,ms){timers.set(++next,{fn,at:now+ms});return next},
  clearTimeout(id){timers.delete(id)}
 })
 vm.runInContext(adapter+'\n'+read('plugins.js')+'\n'+read('view-worker.js').replaceAll('export ','')+
  '\n'+read('shortcut-editor.js').replace(/^import .*$/m,'').replace('export function','function')+
  '\nglobalThis.desktop={plugins:createPluginUI(send)}',context)
 const answer=(packet,data)=>context.resolvePacket({id:packet.id,result:{ok:true,data}})
 const reply=(packet,grant,mode={worker:''})=>answer(packet,grant?{activated:packet.body.id,grant,...mode}:true)
 const activate=(packet,grant='native')=>reply(packet,grant,{runtime:'process'})
 const respond=(packet,result={text:'ok'})=>answer(packet,{serial:packet.body.serial,result})
 function mount(input=true){
  const view=context.createViewWorker(pack,()=>{},(_model,grant)=>renders.push(grant),reason=>failures.push(reason))
  if(input)view.update({document:{version:1}})
  return view
 }
 function tick(ms){
  const end=now+ms
  for(;;){
   const event=[...timers].filter(([,t])=>t.at<=end).sort((a,b)=>a[1].at-b[1].at)[0]
   if(!event)break
   now=event[1].at;timers.delete(event[0]);event[1].fn()
  }
  now=end
 }
 function hidden(value){doc.hidden=value;for(const fn of listeners)fn()}
 return {mount,tick,hidden,reply,activate,answer,respond,workers,messages,timers,listeners,failures,renders,context,waiting:context.waiting,
  exited:detail=>{for(const fn of exits)fn({detail})},
  idle:()=>assert.equal(context.waiting.size+timers.size+listeners.size+exits.size,0),
  stats:()=>context.desktop.plugins.activity.get(pack.id)}
}

async function settings(h){
 const {context:c}=h
 const button={isConnected:true},note={},node={isConnected:true}
 let repair,end
 Object.assign(c,{
  keymap:{commands:[],apply(){}},renderHead(){},modal(){c.dialog.open=true},
  dialog:{open:false,querySelector(){return null}},onModalEnd(fn){end=fn},
  $:id=>id==='#bindingBackup'?button:note
 })
 const editor=c.openEditor(node,pack,c.desktop.plugins.command,(reason,fix)=>{repair=fix;h.failures.push(reason)})
 h.activate(h.messages[0],'editor')
 await flush()
 assert.equal(h.messages[1].body.op,'bindings')
 return {editor,button,note,close(){button.isConnected=false;c.dialog.open=false;end()},
  async openRepair(){
   c.resolvePacket({id:h.messages[1].id,result:{ok:true,data:{error:'broken',stamp:'old'}}})
   await flush()
   assert.equal(h.messages[2].body.op,'release')
   h.reply(h.messages[2])
   repair()
   button.onclick()
   assert.equal(h.messages[3].body.op,'activate')
  }}
}

for(const reason of ['close','timeout']){
 test(reason+' while loading key bindings releases the view before a worker starts',async()=>{
  const h=harness(),pane=await settings(h)
  if(reason==='close')pane.editor.dispose()
  else h.tick(3500)
  await flush()
  assert.deepEqual(h.failures,reason==='close'?[]:['快捷键插件 · 响应超时'])
  assert.equal(h.messages[2].body.grant,'editor')
  h.reply(h.messages[2])
  assert.equal(h.workers.length+h.waiting.size+h.timers.size+h.listeners.size,0)
 })
 test(reason+' while requesting repair cannot run the restore command on a late grant',async()=>{
  const h=harness(),pane=await settings(h)
  await pane.openRepair()
  if(reason==='close')pane.close()
  else h.tick(3500)
  await flush()
  assert.equal(h.waiting.size,0)
  if(reason==='timeout'){
   assert.equal(pane.note.textContent,'响应超时')
   assert.equal(pane.button.disabled,false)
  }
  h.activate(h.messages[3],'late')
  await flush()
  assert.equal(h.messages.length,5)
  assert.equal(h.messages[4].body.op,'release')
  assert.equal(h.messages[4].body.grant,'late')
  h.reply(h.messages[4])
  assert.equal(h.waiting.size+h.timers.size+h.listeners.size,0)
 })
}

test('an activation that never replies cannot keep its request or view alive',async()=>{
 const h=harness()
 h.mount()
 h.tick(3499);assert.equal(h.waiting.size,1)
 h.tick(1);await flush()
 assert.deepEqual(h.failures,['响应超时'])
 assert.equal(h.waiting.size,0)
 assert.equal(h.stats().running,0)
 assert.equal(h.timers.size+h.listeners.size,0)
})

for(const action of ['dispose','timeout']){
 test(action+' during activation releases only its late token after a successful retry',async()=>{
  const h=harness()
  const first=h.mount()
  if(action==='dispose')first.dispose()
  else h.tick(3500)
  assert.equal(h.waiting.size,0)
  const retry=h.mount()
  h.reply(h.messages[1],'new');await flush()
  h.reply(h.messages[0],'old');await flush()
  assert.equal(h.messages[2].body.grant,'old')
  assert.equal(h.waiting.size,0)
  h.reply(h.messages[2])
  assert.equal(h.workers.length,1)
  h.workers[0].respond()
  assert.deepEqual(h.renders,['new'])
  assert.equal(h.stats().running,1)
  retry.dispose();retry.dispose()
  assert.equal(h.messages[3].body.grant,'new')
  h.reply(h.messages[3]);await flush()
  assert.equal(h.messages.length,4)
  assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
 })
}

test('a reply delivered just before disposal releases its grant without starting a worker',async()=>{
 const h=harness(),view=h.mount()
 h.reply(h.messages[0],'late')
 view.dispose();await flush()
 assert.equal(h.workers.length,0)
 assert.equal(h.messages[1].body.grant,'late')
 // A missing acknowledgement cannot retain the retired view or its request.
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
})

test('activation and the first render share one visible-time budget',async()=>{
 const h=harness()
 h.mount();h.tick(2500);h.reply(h.messages[0],'slow');await flush()
 h.tick(999);assert.equal(h.failures.length,0)
 h.tick(1);assert.equal(h.failures.length,1)
 assert.equal(h.workers[0].closed,true)
 assert.equal(h.messages[1].body.grant,'slow')
})

test('hidden time is excluded from both activation and subsequent render deadlines',async()=>{
 const h=harness(),view=h.mount()
 h.tick(1900);h.hidden(true);h.tick(20000);h.reply(h.messages[0],'active');await flush()
 assert.equal(h.workers.length,0)
 h.hidden(false);h.tick(1500);h.workers[0].respond()
 assert.equal(h.renders.length,1)
 h.tick(1100);view.update({document:{version:2}})
 h.tick(1300);h.hidden(true);h.tick(12000);h.hidden(false);h.tick(199)
 assert.equal(h.failures.length,0)
 h.tick(1);assert.deepEqual(h.failures,['响应超时'])
 assert.equal(h.stats().running,0)
})

test('a view with no input waits after activation without expiring',async()=>{
 const h=harness(),view=h.mount(false)
 h.tick(2700);h.reply(h.messages[0],'first');await flush()
 h.tick(30000);h.hidden(true);h.hidden(false);h.tick(30000)
 assert.equal(h.failures.length,0)
 assert.equal(h.workers.length+h.timers.size,0)
 view.update({document:{version:1}})
 h.tick(799)
 h.workers[0].respond()
 assert.equal(h.renders.length,1)
 view.dispose()
})

test('an initially hidden view neither requests a grant nor starts a script',async()=>{
 const h=harness()
 h.hidden(true)
 const skipped=h.mount()
 skipped.dispose()
 const active=h.mount()
 active.update({version:2})
 h.tick(30000)
 assert.equal(h.timers.size+h.waiting.size+h.messages.length+h.workers.length,0)
 assert.equal(h.stats(),undefined)
 h.hidden(false);h.hidden(false)
 assert.equal(h.messages.length,1)
 assert.equal(h.stats().starts,1)
 h.hidden(true);h.reply(h.messages[0],'active');await flush()
 active.update({version:3})
 assert.equal(h.workers.length+h.timers.size,0)
 h.hidden(false)
 assert.equal(h.workers.length,1)
 assert.equal(h.workers[0].message.state.version,3)
 h.workers[0].respond()
 active.dispose()
 assert.equal(h.messages[1].body.grant,'active')
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
})

test('disposing a prepared view without input releases its grant without running code',async()=>{
 const h=harness(),view=h.mount(false)
 h.reply(h.messages[0],'unused');await flush()
 view.dispose()
 view.update({version:2});h.hidden(false)
 assert.equal(h.messages[1].body.grant,'unused')
 assert.equal(h.stats().running,0)
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size+h.workers.length,0)
})

test('a panel closed before the deferred toggle ignores late activation and can reopen',async()=>{
 const h=harness()
 let section,resize
 const element=()=>({dataset:{},append(){},replaceChildren(){},remove(){},isConnected:true})
 h.context.document.createElement=element
 h.context.ResizeObserver=class{
  constructor(fn){resize=()=>fn([{contentRect:{width:128}}])}
  observe(){}
  disconnect(){}
 }
 const panel=h.context.panelView({...pack,view:'editor.panel'},{append(node){section=node}})
 panel.update({version:1})
 section.open=true;section.ontoggle();resize()
 section.open=false
 h.reply(h.messages[0],'first');await flush()
 assert.equal(h.workers.length,0)
 assert.equal(h.messages[1].body.grant,'first')
 section.ontoggle()
 section.open=true;section.ontoggle();resize()
 h.reply(h.messages[2],'second');await flush()
 assert.equal(h.workers.length,1)
 assert.equal(h.workers[0].message.state.version,1)
 panel.dispose()
 assert.equal(h.messages[3].body.grant,'second')
 assert.equal(h.stats().running,0)
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
})

test('a failed send retires one view without dropping the same frame for its neighbour',async()=>{
 const h=harness(),other={...pack,id:'test.neighbour'}
 const views=h.context.visibleViews(p=>h.context.createViewWorker(p,()=>{},
  (_model,grant)=>h.renders.push(grant),reason=>h.failures.push(reason)))
 views.sync([pack,other])
 h.reply(h.messages[0],'first')
 h.reply(h.messages[1],'second')
 await flush()
 views.update({version:1})
 for(const worker of h.workers)worker.respond()
 h.tick(100)
 h.workers[0].postMessage=()=>{throw new DOMException('port unavailable','DataCloneError')}
 views.update({version:2})
 assert.equal(h.workers[1].message.state.version,2)
 h.workers[1].respond()
 assert.deepEqual(h.renders,['first','second','second'])
 assert.deepEqual(h.failures,['消息无效'])
 assert.equal(h.stats().running,0)
 assert.equal(h.workers[0].closed,true)
 assert.equal(h.messages[2].body.grant,'first')
 h.reply(h.messages[2])
 views.dispose()
 assert.equal(h.messages[3].body.grant,'second')
 h.reply(h.messages[3])
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
})

test('no free worker slot releases the grant and permits a clean restart',async()=>{
 const h=harness(),available=h.context.Worker
 h.context.Worker=class{constructor(){throw new DOMException('capacity','QuotaExceededError')}}
 const first=h.mount()
 h.reply(h.messages[0],'blocked')
 await flush()
 first.dispose()
 assert.equal(h.stats().errors,1)
 assert.equal(h.stats().running,0)
 assert.equal(h.messages[1].body.grant,'blocked')
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
 h.context.Worker=available
 const retry=h.mount()
 h.reply(h.messages[2],'retry')
 await flush()
 h.workers[0].respond()
 assert.deepEqual(h.renders,['retry'])
 retry.dispose()
 assert.equal(h.messages[3].body.grant,'retry')
 assert.equal(h.waiting.size+h.listeners.size+h.timers.size,0)
})

test('a blocked hidden render is retired and only the latest state restarts with the same grant',async()=>{
 const h=harness(),view=h.mount()
 h.reply(h.messages[0],'active');await flush()
 const old=h.workers[0]
 h.tick(600);h.hidden(true)
 view.update({version:2})
 view.update({version:3})
 h.tick(3500)
 assert.equal(old.closed,true)
 old.respond()
 assert.deepEqual(h.renders,[])
 assert.equal(h.workers.length,1)
 assert.equal(h.failures.length,0)
 h.tick(10000);h.hidden(false)
 assert.equal(h.workers.length,2)
 assert.equal(h.messages.length,1)
 assert.equal(h.workers[1].message.state.version,3)
 old.onerror({preventDefault(){}})
 old.onmessageerror()
 old.respond()
 assert.equal(h.failures.length,0)
 assert.equal(h.renders.length,0)
 h.workers[1].respond()
 assert.deepEqual(h.renders,['active'])
 assert.equal(h.stats().replies,1)
 assert.equal(h.stats().first,14100)
 view.dispose()
 assert.equal(h.stats().running,0)
 assert.equal(h.messages.length,2)
 assert.equal(h.workers[1].closed,true)
})

test('a restarted worker cannot refresh the visible response budget by hiding again',async()=>{
 const h=harness(),view=h.mount()
 h.tick(1100);h.reply(h.messages[0],'one');await flush()
 for(let i=0;i<2;i++){
  h.tick(800);h.hidden(true);h.tick(4000)
  assert.equal(h.workers[i].closed,true)
  h.hidden(false)
 }
 assert.equal(h.workers.length,3)
 assert.equal(h.workers[2].message.state.document.version,1)
 h.tick(799);assert.equal(h.failures.length,0)
 h.tick(1);assert.deepEqual(h.failures,['响应超时'])
 assert.equal(h.workers[2].closed,true)
 assert.equal(h.messages.length,2)
 view.dispose()
})

test('hidden replies and short hides preserve a responsive worker, disposal never wakes it',async()=>{
 const h=harness(),view=h.mount()
 h.reply(h.messages[0],'active');await flush()
 h.hidden(true);h.tick(80);h.workers[0].respond()
 h.tick(10000);assert.equal(h.workers[0].closed,undefined)
 h.hidden(false);view.update({version:2})
 h.hidden(true);h.tick(100);h.hidden(false)
 h.workers[0].respond()
 h.tick(4000)
 assert.equal(h.workers.length,1)
 assert.deepEqual(h.renders,['active','active'])
 view.update({version:3});h.hidden(true)
 view.dispose();h.hidden(false);h.tick(10000)
 assert.equal(h.workers[0].closed,true)
 assert.equal(h.workers.length,1)
 assert.equal(h.stats().running,0)
 assert.deepEqual(h.failures,[])
})

test('only a compatible activation with worker source can launch a data worker',async()=>{
 for(const mode of [{},{runtime:'worker'},{runtime:'unknown',worker:''}]){
  const h=harness()
  h.mount()
  h.reply(h.messages[0],'invalid',mode);await flush()
  assert.deepEqual(h.failures,['消息无效'])
  assert.equal(h.workers.length,0)
  assert.equal(h.messages[1].body.op,'release')
  h.idle()
 }
 for(const bad of [{serial:1,result:{}},'x'.repeat(1025),'bad json']){
  const h=harness()
  h.mount()
  h.reply(h.messages[0],'legacy',{runtime:'worker',worker:''});await flush()
  const worker=h.workers[0]
  assert.deepEqual(Object.keys(worker.message),['serial','state'])
  worker.onmessage({data:bad})
  assert.deepEqual(h.failures,['返回内容无效'])
  assert.equal(worker.closed,true)
  h.idle()
 }
})

test('process views wait for visible input and pace bursts using only the newest state',async()=>{
 const h=harness(),frames=[]
 h.hidden(true)
 const view=h.context.createViewWorker(pack,()=>{},(model,grant,sent)=>frames.push({model,grant,sent}),assert.fail)
 h.tick(12000)
 assert.equal(h.messages.length,0)
 h.hidden(false);h.activate(h.messages[0]);await flush()
 h.tick(12000)
 assert.equal(h.messages.length,1)
 h.hidden(true)
 const first={document:{version:1}}
 view.update(first)
 assert.equal(h.messages.length,1)
 h.hidden(false)
 const request=h.messages[1]
 assert.deepEqual(JSON.parse(JSON.stringify(request.body)),{
  op:'render',id:pack.id,grant:'native',serial:1,locale:'zh-CN',state:{document:{version:1},locale:'en'}
 })
 for(let version=2;version<=100;version++)view.update({document:{version}})
 assert.equal(h.messages.length,2)
 h.tick(100);h.respond(request);await flush()
 assert.equal(frames[0].sent,first)
 assert.equal(frames[0].model.text,'ok')
 const last={document:{version:101}}
 view.update(last)
 h.tick(299)
 assert.equal(h.messages.length,2)
 h.tick(1)
 assert.equal(h.messages[2].body.serial,2)
 assert.equal(h.messages[2].body.state.document.version,101)
 h.respond(h.messages[2]);await flush()
 assert.equal(frames[1].sent,last)
 assert.equal(frames[1].grant,'native')
 assert.equal(h.stats().replies,2)
 assert.equal(h.stats().merged,99)
 assert.equal(h.stats().peak,100)
 assert.equal(h.workers.length,0)
 view.dispose()
 assert.equal(h.messages[3].body.op,'release')
 h.idle()
})

test('late process activation and an already settled render cannot affect a replacement view',async()=>{
 const h=harness(),old=h.mount()
 old.dispose()
 const first=h.mount()
 h.activate(h.messages[1],'first');await flush()
 h.activate(h.messages[0],'old');await flush()
 assert.equal(h.messages[3].body.grant,'old')
 h.respond(h.messages[2])
 first.dispose()
 const second=h.mount()
 h.activate(h.messages[5],'second');await flush()
 assert.deepEqual(h.renders,[])
 h.respond(h.messages[6]);await flush()
 assert.deepEqual(h.renders,['second'])
 second.dispose();second.dispose()
 assert.deepEqual(h.messages.filter(m=>m.body.op==='release').map(m=>m.body.grant),['old','first','second'])
 assert.deepEqual(h.failures,[])
 h.idle()
})

for(const first of [true,false]){
 test('native timeout aborts the '+(first?'first':'next')+' render and ignores its late reply',async()=>{
  const h=harness(),view=h.mount()
  h.tick(2500);h.activate(h.messages[0]);await flush()
  if(!first){
   h.respond(h.messages[1]);await flush()
   h.tick(100)
   view.update({version:2})
  }
  h.tick(first?999:1499)
  assert.deepEqual(h.failures,[])
  h.tick(1)
  assert.deepEqual(h.failures,['响应超时'])
  const request=h.messages.at(-2)
  assert.equal(request.body.op,'render')
  assert.equal(h.messages.at(-1).body.op,'release')
  h.respond(request);await flush()
  assert.equal(h.renders.length,first?0:1)
  assert.equal(h.stats().running,0)
  h.idle()
 })
}

test('a hidden native render suspends once, keeps its grant and ignores old replies on resume',async()=>{
 const h=harness(),view=h.mount()
 h.activate(h.messages[0]);await flush()
 h.tick(600);h.hidden(true)
 view.update({version:2})
 assert.equal(h.messages.length,3)
 // The host deadline began before hiding. Withdraw immediately, ignore late data.
 h.respond(h.messages[1]);h.tick(3500)
 view.update({version:3})
 h.tick(10000)
 assert.equal(h.messages.length,3)
 assert.equal(h.messages[2].body.op,'suspend')
 assert.equal(h.messages[2].body.grant,'native')
 assert.equal(h.waiting.size,0)
 h.hidden(false);await flush()
 assert.equal(h.messages[3].body.state.version,3)
 assert.equal(h.messages[3].body.serial,2)
 assert.equal(h.messages[3].body.grant,'native')
 assert.deepEqual(h.renders,[])
 h.tick(2899);h.respond(h.messages[3]);await flush()
 assert.deepEqual(h.renders,['native'])
 h.tick(1000);view.update({version:4})
 h.tick(1300);h.hidden(true)
 assert.equal(h.messages[5].body.op,'suspend')
 h.tick(1500)
 assert.equal(h.waiting.size,0)
 h.hidden(false);h.respond(h.messages[4]);await flush()
 assert.equal(h.messages[6].body.state.version,4)
 assert.equal(h.stats().replies,1)
 h.tick(199);assert.deepEqual(h.failures,[])
 h.tick(1);assert.deepEqual(h.failures,['响应超时'])
 assert.equal(h.messages[7].body.op,'release')
 assert.equal(h.stats().starts,1)
 h.idle()
})

test('hiding an idle process keeps its state and disposal releases it only once',async()=>{
 const h=harness(),view=h.mount()
 h.activate(h.messages[0]);await flush()
 h.respond(h.messages[1]);await flush()
 h.hidden(true);h.tick(10000);h.hidden(false)
 view.update({version:2})
 view.dispose();h.hidden(true);h.tick(10000);h.hidden(false)
 h.respond(h.messages[2]);await flush()
 assert.deepEqual(h.messages.map(m=>m.body.op),['activate','render','render','release'])
 assert.deepEqual(h.renders,['native'])
 assert.deepEqual(h.failures,[])
 h.idle()
})

test('an idle process exit invalidates only its own view without waiting for another update',async()=>{
 const h=harness(),view=h.mount()
 h.activate(h.messages[0]);await flush()
 h.respond(h.messages[1]);await flush()
 h.exited('different')
 assert.deepEqual(h.failures,[])
 h.exited('native');h.exited('native')
 assert.deepEqual(h.failures,['脚本运行失败'])
 assert.deepEqual(h.messages.map(m=>m.body.op),['activate','render','release'])
 view.dispose()
 h.idle()
})

test('bad native input fails synchronously before WebView2 can silently omit it',async()=>{
 const cycle={}
 cycle.next=cycle
 for(const document of [()=>{},{layers:[{bad:Symbol()}]},1n,cycle]){
  const h=harness(),view=h.mount()
  h.activate(h.messages[0]);await flush()
  h.respond(h.messages[1]);await flush()
  h.tick(100)
  view.update({document})
  assert.deepEqual(h.failures,['消息无效'])
  assert.deepEqual(h.messages.map(m=>m.body.op),['activate','render','release'])
  assert.equal(h.stats().replies,1)
  h.idle()
 }
})

test('a rejected or malformed process reply retires only that view without a worker fallback',async()=>{
 for(const invalid of [null,{serial:0,result:{}},{serial:1,result:[]},{serial:1,result:null}]){
  const h=harness(),other={...pack,id:'test.other'}
  const views=h.context.visibleViews(p=>h.context.createViewWorker(p,()=>{},
   (_model,grant)=>h.renders.push(grant),reason=>h.failures.push(reason)))
  views.sync([pack,other])
  h.activate(h.messages[0],'first')
  h.activate(h.messages[1],'second')
  await flush()
  views.update({frame:{layer:undefined,layers:[{text:'one'}]}})
  if(invalid)h.answer(h.messages[2],invalid)
  else h.context.resolvePacket({id:h.messages[2].id,result:{ok:false,error:'isolated process stopped'}})
  h.respond(h.messages[3]);await flush()
  assert.deepEqual(h.renders,['second'])
  assert.deepEqual(h.failures,[invalid?'返回内容无效':'脚本运行失败'])
  assert.equal(h.workers.length,0)
  assert.equal(h.stats().running,0)
  assert.equal(h.messages[4].body.grant,'first')
  views.dispose()
  assert.equal(h.messages[5].body.grant,'second')
  h.idle()
 }
})
