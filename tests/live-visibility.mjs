import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {test} from 'node:test'
import vm from 'node:vm'

// Real live client and status poll. Drive IPC completion and visibility
// independently, including replies that straddle a minimize or restore.
const read=name=>readFileSync(new URL('../desktop/'+name,import.meta.url),'utf8')
const host=read('desktop.js')
const poll=host.slice(host.indexOf(' function poll('),host.indexOf(' const config=p=>'))
const after=()=>new Promise(resolve=>setImmediate(resolve))
const writer={id:4,path:'sheet.photomind',connected:true}
async function start(rows=[writer]){
 const hooks={},timers=new Map(),requests=[],queries=[],edits={inert:false}
 const listen=(name,fn)=>{hooks[name]=fn}
 const document={hidden:false,addEventListener:listen}
 const editor={id:1,native:true,path:writer.path}
 const desktop={send(cmd,_,args){
  assert.equal(cmd,'liveState')
  return new Promise(reply=>requests.push({reply,pixels:args.pixels}))
 }}
 const c=vm.createContext({
  window:{addEventListener:listen},document,current:editor,tabs:[editor],desktop,
  setTimeout(fn,ms){timers.set(fn,ms);return fn},clearTimeout(fn){timers.delete(fn)},
  page:{classList:{toggle(){},contains(){return edits.inert}}},
  $:selector=>selector==='#viewport'?{}:selector==='#replay'?editor.replay:null,$$:()=>[edits],
  gesture:null,liveMode:()=>'natural',dialog:{open:false},renderStatus(){},dirty:()=>false,
  idle:p=>!p.checking&&!p.pending,printError:assert.fail,toast:assert.fail,
  send(cmd,p){
   assert.equal(cmd,'status')
   assert.equal(p,editor)
   return new Promise(reply=>queries.push(reply))
  }
 })
 vm.runInContext(read('live.js')+'\nconst liveUI=photoMindLive\n'+poll+'\ndesktop.poll=poll',c)
 const boot=hooks.DOMContentLoaded()
 async function reply(rows=[]){
  const request=requests.shift()
  request.reply({enabled:true,selected:0,rows})
  await after()
 }
 await reply(rows)
 await boot
 return {editor,edits,requests,queries,reply,timers,desktop,live:c.photoMindLive,dialog:c.dialog,
  hide(hidden){document.hidden=hidden;hooks.visibilitychange()}}
}

test('a writer finishing while minimized hands back the editor under lock',async()=>{
 const t=await start()
 assert.ok(t.edits.inert)
 t.hide(true)
 await t.reply()
 assert.ok(t.edits.inert)
 assert.equal(t.queries.length,0)
 t.hide(false)
 assert.ok(t.edits.inert)
 assert.equal(t.editor.checking,true)
 assert.equal(t.queries.length,1)
 await t.reply()
 assert.ok(t.edits.inert)
 t.queries[0]({changed:false})
 await after()
 assert.ok(!t.edits.inert&&!t.editor.checking&&!t.editor.writer)
})

test('a hidden live request completing in the foreground does not impose a background wait',async()=>{
 const t=await start([])
 t.hide(true)
 assert.equal(t.requests.length,1)
 assert.equal(t.requests[0].pixels,false)
 t.hide(false)
 assert.equal(t.requests.length,1)
 await t.reply()
 assert.deepEqual([...t.timers.values()],[0])
})

test('a status request from before the lease cannot release the editor',async()=>{
 const t=await start([])
 const before=t.desktop.poll()
 assert.equal(t.queries.length,1)
 t.live.changed(true)
 await t.reply([writer])
 assert.ok(t.edits.inert)
 t.live.changed(true)
 await t.reply()
 assert.ok(t.edits.inert)
 t.queries[0]({changed:false})
 await before
 assert.equal(t.queries.length,2)
 assert.ok(t.edits.inert&&t.editor.checking)
 t.queries[1]({changed:false})
 await after()
 assert.ok(!t.edits.inert&&!t.editor.checking)
})

test('a new writer can acquire the sheet before the old handoff completes',async()=>{
 const t=await start()
 t.hide(true)
 await t.reply()
 t.hide(false)
 await t.reply([{...writer,id:6}])
 t.queries[0]({changed:false})
 await after()
 assert.equal(t.editor.writer,6)
 assert.ok(t.edits.inert)
})

test('a preview panel can close after a handoff without replacing its draft',async()=>{
 const t=await start()
 t.editor.panel={}
 t.live.changed(true)
 await t.reply()
 assert.ok(t.edits.inert)
 assert.equal(t.queries.length,1)
 t.queries[0]({changed:true})
 await after()
 assert.ok(t.editor.external&&t.editor.panel)
 assert.ok(!t.edits.inert&&!t.editor.writer&&!t.editor.checking)
})

test('a modal raised during handoff cannot silently drop a new disk revision',async()=>{
 const t=await start()
 t.live.changed(true)
 await t.reply()
 t.dialog.open=true
 t.queries[0]({changed:true})
 await after()
 assert.ok(t.editor.external&&!t.editor.checking)
})

test('a busy editor keeps its lock until a fresh status check can begin',async()=>{
 const t=await start()
 t.editor.pending=1
 t.live.changed(true)
 await t.reply()
 assert.ok(t.edits.inert)
 assert.equal(t.queries.length,0)
 t.editor.pending=0
 // The live connection may have been disabled by now. An ordinary
 // status tick must complete the handoff even without another push.
 const check=t.desktop.poll()
 assert.ok(t.edits.inert&&t.editor.checking)
 t.queries[0]({changed:false})
 await check
 assert.ok(!t.edits.inert&&!t.editor.writer&&!t.editor.checking)
})

test('opening the saved file cannot clear the current writer',async()=>{
 const t=await start()
 await t.desktop.poll(true)
 assert.ok(t.editor.writer&&t.edits.inert)
 assert.equal(t.queries.length,0)
})

test('paused replay stays at its current frame when a disk handoff arrives',async()=>{
 const t=await start()
 t.editor.replay={position:24}
 t.live.changed(true)
 await t.reply()
 t.queries[0]({changed:true})
 await after()
 assert.equal(t.editor.replay.position,24)
 assert.ok(t.editor.external&&!t.edits.inert&&!t.editor.checking)
 // A regular timer during replay leaves the frame alone.
 await t.desktop.poll()
 assert.equal(t.queries.length,1)
})
