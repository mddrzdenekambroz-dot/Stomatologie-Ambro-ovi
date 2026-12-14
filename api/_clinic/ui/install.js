// Mobile installation is optional. Only an explicit user gesture starts a download or prompt.
const mobileInstall=(()=>{
 const by=id=>document.getElementById(id)
 const ios=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1)
 const android=/Android/i.test(navigator.userAgent)||navigator.userAgentData?.platform==='Android'
 const standalone=()=>window.matchMedia('(display-mode: standalone)').matches||navigator.standalone===true||
  /^android-app:\/\/cz\.ambrozdental\.portal(?:\/|$)/.test(document.referrer)
 let deferred=null,installed=standalone(),shownTo=0,observer
 if(window.isSecureContext&&'serviceWorker' in navigator){
  navigator.serviceWorker.register('/pwa.js',{scope:'/'}).catch(()=>{})
 }
 window.addEventListener('beforeinstallprompt',event=>{
  if(installed||ios)return
  event.preventDefault()
  deferred=event
  if(by('mobilePwa'))by('mobilePwa').hidden=false
 })
 window.addEventListener('appinstalled',()=>{
  installed=true
  deferred=null
  dismiss()
  if(by('mobilePwa'))by('mobilePwa').hidden=true
  if(by('mobileState'))by('mobileState').textContent='Portál je na tomto zařízení nainstalovaný.'
 })
 async function promptInstall(){
  const event=deferred
  if(!event||installed)return
  deferred=null
  const promptButton=by('mobilePwa'),line=by('mobileState')
  promptButton.hidden=true
  try{
   await event.prompt()
   const choice=await event.userChoice
   if(!installed)line.textContent=choice.outcome==='accepted'?'Prohlížeč dokončuje instalaci.':'Instalaci můžete spustit později v nabídce prohlížeče.'
  }catch{
   line.textContent='Pro instalaci použijte nabídku prohlížeče.'
  }
 }
 function open(previousHash=''){
  if(by('mobileDialog')?.open)return
  const dlg=document.createElement('dialog')
  dlg.id='mobileDialog'
  dlg.setAttribute('aria-labelledby','mobileTitle')
  const apk=`<details id="mobileAndroid" ${ios?'':'open'}>
    <summary>Android</summary>
    <div class="miPanel">
     <a id="mobileApk" class="btn primary" href="/mobil/Ambroz-portal.apk" download="Ambroz-portal.apk">${ic('download')}Stáhnout aplikaci pro Android</a>
     <div class="miMeta"><span>APK · verze 1.0 · Android 8 a novější</span>
      <a id="mobileChecksum" href="/mobil/Ambroz-portal.apk.sha256" download="Ambroz-portal.apk.sha256">Kontrolní součet SHA-256</a></div>
     <p>Otevřete stažený soubor v telefonu a potvrďte instalaci. Aplikace otevře portál přes Chrome nebo jiný podporovaný prohlížeč.</p>
     <button id="mobilePwa" type="button" ${deferred&&!installed&&!ios?'':'hidden'}>${ic('smartphone')}Nainstalovat z prohlížeče</button>
     <p>Pokud instalace APK není na telefonu dostupná, v nabídce Chromu zvolte <b>Přidat na plochu</b> a poté <b>Nainstalovat</b>.</p>
    </div>
   </details>`
  const apple=`<details id="mobileIos" ${android?'':'open'}>
    <summary>iPhone a iPad</summary>
    <ol class="miPanel">
     <li>Otevřete portál v <b>Safari</b> a klepněte na <b>Sdílet</b>.</li>
     <li>Zvolte <b>Přidat na plochu</b> a potvrďte tlačítkem <b>Přidat</b>.</li>
     <li>Spusťte portál z nové ikony. Oznámení fungují od iOS a iPadOS 16.4.</li>
    </ol>
   </details>`
  dlg.innerHTML=`<div class="miTop">
     <img src="/znak-192.png" width="48" height="48" alt="">
     <div><p>Stomatologie Ambrožovi</p><h2 id="mobileTitle">Portál v mobilu</h2></div>
     <button class="close" type="button" id="mobileClose" aria-label="Zavřít nabídku instalace" autofocus>${ic('x')}</button>
    </div>
    <p id="mobileState" role="status">${installed?'Portál je na tomto zařízení nainstalovaný.':''}</p>
    <div class="miContent">
     <div class="miInstructions">${ios?apple+apk:apk+apple}</div>
     <aside class="miTransfer">
      <img id="mobileQr" src="/mobil/qr.png" width="164" height="164" alt="QR kód pro otevření instalace v telefonu">
      <b>Instalace v telefonu</b>
      <p>Namiřte fotoaparát telefonu na QR kód a otevřete odkaz.</p>
     </aside>
    </div>
    <div class="miTip">${ic('bell')}<p>Po přihlášení si pod zvonkem můžete zapnout upozornění na zprávy a úkoly. Portál vyžaduje připojení k internetu.</p></div>`
  document.body.append(dlg)
  by('mobileClose').onclick=()=>dlg.close()
  by('mobilePwa').onclick=promptInstall
  dlg.addEventListener('close',()=>{
   dlg.remove()
   if(location.hash==='#mobil')history.replaceState(null,'',location.pathname+location.search+previousHash)
  },{once:true})
  dlg.showModal()
 }
 function link(id,label){
  const button=document.createElement('a')
  button.id=id
  button.href='/#mobil'
  button.setAttribute('aria-haspopup','dialog')
  button.innerHTML=ic('smartphone')+'<span>'+label+'</span>'
  button.onclick=e=>{
   if(e.metaKey||e.ctrlKey||e.shiftKey||e.altKey||e.button)return
   e.preventDefault()
   open()
  }
  return button
 }
 function entry(register){
  const button=link('mobileEntry',register?'Nainstalovat portál do telefonu':'Mobilní aplikace')
  const area=document.querySelector('#entry .access')
  if(register){
   button.className='miRegister'
   by('act').before(button)
  }else{
   area.querySelector('.sub')?.after(button)
  }
  if(location.hash==='#mobil')open()
 }
 function dismiss(){
  by('mobileOffer')?.remove()
  if(by('mobileDashboard'))by('mobileDashboard').hidden=false
 }
 // Record awareness per employee only after their own dashboard offer becomes visible.
 function track(banner,uid){
  observer?.disconnect()
  let visible=false
  async function mark(){
   if(shownTo===uid||!banner.isConnected||!visible||document.hidden||document.querySelector('dialog[open]'))return
   observer?.disconnect()
   shownTo=uid
   const payload={user:uid,action:'seen'}
   try{await call('mobile',payload)}
   catch(error){
    if(error.status===409&&by('mobileDashboard')&&user?.id===uid){
     try{await call('mobile',payload)}catch{}
    }
   }
  }
  const attempt=()=>{
   if(!banner.isConnected||shownTo===uid)return
   if(document.hidden)document.addEventListener('visibilitychange',attempt,{once:true})
   else if(document.querySelector('dialog[open]'))document.querySelector('dialog[open]').addEventListener('close',attempt,{once:true})
   else mark()
  }
  banner.addEventListener('click',()=>{visible=true;mark()},{capture:true,once:true})
  if('IntersectionObserver' in window){
   observer=new IntersectionObserver(entries=>{
    visible=entries.some(e=>e.isIntersecting)
    if(visible)attempt()
   })
   observer.observe(banner)
  }else{visible=true;attempt()}
 }
 async function dashboard(uid){
  const head=document.querySelector('#site .head')
  const button=link('mobileDashboard','Mobilní aplikace')
  button.className='btn'
  head.append(button)
  if(location.hash==='#mobil'){open();return}
  if(!['','#uvod'].includes(location.hash)||installed||shownTo===uid)return
  let info
  try{info=await call('mobile?user='+uid)}catch{return}
  if(info.offered||!button.isConnected||installed||shownTo===uid)return
  const banner=document.createElement('aside')
  banner.id='mobileOffer'
  banner.setAttribute('aria-labelledby','mobileOfferTitle')
  banner.innerHTML=`<span class="miIcon">${ic('smartphone')}</span>
   <div><h2 id="mobileOfferTitle">Portál i v telefonu</h2>
   <p>Otevřete si docházku, chat a úkoly přímo z plochy telefonu.</p></div>
   <button id="mobileDismiss" type="button" aria-label="Skrýt nabídku instalace">${ic('x')}</button>`
  const launch=link('mobileOfferOpen','Jak nainstalovat')
  launch.className='btn primary'
  launch.innerHTML='Jak nainstalovat '+ic('arrow-right')
  launch.addEventListener('click',()=>dismiss())
  by('ntInvite')?.remove()
  banner.insertBefore(launch,banner.lastElementChild)
  button.hidden=true
  head.after(banner)
  by('mobileDismiss').onclick=()=>{dismiss();button.focus({preventScroll:true})}
  track(banner,uid)
 }
 function route(event){
  if(location.hash!=='#mobil'){
   by('mobileDialog')?.close()
   return false
  }
  open(event.oldURL?new URL(event.oldURL).hash:'')
  return true
 }
 return {entry,dashboard,route}
})();
