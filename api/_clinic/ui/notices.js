// Server events contain only an increasing ID, a type and the destination ID.
// Keep the cursor per account. Never persist message content or push credentials here.
const teamNotices=(()=>{
 const by=id=>document.getElementById(id)
 const fields=['inAppChat','inAppTask','pushChat','pushTask']
 const supported=()=>window.isSecureContext&&'serviceWorker' in navigator&&'Notification' in window&&'PushManager' in window
 const valid=n=>Number.isSafeInteger(n)&&n>0
 const read=key=>{try{return localStorage.getItem(key)}catch{return null}}
 const save=(key,value)=>{try{localStorage.setItem(key,String(value))}catch{}}
 const idFor=async endpoint=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(endpoint))),n=>n.toString(16).padStart(2,'0')).join('')
 const bytes=s=>Uint8Array.from(atob(s.replaceAll('-','+').replaceAll('_','/').padEnd(4*Math.ceil(s.length/4),'=')),c=>c.charCodeAt(0))
 let active=null
 function toast(event){
  const chat=event.kind==='chat'
  const stack=by('ntStack')
  if(!stack)return
  const card=document.createElement('div')
  card.className='ntToast'
  const link=document.createElement('a')
  link.href='/#'+(chat?'chat':'ukolnicek')+'/'+event.target
  link.rel='noopener'
  const title=document.createElement('strong')
  title.textContent=chat?'Nová zpráva v chatu':'Máte nový úkol'
  const hint=document.createElement('span')
  hint.textContent=chat?'Otevřít konverzaci →':'Zobrazit úkol →'
  link.append(title,hint)
  const dismiss=document.createElement('button')
  dismiss.type='button'
  dismiss.setAttribute('aria-label','Zavřít upozornění')
  dismiss.textContent='×'
  let timer
  function remove(){clearTimeout(timer);card.remove()}
  function schedule(){clearTimeout(timer);timer=setTimeout(remove,7000)}
  dismiss.onclick=remove
  link.onclick=e=>{
   const external=location.pathname!=='/'||
    (chat&&typeof assignments!=='undefined'&&assignments.hasDraft())||
    (!chat&&typeof messenger!=='undefined'&&messenger.hasDraft())||
    !!document.querySelector('#chatCreate input:checked,#chatCreate input[name=title]:valid:not(:placeholder-shown)')
   if(external)link.target='_blank'
   else if(location.hash===link.hash){
    e.preventDefault()
    window.dispatchEvent(new Event('hashchange'))
   }
   remove()
  }
  card.onmouseenter=card.onfocusin=()=>clearTimeout(timer)
  card.onmouseleave=card.onfocusout=schedule
  card.append(link,dismiss)
  stack.append(card)
  while(stack.children.length>3)stack.firstElementChild.remove()
  schedule()
 }
 function reminders(s,items){
  const area=by('personalReminders')
  if(!area||!Array.isArray(items))return
  const due=items.filter(item=>['attendance','lunch'].includes(item?.kind)&&
    typeof item.day==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(item.day)&&s.dismissed[item.kind]!==item.day)
  const key=due.map(item=>item.kind+item.day).join('/')
  if(area.dataset.due===key)return
  area.dataset.due=key
  area.hidden=!due.length
  area.replaceChildren()
  for(const {kind,day} of due){
   const attendance=kind==='attendance'
   const card=document.createElement('div')
   card.dataset.kind=kind
   const link=document.createElement('a')
   link.href=attendance?'/dochazka.html?m='+day.slice(0,7):'/#obedy'
   link.textContent=attendance?'Vyplnit dnešní docházku\u00a0→':'Zkontrolovat objednávku obědů\u00a0→'
   const dismiss=document.createElement('button')
   dismiss.type='button'
   dismiss.textContent='Dnes skrýt'
   dismiss.setAttribute('aria-label','Dnes skrýt připomínku '+(attendance?'docházky':'obědů'))
   const error=document.createElement('p')
   error.setAttribute('role','alert')
   dismiss.onclick=async()=>{
    if(active!==s||dismiss.disabled)return
    dismiss.disabled=true
    error.textContent=''
    try{
     const result=await call('profile',{uid:s.uid,action:'dismiss',kind,day})
     if(active!==s)return
     s.dismissed[kind]=day
     reminders(s,result.due)
    }catch(e){
     dismiss.disabled=false
     error.textContent=e.message
    }
   }
   card.append(link,dismiss,error)
   area.append(card)
  }
 }
 function receive(alerts,uid=active?.uid){
  const s=active
  if(!s||s.uid!==uid)return
  reminders(s,alerts?.due)
  if(!Array.isArray(alerts?.events))return
  const events=alerts.events.filter(e=>valid(e?.id)&&valid(e.target)&&(e.kind==='chat'||e.kind==='task')).sort((a,b)=>a.id-b.id)
  const stored=read(s.cursorKey)
  const previous=Math.max(s.last||0,Number(stored)||0)
  const end=Math.max(previous,events.at(-1)?.id||0)
  const initial=s.last===null&&stored===null
  if(document.hidden&&!initial)return
  s.last=end
  if(stored!==String(end))save(s.cursorKey,end)
  if(initial||end===previous)return
  const batch=new Map()
  for(const event of events){
   if(event.id<=previous)continue
   const chat=event.kind==='chat'
   if(chat?!alerts.chat:!alerts.tasks)continue
   if(alerts.prefs?.[chat?'inAppChat':'inAppTask']!==true)continue
   batch.set(event.kind+'-'+event.target,event)
  }
  for(const event of batch.values())toast(event)
  const kinds=[...new Set(events.filter(e=>e.id>previous).map(e=>e.kind))]
  window.dispatchEvent(new CustomEvent('clinic-notice',{detail:{kinds}}))
 }
 function stop(){
  const s=active
  if(!s)return
  active=null
  s.controller.abort()
  if(s.button)s.button.onclick=null
  reminders(s,[])
  for(const id of ['ntStack','ntInvite','ntDialog'])by(id)?.remove()
 }
 function start(uid){
  if(!valid(uid))return
  if(active?.uid===uid)return
  stop()
  const s=active={uid,last:null,button:by('noticeSettings'),controller:new AbortController(),dismissed:{},
   cursorKey:'clinic-notices-seen-'+uid,inviteKey:'clinic-notices-hint-'+uid,device:'',busy:false}
  const area=document.createElement('div')
  area.id='ntStack'
  area.setAttribute('aria-live','polite')
  area.setAttribute('aria-relevant','additions')
  document.body.append(area)
  const options={signal:s.controller.signal}
  window.addEventListener('storage',e=>{if(e.key==='clinic-logout')stop()},options)
  window.addEventListener('pagehide',stop,options)
  if(s.button){
   s.button.onclick=open
   window.addEventListener('hashchange',()=>invite(s),options)
   // Presence already includes events and reminders. Only fetch the device
   // list at startup if a mobile setup invitation could actually be shown.
   function prepare(){
    if(active!==s||document.hidden||navigator.onLine===false)return
    document.removeEventListener('visibilitychange',prepare)
    window.removeEventListener('online',prepare)
    if(!read(s.inviteKey)&&matchMedia('(max-width: 760px), (pointer: coarse)').matches&&
       !('Notification' in window&&Notification.permission==='denied'))
     load(s).then(()=>invite(s)).catch(()=>{})
   }
   document.addEventListener('visibilitychange',prepare,options)
   window.addEventListener('online',prepare,options)
   prepare()
  }
 }
 function invite(s){
  if(active!==s||!s.button||!s.info)return
  by('ntInvite')?.remove()
  if(by('mobileOffer')||!['','#uvod'].includes(location.hash)||!matchMedia('(max-width: 760px), (pointer: coarse)').matches||
     !s.info.pushKey||s.info.devices.includes(s.device)||
     read(s.inviteKey)||('Notification' in window&&Notification.permission==='denied'))return
  const bar=s.button.closest('.bar')
  if(!bar)return
  const banner=document.createElement('aside')
  banner.id='ntInvite'
  banner.innerHTML='<button type="button" class="ntOffer">Nastavit upozornění na zařízení <span aria-hidden="true">→</span></button><button type="button" class="ntClose" aria-label="Skrýt nabídku upozornění">×</button>'
  banner.querySelector('.ntOffer').onclick=open
  banner.querySelector('.ntClose').onclick=()=>{save(s.inviteKey,1);banner.remove()}
  bar.after(banner)
 }
 async function request(s,action,params={}){
  if(active!==s)return
  const opts={credentials:'same-origin',cache:'no-store',redirect:'error',signal:s.controller.signal}
  if(action){
   opts.method='POST'
   opts.headers={'Content-Type':'application/json','X-Clinic-Proof':document.querySelector('meta[name=clinic-proof]')?.content||''}
   opts.body=JSON.stringify({user:s.uid,action,...params})
  }
  const res=await fetch('/api/notices'+(action?'':'?user='+s.uid),opts)
  if(active!==s)return
  if(res.status===401){stop();return}
  if(!res.ok){
   const data=await res.json().catch(()=>null)
   throw Error(typeof data?.error==='string'?data.error:'Nastavení se nepodařilo uložit. Zkuste to znovu.')
  }
  const data=await res.json()
  if(active!==s)return
  s.info=data
  receive(data,s.uid)
  return data
 }
 async function load(s){
  if(s.pending)return s.pending
  s.pending=(async()=>{
   const info=await request(s)
   if(active===s&&info?.needsSetup&&!info.pushKey){
    try{await request(s,'prepare')}
    catch{
     if(active===s)await request(s).catch(()=>{})
    }
   }
   if(active!==s||(!s.button&&!by('ntDialog'))||!supported())return
   s.device=''
   try{
    const registration=await navigator.serviceWorker.getRegistration('/')
    const sub=await registration?.pushManager.getSubscription()
    if(sub)s.device=await idFor(sub.endpoint)
   }catch{}
  })()
  try{await s.pending}finally{s.pending=null}
 }
 function status(msg,bad=false){
  const line=by('ntStatus')
  if(!line)return
  line.classList.toggle('ntError',bad)
  line.textContent=msg
 }
 async function open({reminders=false}={}){
  const s=active
  if(!s||by('ntDialog')?.open)return
  save(s.inviteKey,1)
  by('ntInvite')?.remove()
  const dlg=document.createElement('dialog')
  dlg.id='ntDialog'
  dlg.toggleAttribute('data-reminders',reminders)
  dlg.setAttribute('aria-labelledby','ntHeading')
  dlg.innerHTML=`
   <div class="ntHeader"><h2 id="ntHeading">${reminders?'Připomínky na zařízení':'Upozornění'}</h2><button class="ntClose" type="button" aria-label="Zavřít nastavení">×</button></div>
   ${reminders?'<p>Po připojení zařízení vyberte v profilu u připomínky „Také na zařízení“ a uložte změny.</p>':
     '<a id="ntProfile" href="/#profil">Nastavit připomínky docházky a obědů →</a>'}
   <div id="ntStatus" role="status" aria-live="polite">Načítám nastavení…</div>
   <form id="ntPrefs" hidden>
    <div class="ntGrid">
     <span></span><strong>V portálu</strong><strong>Na zařízení</strong>
     <div id="ntChat" class="ntRow"><b>Zprávy v chatu</b>
      <label><input type="checkbox" name="inAppChat" aria-label="Zprávy v chatu v portálu"></label>
      <label><input type="checkbox" name="pushChat" aria-label="Zprávy v chatu na zařízení"></label>
     </div>
     <div id="ntTask" class="ntRow"><b>Nové úkoly</b>
      <label><input type="checkbox" name="inAppTask" aria-label="Nové úkoly v portálu"></label>
      <label><input type="checkbox" name="pushTask" aria-label="Nové úkoly na zařízení"></label>
     </div>
    </div>
    <button id="ntSave" type="submit" class="primary" disabled>Uložit nastavení</button>
    <p>Ve sloupci „Na zařízení“ zapnete systémová oznámení pro všechny připojené telefony a počítače.</p>
   </form>
   <section id="ntDevice" hidden>
    <h3>Toto zařízení</h3>
    <p id="ntDeviceInfo"></p>
    <div class="ntButtons">
     <button id="ntConnect" class="primary" type="button">Povolit na tomto zařízení</button>
     <button id="ntTest" type="button">Test pouze na tomto zařízení</button>
     <button id="ntChatTest" type="button">Vyzkoušet chat na všech mých zařízeních</button>
     <button id="ntTaskTest" type="button">Vyzkoušet úkoly na všech mých zařízeních</button>
     <button id="ntLunchTest" type="button">Vyzkoušet obědy na všech mých zařízeních</button>
     <button id="ntLocal" type="button">Ověřit zobrazení na tomto zařízení</button>
     <button id="ntDisconnect" type="button">Odpojit zařízení</button>
     <button id="ntDisconnectAll" type="button">Odpojit všechna zařízení</button>
    </div>
    <p>Povolte oznámení zvlášť na telefonu a na počítači. Testy nemění vaše nastavení. Pro pravidelné připomínky obědů zvolte v profilu „Také na zařízení“.</p>
    <p>Připojujte jen své osobní zařízení. Uvidíte na něm všechna zapnutá oznámení včetně připomínek. Text zpráv a obsah úkolů zůstanou v portálu.</p>
    <details>
     <summary>Jak povolit oznámení na počítači a v mobilu</summary>
     <p><b>Windows</b> · V Nastavení → Systém → Oznámení povolte oznámení a bannery pro aplikaci nebo prohlížeč Edge či Chrome. Vypněte režim Nerušit a povolte běh prohlížeče na pozadí.</p>
     <p><b>Android</b> · Otevřete portál v Chromu. Klepněte na „Povolit na tomto zařízení“ a potvrďte žádost prohlížeče. Pokud test nevidíte, v nastavení Androidu zkontrolujte oznámení pro Chrome i aplikaci kliniky a režim Nerušit.</p>
     <p><b>iPhone a iPad</b> · Od verze 16.4 otevřete portál v Safari. V nabídce Sdílet zvolte Přidat na plochu. Portál pak spusťte z nové ikony, přihlaste se a povolte oznámení.</p>
     <p>Pokud jste oznámení dříve zamítli, povolte je v nastavení webu a systému a znovu otevřete tuto nabídku.</p>
    </details>
   </section>
   <button id="ntRetry" type="button" hidden>Načíst znovu</button>`
  document.body.append(dlg)
  dlg.querySelector('.ntClose').onclick=()=>dlg.close()
  if(!reminders)by('ntProfile').onclick=()=>dlg.close()
  dlg.onclose=()=>{
   dlg.remove()
   if(active===s&&!s.busy)by('profileSettings')?.dispatchEvent(new Event('deviceschange'))
  }
  dlg.showModal()
  by('ntPrefs').oninput=()=>controls(s)
  by('ntPrefs').onsubmit=e=>{e.preventDefault();act(s,'settings')}
  by('ntConnect').onclick=()=>act(s,reminders||!(s.info.chat||s.info.tasks)?'subscribeReminders':'subscribe')
  by('ntDisconnect').onclick=()=>act(s,'unsubscribe')
  by('ntDisconnectAll').onclick=()=>act(s,'disconnectAll')
  by('ntChatTest').onclick=()=>act(s,'testChat')
  by('ntTaskTest').onclick=()=>act(s,'testTask')
  by('ntLunchTest').onclick=()=>act(s,'testLunch')
  by('ntLocal').onclick=()=>act(s,'local')
  by('ntTest').onclick=()=>act(s,'test')
  async function refresh(){
   by('ntRetry').hidden=true
   status('Načítám nastavení…')
   try{
    await load(s)
    if(active===s&&dlg.open){status('');paint(s)}
   }catch{
    if(active===s&&dlg.open){status('Nastavení se nepodařilo načíst. Zkontrolujte připojení.',true);by('ntRetry').hidden=false}
   }
  }
  by('ntRetry').onclick=refresh
  await refresh()
 }
 function choices(){
  const form=by('ntPrefs')
  return Object.fromEntries(fields.map(k=>[k,form.elements[k].checked]))
 }
 function controls(s){
  const v=s.info,p=choices()
  const changed=fields.some(k=>v.prefs[k]!==p[k])
  for(const key of fields){
   by('ntPrefs').elements[key].disabled=s.busy||(key.startsWith('push')&&!v.devices.length)
  }
  by('ntSave').disabled=s.busy||!changed
  for(const btn of by('ntDevice').querySelectorAll('button'))btn.disabled=s.busy||changed
 }
 function paint(s){
  const v=s.info
  by('ntPrefs').hidden=by('ntDialog').hasAttribute('data-reminders')||!(v.chat||v.tasks)
  by('ntChat').hidden=!v.chat
  by('ntTask').hidden=!v.tasks
  for(const k of fields)by('ntPrefs').elements[k].checked=!!v.prefs[k]
  const n=v.devices.length
  const known=n>0&&v.devices.includes(s.device)
  const capable=supported()
  const denied=capable&&Notification.permission==='denied'
  const connected=known&&capable&&Notification.permission==='granted'
  by('ntDevice').hidden=false
  by('ntConnect').hidden=!v.pushKey||!capable||denied||connected
  by('ntDisconnect').hidden=!known
  by('ntDisconnectAll').hidden=n<=Number(known)
  by('ntChatTest').hidden=!v.chat||!n||!v.pushKey||by('ntPrefs').hidden
  by('ntTaskTest').hidden=!v.tasks||!n||!v.pushKey||by('ntPrefs').hidden
  by('ntLunchTest').hidden=!n||!v.pushKey
  by('ntLocal').hidden=!connected
  by('ntTest').hidden=!connected||!v.pushKey
  by('ntDeviceInfo').textContent=(!v.pushKey?'Server zatím nepodporuje systémová oznámení.':
   !capable?'Prohlížeč zde nepodporuje oznámení. Na iPhonu otevřete portál z ikony na ploše.':
   denied?'Oznámení jsou blokovaná. Povolte je v nastavení webu a systému.':
   connected?'Zařízení je připojené. Oznámení mohou chodit i po odhlášení.':
   'Toto zařízení není připojené. Pokud tu byl připojený jiný účet, jeho odběr se převede na vás.')+
   (n?' Připojená zařízení celkem · '+n:'')
  controls(s)
 }
 async function connect(s,action){
  // Request the native prompt only in response to a deliberate button click.
  const permission=Notification.permission==='granted'?'granted':await Notification.requestPermission()
  if(permission!=='granted')throw Error('Oznámení nebyla povolena. Povolte je v nastavení webu.')
  if(active!==s)return
  let timer
  try{
   const ready=navigator.serviceWorker.register('/pwa.js',{scope:'/'}).then(()=>navigator.serviceWorker.ready)
   const reg=await Promise.race([ready,new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('Aplikace není připravená. Obnovte prosím stránku.')),10000)})])
   if(active!==s)return
   const key=bytes(s.info.pushKey)
   let sub=await reg.pushManager.getSubscription()
   const existing=sub?.options?.applicationServerKey
   if(existing&&((existing.byteLength!==key.length)||new Uint8Array(existing).some((b,i)=>b!==key[i]))){
    throw Error('Tento prohlížeč používá jiný odběr. Obnovte oprávnění k oznámením pro tento web a připojte zařízení znovu.')
   }
   if(!sub)sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key})
   if(active!==s)return
   s.device=await idFor(sub.endpoint)
   await request(s,action,{subscription:sub.toJSON()})
  }finally{clearTimeout(timer)}
 }
 async function act(s,action){
  if(active!==s||s.busy)return
  if(action==='disconnectAll'&&!confirm('Odpojit všechna vaše zařízení od upozornění na zprávy, úkoly a osobní připomínky?'))return
  const results={ok:'Služba přijala zkušební oznámení. Zkontrolujte toto zařízení.',
   gone:'Připojení vypršelo. Povolte oznámení znovu.',retry:'Služba je dočasně nedostupná. Zkuste to za chvíli.',
   failed:'Zkušební oznámení se nepodařilo odeslat. Ověřte oprávnění na zařízení.'}
  s.busy=true
  controls(s)
  status('Chvíli strpení…')
  let message,bad=false
  try{
   if(action==='subscribe'||action==='subscribeReminders'){
    await connect(s,action)
    message='Zařízení je připojené. Zkontrolujte výběr oznámení a vyzkoušejte doručení.'
   }else if(action==='settings'){
    await request(s,action,{prefs:choices()})
    message='Nastavení je uložené.'
   }else if(action==='local'){
    const reg=await navigator.serviceWorker.getRegistration('/')
    if(!reg?.active)throw Error('Obnovte stránku a zkuste to znovu.')
    await reg.showNotification('Stomatologie Ambrožovi',{tag:'team-test',renotify:true,
     body:'Zkouška systémového oznámení na tomto zařízení.',icon:'/znak-192.png',lang:'cs'})
    message='Tento test proběhl bez serveru. Pokud oznámení nevidíte, zkontrolujte oprávnění systému a režim Nerušit.'
   }else if(['testLunch','testChat','testTask'].includes(action)){
    const topic={testLunch:'obědů',testChat:'chatu',testTask:'úkolů'}[action]
    const {accepted,total,expired}=(await request(s,action)).testSummary
    bad=accepted!==total
    message='Služba přijala test '+topic+' pro '+accepted+' z '+total+' zařízení. '+
     (expired?'Vypršelá připojení · '+expired+'. Povolte oznámení znovu na zařízení. ' : '')+
     (accepted+expired<total?'U části zařízení se odeslání nezdařilo. Zkuste to znovu. ':'')+
     (accepted?'Zkontrolujte oznámení na zařízení.':'')
   }else if(action==='test'){
    const result=await request(s,action,{device:s.device})
    bad=result?.testResult!=='ok'
    message=results[result?.testResult]||results.failed
   }else{
    // Do not unsubscribe the browser itself. Lunch alerts may use the same subscription.
    await request(s,action,action==='disconnectAll'?{}:{device:s.device})
    message=action==='disconnectAll'?'Všechna zařízení jsou odpojená.':'Zařízení je odpojené.'
   }
  }catch(e){
   bad=true
   message=e.name==='Error'?e.message:'Změnu se nepodařilo dokončit. Ověřte oprávnění a připojení k internetu.'
  }finally{
   s.busy=false
   if(active===s&&by('ntDialog')?.open){
    status(message,bad)
    paint(s)
    by('ntStatus').scrollIntoView({block:'nearest'})
   }else if(active===s)by('profileSettings')?.dispatchEvent(new Event('deviceschange'))
  }
 }
 function addButton(site){
  const back=site.querySelector('.head a')
  if(!back)return
  const row=document.createElement('div')
  row.className='row'
  const button=document.createElement('button')
  button.type='button'
  button.id='teamAlerts'
  button.innerHTML=ic('bell')+'Upozornění'
  button.onclick=()=>open()
  back.replaceWith(row)
  row.append(button,back)
 }
 return {start,stop,receive,open,addButton}
})()
