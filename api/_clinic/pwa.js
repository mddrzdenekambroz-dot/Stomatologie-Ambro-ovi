'use strict';
// Private pages are always loaded from the server. No user data is cached here.
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()))
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()))
self.addEventListener('push',event=>{
 let msg={}
 try{msg=event.data.json()}catch{}
 event.waitUntil(self.registration.showNotification(msg.title||'Obědy na klinice',{
  body:msg.body||'Zkontrolujte si jídelníček v portálu kliniky.',
  tag:msg.tag||'obedy',icon:'/znak-192.png',lang:'cs',renotify:false
 }))
})
self.addEventListener('notificationclick',event=>{
 event.notification.close()
 event.waitUntil((async()=>{
  const url=new URL('/#obedy',self.location.origin).href
  const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true})
  const open=windows.find(c=>c.url===url)
  if(open){await open.focus();open.postMessage('lunch:refresh')}
  else await self.clients.openWindow(url)
 })())
})
