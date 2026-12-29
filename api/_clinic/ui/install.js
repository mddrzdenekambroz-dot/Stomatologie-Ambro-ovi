// Only an explicit user gesture starts a download or installation prompt.
const mobileInstall=(()=>{
 const by=id=>document.getElementById(id)
 const pcIcon='<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="3" width="20" height="14" rx="2"/><path d="M12 17v4M8 21h8M12 6v7m-3-3 3 3 3-3"/></svg>'
 const hasInstaller=!!document.querySelector('meta[name="pc-installer"]')
 function desktop(id){
  const a=document.createElement('a')
  a.id=id
  if(!hasInstaller){
   a.href='/#mobil'
   a.innerHTML=pcIcon+'<span>Instalace pro PC</span>'
   a.onclick=e=>{
    e.preventDefault()
    if(!by('mobileDialog')?.open)open()
    by('desktopWindows').open=true
    by('desktopWindows').scrollIntoView({block:'nearest'})
    if(deferred&&!installed)promptInstall()
   }
   return a
  }
  a.download='Ambroz360-Instalace.exe'
  a.href='/pc/'+a.download
  a.title='Instalátor pro Windows 10 a 11 (.exe)'
  a.innerHTML=pcIcon+'<span>Stáhnout pro PC</span>'
  a.setAttribute('aria-label','Stáhnout pro PC s Windows 10 nebo 11')
  return a
 }
 function pair(name,mobile,computer){
  const group=document.createElement('div')
  group.className=name
  group.append(mobile,computer)
  return group
 }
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
  if(by('mobilePwa')){
   by('mobilePwa').hidden=false
   if(!hasInstaller&&!android)by('desktopDownload').hidden=true
  }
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
  if(!hasInstaller)by('desktopDownload').hidden=false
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
  const apk=`<details id="mobileAndroid" ${android?'open':''}>
    <summary>Android</summary>
    <div class="miPanel">
     Otevřete stažený soubor v telefonu a potvrďte instalaci. Aplikace otevře portál přes Chrome nebo jiný podporovaný prohlížeč.
     <button id="mobilePwa" type="button" ${deferred&&!installed&&!ios?'':'hidden'}>${ic('smartphone')}Nainstalovat z prohlížeče</button>
     <p>Pokud instalace APK není na telefonu dostupná, v nabídce Chromu zvolte <b>Přidat na plochu</b> a poté <b>Nainstalovat</b>.</p>
    </div>
   </details>`
  const apple=`<details id="mobileIos" ${ios?'open':''}>
    <summary>iPhone a iPad</summary>
    <ol class="miPanel">
     <li>Otevřete portál v <b>Safari</b> a klepněte na <b>Sdílet</b>.</li>
     <li>Zvolte <b>Přidat na plochu</b> a potvrďte tlačítkem <b>Přidat</b>.</li>
     <li>Spusťte portál z nové ikony. Oznámení fungují od iOS a iPadOS 16.4.</li>
    </ol>
   </details>`
  const windows=!hasInstaller?`<details id="desktopWindows" ${ios||android?'':'open'}>
    <summary>Windows 10 a 11</summary>
    <div class="miPanel">Otevřete portál v <b>Edge nebo Chromu</b>. Klikněte na ikonu instalace v adresním řádku nebo v nabídce prohlížeče zvolte instalaci této stránky jako aplikace.
     <p>Po spuštění aplikace klikněte na Upozornění → Povolit na tomto zařízení. Ve Windows povolte oznámení a bannery pro aplikaci nebo prohlížeč.</p>
    </div>
   </details>`:`<details id="desktopWindows" ${ios||android?'':'open'}>
    <summary>Windows 10 a 11</summary>
    <div class="miPanel">Spusťte <b>Ambroz360-Instalace.exe</b>. Po instalaci najdete Ambrož 360° na ploše i v nabídce Start. Přihlaste se stejným účtem jako na webu.
     <p>Instalátor nemá vydavatelský podpis. Windows může upozornit na neznámého vydavatele.</p>
     <p><a href="/pc/Ambroz360-Windows.zip" download="Ambroz360-Windows.zip">${ic('download')} Instalátor s návodem v ZIP</a></p>
    </div>
   </details>`
  const downloads=`<div class="miDownloads">
    <div><a id="mobileApk" class="btn primary" href="/mobil/Ambroz-portal.apk" download="Ambroz-portal.apk">${ic('smartphone')}Stáhnout pro Android</a>
     <div class="miMeta"><span>Android 8 a novější · APK</span><a id="mobileChecksum" href="/mobil/Ambroz-portal.apk.sha256" download="Ambroz-portal.apk.sha256" aria-label="Kontrolní součet SHA-256 pro Android">SHA-256</a></div></div>
    <div id="desktopFiles"><div class="miMeta"><span>Windows 10 a 11 · EXE</span><a href="/pc/Ambroz360-Instalace.sha256" download="Ambroz360-Instalace.sha256" aria-label="Kontrolní součet SHA-256 pro Windows">SHA-256</a></div></div>
   </div>`
  dlg.innerHTML=`<div class="miTop">
     <img src="/znak-192.png" width="48" height="48" alt="">
     <div><p>Stomatologie Ambrožovi</p><h2 id="mobileTitle">Aplikace pro mobil a PC</h2></div>
     <button class="close" type="button" id="mobileClose" aria-label="Zavřít nabídku instalace" autofocus>${ic('x')}</button>
    </div>
    <p id="mobileState" role="status">${installed?'Portál je na tomto zařízení nainstalovaný.':''}</p>
    <div class="miContent">
     <div class="miInstructions">${ios?apple+downloads+apk+windows:downloads+apk+apple+windows}</div>
     <aside class="miTransfer">
      <img id="mobileQr" src="/mobil/qr.png" width="164" height="164" alt="QR kód pro otevření instalace v telefonu">
      <b>Instalace v telefonu</b>
      <p>Namiřte fotoaparát telefonu na QR kód a otevřete odkaz.</p>
     </aside>
    </div>
    <div class="miTip">${ic('bell')}<p>Po přihlášení si pod zvonkem můžete zapnout upozornění na zprávy a úkoly. Portál vyžaduje připojení k internetu.</p></div>`
  const pc=desktop('desktopDownload')
  pc.className='btn primary'
  const files=dlg.querySelector('#desktopFiles')
  if(!hasInstaller){
   files.innerHTML='<div class="miMeta">Windows 10 a 11 · Edge nebo Chrome</div>'
   if(!android&&!ios){
    const prompt=dlg.querySelector('#mobilePwa')
    files.prepend(prompt)
    prompt.textContent='Nainstalovat na PC'
    prompt.className='btn primary'
    pc.hidden=!prompt.hidden
   }
  }
  files.prepend(pc)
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
  const links=pair('miEntry',link('mobileEntry','Mobilní aplikace'),desktop('desktopEntry'))
  const area=document.querySelector('#entry .access')
  if(register){
   links.classList.add('miRegister')
   by('act').before(links)
  }else{
   area.querySelector('.sub')?.after(links)
  }
  if(location.hash==='#mobil')open()
 }
 function dismiss(){
  by('mobileOffer')?.remove()
  const links=by('mobileDashboard')?.parentElement
  if(links)links.hidden=false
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
  const pc=desktop('desktopDashboard')
  button.className=pc.className='btn'
  const links=pair('miDashboard',button,pc)
  head.append(links)
  if(location.hash==='#mobil'){open();return}
  if(!['','#uvod'].includes(location.hash)||installed||shownTo===uid)return
  let info
  try{info=await call('mobile?user='+uid)}catch{return}
  if(info.offered||!button.isConnected||installed||shownTo===uid)return
  const banner=document.createElement('aside')
  banner.id='mobileOffer'
  banner.setAttribute('aria-labelledby','mobileOfferTitle')
  banner.innerHTML=`<span class="miIcon">${ic('smartphone')}</span>
   <div><h2 id="mobileOfferTitle">Portál na ploše</h2>
   <p>Nainstalujte si aplikaci do telefonu nebo na počítač s Windows.</p></div>
   <button id="mobileDismiss" type="button" aria-label="Skrýt nabídku instalace">${ic('x')}</button>`
  const launch=link('mobileOfferOpen','Mobilní aplikace')
  launch.className='btn primary'
  const pcOffer=desktop('desktopOfferOpen')
  pcOffer.className='btn'
  launch.addEventListener('click',()=>dismiss())
  by('ntInvite')?.remove()
  banner.insertBefore(pair('miOfferLinks',launch,pcOffer),banner.lastElementChild)
  links.hidden=true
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
