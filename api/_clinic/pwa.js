'use strict';
// Private pages are always loaded from the server. No user data is cached here.
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()))
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()))

// Only top-level page loads get a connection error page. No offline copies of clinic data.
self.addEventListener('fetch',event=>{
 const request=event.request
 if(request.mode!=='navigate'||request.method!=='GET')return
 const url=new URL(request.url)
 if(url.origin!==self.location.origin||!['/','/index.html','/registrace','/dochazka.html','/vedeni'].includes(url.pathname))return
 event.respondWith(fetch(request).catch(()=>new Response(
  '<!doctype html><html lang="cs"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Stomatologie Ambrožovi</title>'+
  '<style>body{font:16px/1.6 system-ui;color:#302f2e;background:#f8f6f2;margin:15vh auto;max-width:28rem;padding:1.5rem}h1{font-size:1.6rem}a{display:inline-block;background:#806033;color:white;border-radius:10px;padding:.7rem 1rem;text-decoration:none}</style>'+
  '<strong>Stomatologie Ambrožovi</strong><h1>Portál není dostupný</h1><p>Zkontrolujte připojení k internetu a načtěte stránku znovu.</p><a href="'+url.pathname+'">Zkusit znovu</a></html>',
  {status:503,headers:{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"}})))
})

// Only known tags can choose a destination. Team content never appears on the lock screen.
function notice(tag){
 const title='Stomatologie Ambrožovi'
 if(typeof tag==='string'){
  const team=/^team-(chat|task)-([1-9][0-9]{0,15})$/.exec(tag)
  if(team&&Number.isSafeInteger(Number(team[2]))){
   if(team[1]==='chat')return {title,tag,path:'/#chat/'+team[2],body:'Máte novou zprávu v chatu.',renotify:true}
   return {title,tag,path:'/#ukolnicek/'+team[2],body:'Máte nový úkol v úkolníčku.',renotify:true}
  }
  if(tag==='team-chat-test')return {title,tag,path:'/#chat',body:'Zkouška upozornění na novou zprávu v chatu.',renotify:true}
  if(tag==='team-task-test')return {title,tag,path:'/#ukolnicek',body:'Zkouška upozornění na nový úkol.',renotify:true}
  if(tag==='team-test')return {title,tag,path:'/#upozorneni',body:'Zkušební upozornění z portálu kliniky.',renotify:true}
  if(tag==='team-attendance')return {title,tag,path:'/dochazka.html',body:'Nezapomeňte vyplnit docházku.'}
  if(tag==='team-lunch')return {title,tag,path:'/#obedy',body:'Nezapomeňte si vyplnit obědy.',renotify:true}
  if(tag==='team-lunch-test')return {title,tag,path:'/#obedy',body:'Zkouška připomínky · Nezapomeňte si vyplnit obědy.',renotify:true}
  if(tag==='obedy'||/^lunch-[a-f0-9]{32}$/.test(tag))return {
   tag,path:'/#obedy',legacyLunch:true,title:'Obědy na klinice',body:'Zkontrolujte si jídelníček v portálu kliniky.'
  }
 }
 return {title,tag:'portal',path:'/',body:'V portálu kliniky máte nové upozornění.'}
}

self.addEventListener('push',event=>{
 let msg={}
 try{msg=event.data.json()||{}}catch{}
 const item=notice(msg.tag)
 if(item.legacyLunch){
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
