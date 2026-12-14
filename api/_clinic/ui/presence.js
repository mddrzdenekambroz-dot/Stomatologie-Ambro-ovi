// A fresh tab identifier per document. No drafts, keystrokes or device identifiers.
const teamPresence=(()=>{
 const empty=()=>({online:[],typing:{},available:false})
 let uid=0,tab='',seq=0,mode='ping',listener=null,current=empty()
 let activeRoom=0,typing=false,hidden=false,timer,quiet,expiry,pending=0,queued=false
 const requests=new Set()
 const visible=()=>!hidden&&!document.hidden
 function notify(value){
  current=value
  if(listener)listener(value)
 }
 function schedule(delay=0){
  clearTimeout(timer)
  if(uid&&visible()&&navigator.onLine!==false)timer=setTimeout(()=>pulse(),delay)
 }
 function clearTyping(){
  clearTimeout(quiet)
  if(typing){typing=false;schedule()}
 }
 function room(id){
  if(activeRoom===id)return
  clearTyping()
  activeRoom=id
  if(mode==='chat')schedule()
 }
 function input(id,nonempty){
  if(!id||id!==activeRoom||mode!=='chat')return
  if(!nonempty||!visible())return clearTyping()
  clearTimeout(quiet)
  quiet=setTimeout(clearTyping,3800)
  if(!typing){typing=true;schedule()}
 }
 async function pulse(){
  const shown=visible()
  if(!uid||navigator.onLine===false)return
  if(pending&&shown){queued=true;return}
  queued=false
  const writing=shown&&mode==='chat'&&typing
  const data={user:uid,tab,mode:shown?mode:'ping',seq:++seq,visible:shown,
              room:writing?activeRoom:0,typing:writing}
  pending=data.seq
  const controller=new AbortController()
  requests.add(controller)
  const cancel=setTimeout(()=>controller.abort(),6000)
  let delay=mode==='chat'?(activeRoom?1550:3000):4500
  try{
   const res=await fetch('/api/presence',{method:'POST',credentials:'same-origin',cache:'no-store',
    redirect:'error',keepalive:!shown,signal:controller.signal,
    headers:{'Content-Type':'application/json','X-Clinic-Proof':document.querySelector('meta[name=clinic-proof]')?.content||''},
    body:JSON.stringify(data)})
   if(!res.ok){
    if(res.status===401&&pending===data.seq){stop();return}
    throw Error()
   }
   const state=await res.json()
   if(pending===data.seq&&shown&&visible()&&state.notices)teamNotices.receive(state.notices)
   if(!state.available)throw Error()
   if(pending!==data.seq||mode!==data.mode||!shown||!visible())return
   clearTimeout(expiry)
   if(mode!=='ping'){
    notify(state)
    if(Object.keys(state.typing).length)expiry=setTimeout(()=>notify({...current,typing:{}}),5000)
   }
  }catch{
   if(pending===data.seq){notify(empty());delay=Math.max(5500,delay)}
  }finally{
   requests.delete(controller)
   clearTimeout(cancel)
   if(pending===data.seq){
    pending=0
    schedule(queued?0:delay)
   }
  }
 }
 function watch(area,callback){
  mode=area
  listener=callback
  notify(empty())
  schedule()
  return ()=>{
   if(listener!==callback)return
   listener=null
   current=empty()
   clearTimeout(expiry)
   room(0)
   mode='ping'
   schedule()
  }
 }
 function change(){
  clearTimeout(timer)
  if(!visible()||navigator.onLine===false){
   clearTyping()
   clearTimeout(expiry)
   notify(empty())
   if(!visible())pulse()
  }else schedule()
 }
 function stop(){
  teamNotices.stop()
  uid=0
  pending=0
  queued=false
  for(const request of requests)request.abort()
  clearTimeout(timer)
  clearTimeout(expiry)
  clearTyping()
  notify(empty())
 }
 function start(id){
  if(uid||!Number.isSafeInteger(id)||id<1||!window.crypto?.getRandomValues)return
  if(!tab){
   tab=Array.from(crypto.getRandomValues(new Uint8Array(12)),n=>n.toString(16).padStart(2,'0')).join('')
   document.addEventListener('visibilitychange',change)
   window.addEventListener('pagehide',()=>{if(!document.hidden){hidden=true;change()}})
   window.addEventListener('pageshow',()=>{hidden=false;change()})
   window.addEventListener('offline',change)
   window.addEventListener('online',change)
   window.addEventListener('storage',e=>{if(e.key==='clinic-logout')stop()})
  }
  uid=id
  teamNotices.start(id)
  schedule()
 }
 function marker(id){
  if(!Number.isSafeInteger(id))return ''
  return `<span data-live-id="${id}" class="liveMark${current.online.includes(id)?' is-online':''}" title="Online" role="img" aria-label="Online"></span>`
 }
 function paint(){
  for(const item of document.querySelectorAll('[data-live-id]')){
   item.classList.toggle('is-online',current.online.includes(Number(item.dataset.liveId)))
  }
 }
 return {start,stop,watch,input,room,marker,paint}
})();
