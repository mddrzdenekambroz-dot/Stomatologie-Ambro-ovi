'use strict';
// Private pages are always loaded from the server. No user data is cached here.
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()))
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()))

// Only known tags can choose a destination. Team content never appears on the lock screen.
function notice(tag){
 const title='Stomatologie Ambrožovi'
 if(typeof tag==='string'){
  const team=/^team-(chat|task)-([1-9][0-9]{0,15})$/.exec(tag)
  if(team&&Number.isSafeInteger(Number(team[2]))){
   if(team[1]==='chat')return {title,tag,path:'/#chat/'+team[2],body:'Máte novou zprávu v chatu.',renotify:true}
   return {title,tag,path:'/#ukolnicek/'+team[2],body:'Máte nový úkol v úkolníčku.'}
  }
  if(tag==='team-test')return {title,tag,path:'/#upozorneni',body:'Zkušební upozornění z portálu kliniky.'}
  if(tag==='obedy'||/^lunch-[a-f0-9]{32}$/.test(tag))return {
   tag,path:'/#obedy',title:'Obědy na klinice',body:'Zkontrolujte si jídelníček v portálu kliniky.'
  }
 }
 return {title,tag:'portal',path:'/',body:'V portálu kliniky máte nové upozornění.'}
}

self.addEventListener('push',event=>{
 let msg={}
 try{msg=event.data.json()||{}}catch{}
 const item=notice(msg.tag)
 if(item.path==='/#obedy'){
  if(typeof msg.title==='string'&&msg.title)item.title=msg.title
  if(typeof msg.body==='string'&&msg.body)item.body=msg.body
 }
 event.waitUntil(self.registration.showNotification(item.title,{
  body:item.body,tag:item.tag,icon:'/znak-192.png',lang:'cs',renotify:!!item.renotify
 }))
})
self.addEventListener('notificationclick',event=>{
 event.notification.close()
 event.waitUntil((async()=>{
  const {path}=notice(event.notification.tag)
  const url=new URL(path,self.location.origin).href
  const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true})
  const open=windows.find(c=>c.url===url)
  if(open){
   try{
    await open.focus()
    if(path==='/#obedy')open.postMessage('lunch:refresh')
    else if(path!=='/')open.postMessage('notice:open')
    return
   }catch{/* The tab may have closed while we were locating it. */}
  }
  await self.clients.openWindow(url)
 })())
})
