'use strict'

// Source-text lookup at explicit UI call sites only. No DOM observer, string
// evaluation, network request or scan of user content. Formatting is one pass,
// so a project named "{1}" is still "{1}" after substitution.
const uiLanguage=(()=>{
 const source='zh-CN',base='en',host=globalThis.photoMindLocale
 const state=host||{system:navigator.language,preference:'system'}
 if(!host)try{state.preference=localStorage.getItem('photomind.ui.language')||'system'}catch{}
 if(!host&&!['system',source,base].includes(state.preference))state.preference='system'
 let extras=new Map()
 function resolve(tag){
  while(tag){
   if(tag===source||tag===base||extras.has(tag))return tag
   const end=tag.lastIndexOf('-')
   if(end<0)break
   tag=tag.slice(0,end)
  }
  return tag==='zh'?source:base
 }
 const locale=state.locale||resolve(state.preference==='system'?state.system:state.preference)
 const table=host?host.messages:locale===base&&typeof previewMessages!=='undefined'?previewMessages:null
 if(table)Object.freeze(Object.setPrototypeOf(table,null))
 const plural=locale==='en'?new Intl.PluralRules(locale):null
 function text(key,...args){
  let value=table?.[key]??key
  if(!args.length)return value
  if(plural&&table?.[key+'#one']&&plural.select(Number(args[0]))==='one')value=table[key+'#one']
  return value.replace(/\{([0-9])\}/g,(_,i)=>String(args[i]))
 }
 // Distinguish homographs such as the Application group and the Apply button.
 text.context=(scope,source)=>table?.[scope+':'+source]??source
 let initialPack,initialChoice
 function update(packs){
  extras=new Map(packs.flatMap(p=>(p.languages||[]).map(tag=>[tag,p.id+'@'+p.version])))
  initialPack??=extras.get(locale)||''
  initialChoice??=extras.get(initial==='system'?resolve(state.system):initial)||''
 }
 const languageNames=new Map()
 function displayName(tag){
  if(!languageNames.has(tag)){
   try{languageNames.set(tag,new Intl.DisplayNames([tag],{type:'language'}).of(tag))}catch{return tag}
  }
  return languageNames.get(tag)
 }
 function options(){
  const names={system:text('跟随系统'),[source]:'简体中文',en:'English'}
  for(const tag of extras.keys())names[tag]=displayName(tag)
  if(!Object.hasOwn(names,state.preference))names[state.preference]=displayName(state.preference)+' · '+text('不可用')
  return names
 }
 function notice(){
  const chosen=state.preference==='system'?resolve(state.system):state.preference
  if(state.unavailable&&state.preference===initial&&initialChoice===(extras.get(chosen)||''))return text('语言包不可用，已切换至英语。请在插件中检查语言包。')
  if(chosen!==source&&chosen!==base&&!extras.has(chosen))return text('语言包已停用，下次启动将使用英语。')
  if(chosen===locale&&initialPack&&extras.get(locale)!==initialPack)return text('语言包将在下次启动时更新。')
  return chosen===locale?'':text('重启 PhotoMind 后生效。')
 }
 async function change(locale){
  if(host)await desktop.send('language',null,{locale})
  else localStorage.setItem('photomind.ui.language',locale)
  state.preference=locale
 }
 const initial=state.preference
 document.documentElement.lang=locale
 document.getElementById('drop').textContent=text('松开以打开图像')
 return {locale,options,displayName,update,change,notice,text,get preference(){return state.preference}}
})()
const tr=uiLanguage.text
// Agent instructions are trusted app text. A UI pack cannot modify them.
const agentText=(zh,en)=>uiLanguage.locale==='zh-CN'?zh:en
