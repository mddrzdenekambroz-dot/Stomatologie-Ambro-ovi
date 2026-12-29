const meals=(()=>{
 const home='https://www.objednavkaobedu.cz/'
 let v=null,activeDate='',serial=0,device='',lock=false,installEvent=null,sw=null
 const pushBrowser=()=>window.isSecureContext&&'serviceWorker' in navigator&&'Notification' in window&&'PushManager' in window
 const appMode=()=>matchMedia('(display-mode: standalone)').matches||navigator.standalone
 const send=(action,obj={})=>call('lunch',{uid:user.id,action,...obj})
 const checked=x=>x?' checked':''
 const tm=t=>new Date(t*1000).toLocaleString('cs-CZ',{timeZone:'Europe/Prague',day:'numeric',month:'numeric',hour:'2-digit',minute:'2-digit'})
 const parse=d=>new Date(d+'T12:00Z')
 const fmt=(d,short=false)=>parse(d).toLocaleDateString('cs-CZ',{timeZone:'Europe/Prague',weekday:short?'short':'long',day:'numeric',month:short?'numeric':'long'})
 const dayTitle=d=>fmt(d).replace(/^./,c=>c.toLocaleUpperCase('cs'))
 const key=x=>Uint8Array.from(atob(x.replaceAll('-','+').replaceAll('_','/').padEnd(4*Math.ceil(x.length/4),'=')),n=>n.charCodeAt(0))
 const hex=async s=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s))),x=>x.toString(16).padStart(2,'0')).join('')
 const selected=()=>v?.canteens?.find(c=>c.id===v.canteen)
 const paid=d=>d.foods.some(f=>f.lunch&&f.ordered)
 const cart=d=>d.foods.some(f=>f.lunch&&f.basket)
 const eligible=d=>d.open&&d.foods.some(f=>f.open)
 const eligibleLunch=d=>d.open&&d.foods.some(f=>f.open&&f.lunch)
 const external=(text='Přejít do jídelny',url=home)=>`<a class="btn" target="_blank" rel="noopener noreferrer" href="${esc(url)}">${esc(text)} ${ic('external-link')}</a>`
 function detectInstall(e){e.preventDefault();installEvent=e;if($('installApp'))$('installApp').hidden=false}
 window.addEventListener('beforeinstallprompt',detectInstall)
 if('serviceWorker' in navigator&&window.isSecureContext){
  navigator.serviceWorker.register('/pwa.js',{scope:'/'}).then(()=>navigator.serviceWorker.ready).then(reg=>{sw=reg}).catch(()=>{})
  navigator.serviceWorker.addEventListener('message',e=>{if(e.data==='lunch:refresh'&&location.hash==='#obedy'&&!lock)open()})
 }
 async function currentDevice(){
  device=''
  if(!pushBrowser())return
  try{
   sw=await navigator.serviceWorker.getRegistration()
   const sub=await sw?.pushManager.getSubscription()
   if(sub)device=await hex(sub.endpoint)
  }catch{}
 }
 function panelError(msg){
  const area=$('lunchError')
  if(!area)return flash(msg)
  area.textContent=msg;area.scrollIntoView({block:'nearest'})
 }
 function preferences(){
  if(!v.available)return `<aside class="card mealSide stack">
   <h2>${ic('bell')} Připomínky obědů</h2>
   <p>V profilu si zvolíte dny a čas připomínky. Portál nevidí vaše objednávky v jídelně, takže vás upozorní i po objednání.</p>
   <button id="mealDevices" type="button">Připojit zařízení a vyzkoušet upozornění</button>
   <a class="btn" href="/#profil">Nastavit připomínky v profilu ${ic('arrow-up-right')}</a>
  </aside>`
  const local=!!device&&v.devices.includes(device)
  const on=Object.values(v.prefs).some(Boolean)
  const field=(k,label)=>`<label class="mealCheck"><input type="checkbox" name="${k}" aria-label="${label}"${checked(v.prefs[k])}><span></span></label>`
  const support=pushBrowser()
  const pushNote=!v.pushKey?'Správce musí na serveru povolit mobilní oznámení.':!support?'Pro oznámení otevřete portál přes HTTPS v podporovaném prohlížeči.':Notification.permission==='denied'?'Prohlížeč oznámení blokuje. Povolte je v nastavení webu.':local?'Toto zařízení je připojené.':v.devices.length?'Připojená zařízení · '+v.devices.length:'Žádné připojené zařízení.'
  const status=['email','push'].map(k=>v.delivery[k]&&v.delivery[k].state!=='ok'?`<p class="badNotice">${k==='email'?'E-mail':'Mobil'} · ${v.delivery[k].state==='gone'?'Připojte zařízení znovu.':v.delivery[k].state==='retry'?'Další pokus proběhne později.':'Poslední oznámení se nepodařilo odeslat.'}</p>`:'').join('')
  return `<aside class="card mealSide stack"><div class="between"><h2>${ic('bell')} Upozornění</h2><button class="plain" id="muteAll" ${on?'':'disabled'}>Vypnout vše</button></div>
  <form id="mealPrefs" class="stack">
   <div class="switchGrid"><span></span><b>E-mail</b><b>Mobil</b>
   <div><strong>Nové obědy</strong><p>Po zjištění nové nabídky</p></div>${field('emailNew','Nové obědy e-mailem')}${field('pushNew','Nové obědy na mobil')}
   <div><strong>Připomenutí</strong><p>Po 24 h bez výběru</p></div>${field('emailReminder','Připomenutí e-mailem')}${field('pushReminder','Připomenutí na mobil')}</div>
   <button id="savePrefs" type="submit" disabled>Uložit nastavení</button></form>
   <div class="mealChannel"><b>${ic('mail')} E-mail</b><p>${esc(user.email)}</p>${!v.mail?'<p class="badNotice">Doručování čeká na nastavení SMTP kliniky.</p>':(v.prefs.emailNew||v.prefs.emailReminder)?'<button id="testMail">Vyzkoušet e-mail</button>':''}</div>
   <div class="mealChannel"><b>${ic('smartphone')} Mobilní aplikace</b><p>${pushNote}</p>
   <div class="row">${local?'<button id="unpair">Odpojit zařízení</button>':`<button id="pair" ${!v.pushKey||!support?'disabled':''}>${ic('bell-plus')} Povolit na zařízení</button>`}
   ${v.devices.length>Number(local)?'<button id="unpairAll">Odpojit všechny telefony</button>':''}</div>
   ${local&&(v.prefs.pushNew||v.prefs.pushReminder)?'<button id="testPush">Vyzkoušet oznámení</button>':''}
   <button class="plain" id="installApp"  ${!installEvent||appMode()?'hidden':''}>Přidat na plochu</button>
   <details><summary>Jak aplikaci nainstalovat</summary><p>Na vlastním telefonu otevřete portál v prohlížeči. V Chromu pro Android zvolte v nabídce Přidat na plochu nebo Instalovat aplikaci. V Safari na iPhonu od iOS 16.4 použijte Sdílet a Přidat na plochu. Spusťte aplikaci z ikony, povolte oznámení a zapněte požadované volby v tabulce.</p></details></div>
   ${status}
   <p class="small">${on?'Portál kontroluje nabídku každých 30 minut. Lhůta 24 hodin běží od prvního zjištění nabídky pro daný den.':'Všechna upozornění na obědy jsou vypnutá.'}</p>
  </aside>`
 }
 function dayCard(){
  const days=(v.days||[]).filter(d=>d.foods.length)
  if(!days.length)return '<p class="note">Na příštích 31 dní zatím není v jídelníčku žádné jídlo.</p>'
  const d=days.find(d=>d.date===activeDate)||days.find(d=>eligibleLunch(d)&&!cart(d)&&!paid(d)&&!v.skip.includes(d.date))||days.find(eligible)||days[0]
  activeDate=d.date
  const ix=days.indexOf(d),chosen=v.skip.includes(d.date)
  const options=days.map(x=>`<option value="${x.date}"${x.date===d.date?' selected':''}>${esc(dayTitle(x.date))}${paid(x)?' · objednáno':cart(x)?' · v košíku':v.skip.includes(x.date)?' · bez oběda':!eligible(x)?' · zavřeno':''}</option>`).join('')
  const dayState=paid(d)?'<span class="pill green">Objednáno</span>':cart(d)?'<span class="pill amber">V košíku</span>':chosen?'<span class="pill">Bez oběda</span>':eligible(d)?'<span class="pill green">Lze objednat</span>':'<span class="pill">Uzavřeno</span>'
  return `<div class="mealDates"><button data-day="${days[ix-1]?.date||''}" aria-label="Předchozí den" ${ix?'':'disabled'}>${ic('chevron-left')}</button><select id="mealDate" aria-label="Datum oběda">${options}</select><button data-day="${days[ix+1]?.date||''}" aria-label="Další den" ${ix+1<days.length?'':'disabled'}>${ic('chevron-right')}</button></div>
   <div class="between">${dayState}<span class="small muted">${d.deadline?'Uzávěrka · '+esc(d.deadline):''}</span></div>
   ${selected()?.instant?'<p class="note">Jídelna používá předplacený košík. Vložené jídlo je třeba uhradit přímo v jídelně.</p>':''}
   <div class="mealRows">${d.foods.map(f=>`<article class="mealFood"><div class="mealDescription"><div class="kicker">${esc(f.type&&!/^\d+$/.test(f.type)?f.type:f.lunch?'Oběd':'Jídlo')}</div><h3>${esc(f.name)}</h3>
   ${f.allergens?`<p class="small">Alergeny · ${esc(f.allergens)}</p>`:''}
   ${f.ordered?`<span class="pill green">Objednáno · ${f.ordered}×</span>`:''}
   ${f.basket?`<span class="pill amber">V košíku · ${f.basket}×</span>`:''}</div>
   <div class="mealPrice"><b>${esc(f.price||'Cena v náhledu')}</b>
   ${f.open&&d.open?`<button class="${f.ordered||f.basket?'':'primary'}" data-food="${f.id}">${f.basket||(!selected().instant&&f.ordered)?'Upravit počet':'Vybrat'}</button>`:'<span class="muted small">Uzavřeno</span>'}</div></article>`).join('')}</div>
   ${!paid(d)&&!cart(d)&&eligibleLunch(d)?`<div><button id="skipDay">${chosen?'Zrušit volbu bez oběda':'Bez oběda'}</button><p class="small" style="margin-top:7px">${chosen?'Pro tento den jsou upozornění vypnutá.':'Volba vypne upozornění na tento den. Objednávky v jídelně nezmění.'}</p></div>`:''}`
 }
 function board(){
  if(!v.available)return `<div class="card mealConnect stack">
    <div class="mealIntro"><span class="mealIcon">${ic('utensils')}</span><h2>Objednat oběd</h2></div>
    <p>Jídelníček, objednávky a platby najdete po přihlášení na webu jídelny.</p>
    <div class="row">${external('Otevřít web jídelny')}</div>
  </div>`
  if(!v.connected)return `<div class="card mealConnect stack">
    <div class="mealIntro"><span class="mealIcon">${ic('utensils')}</span><div><h2>Propojte svou jídelnu</h2><p>Objednávka obědů</p></div></div>
    <p>Po přihlášení u jídelny uvidíte nabídku, ceny a své objednané porce. Propojení platí jen pro váš účet.</p>
    <div class="steps"><div>${ic('log-in')}<span>Přihlásíte se přímo na <b>objednavkaobedu.cz</b>. Heslo zůstává u jídelny.</span></div>
    <div>${ic('calendar-days')}<span>Vyberete jídelní lístek, den a počet porcí.</span></div>
    <div>${ic('circle-check')}<span>Před objednáním zkontrolujete cenu a výběr potvrdíte.</span></div></div>
    <div class="row"><button id="linkCanteen" class="primary">Propojit účet jídelny ${ic('arrow-up-right')}</button>${external('Otevřít web jídelny')}</div>
    <p class="small">Žádáme o prohlížení a objednávky. Platby ani změny profilu portál neprovádí. Upozornění lze upravit už před propojením.</p></div>`
  const chosen=selected()
  return `<div class="card mealBoard stack">
   <div class="between"><div><div class="kicker">Objednávka obědů</div><h2>${esc(chosen?.name||'Vyberte jídelní lístek')}</h2></div><button id="refreshMeals">${ic('refresh-cw')} Obnovit</button></div>
   ${v.canteens.length>1?`<label>Jídelní lístek<select id="chooseCanteen"><option value="">Zvolte jídelní lístek</option>${v.canteens.map(c=>`<option value="${c.id}" ${c.id===v.canteen?'selected':''}>${esc(c.name)}</option>`).join('')}</select></label>`:''}
   ${v.error?`<p class="error">${esc(v.error)} Zobrazené údaje mohou být starší.</p>`:''}
   ${chosen?'<div class="stack" id="mealDay">'+dayCard()+'</div>':''}
   <div class="between mealFoot">${external('Objednávky a platby u jídelny')}<button class="plain" id="disconnect">Odpojit účet</button></div>
   ${v.updated?`<p class="small">Poslední kontrola · ${tm(v.updated)}</p>`:''}
  </div>`
 }
 function paint(){
  if(location.hash!=='#obedy'||!$('site'))return
  $('site').innerHTML=`<div class="head between"><div><div class="kicker">${esc(user.name)}</div><h1>Obědy</h1></div>${back}</div>
   <div id="lunchError" class="error" role="alert"></div>
   ${v.available&&v.terms?`<div class="note between">Jídelna vyžaduje vaše odsouhlasení podmínek. ${external('Zobrazit podmínky',v.terms)}</div>`:''}
   <div class="mealLayout">${board()}${preferences()}</div>`
  if(!v.available){
   $('site').onclick=$('site').onchange=null
   $('mealDevices').onclick=()=>teamNotices.open({reminders:true})
   return
  }
  $('site').onclick=action
  $('site').onchange=e=>{
   if(e.target.id==='chooseCanteen'&&e.target.value){activeDate='';update('select',{company:Number(e.target.value)})}
   if(e.target.id==='mealDate')move(e.target.value)
   if(e.target.closest('#mealPrefs'))saveSettings()
  }
  $('savePrefs').hidden=true
  $('mealPrefs').onsubmit=e=>{e.preventDefault();saveSettings()}
 }
 function move(day){
  if(!day||lock)return
  activeDate=day;$('mealDay').innerHTML=dayCard()
 }
 async function open(){
  const id=++serial
  $('site').innerHTML='<div class="head"><h1>Obědy</h1><p>Načítám nastavení a jídelníček…</p></div>'
  try{
   const result=await call('lunch')
   if(result.available)await currentDevice()
   if(id!==serial||location.hash!=='#obedy')return
   v=result;paint();window.scrollTo(0,0)
   const action=new URLSearchParams(location.search).get('propojeni')
   if(action){
    history.replaceState(null,'','/#obedy')
    if(action==='connected')flash('Účet jídelny byl připojen.')
    else panelError(action==='cancel'?'Propojení jste zrušili.':'Propojení se nedokončilo. Spusťte ho prosím znovu.')
   }
   if(v.available&&v.connected&&v.updated&&Date.now()/1000-v.updated>1800&&!v.error)await update('refresh')
  }catch(e){if(location.hash==='#obedy')$('site').innerHTML=`<div class="card stack"><p>${esc(e.message)}</p>${back}</div>`}
 }
 function loading(yes){lock=yes;if($('site'))$('site').classList.toggle('mealBusy',yes)}
 async function update(name,data={},notice=''){
  if(lock)return
  loading(true)
  try{
   const result=await send(name,data)
   if(result.redirect){location.assign(result.redirect);return}
   v=result;paint()
   if(notice||result.notice)flash(result.notice||notice)
  }catch(e){
   try{v=await call('lunch');paint()}catch{}
   panelError(e.message)
  }finally{loading(false)}
 }
 async function saveSettings(off=false){
  const obj=Object.fromEntries(Object.keys(v.prefs).map(k=>[k,!off&&$('mealPrefs').elements[k].checked]))
  return update('settings',{prefs:obj},off?'Upozornění na obědy jsou vypnutá.':'Nastavení je uložené.')
 }

 async function pair(){
  if(!pushBrowser())return panelError('Otevřete portál v prohlížeči podporujícím oznámení.')
  loading(true)
  try{
   const perm=await Notification.requestPermission()
   if(perm!=='granted')throw Error('Oznámení nejsou v telefonu povolena.')
   sw=await Promise.race([navigator.serviceWorker.ready,new Promise((_,reject)=>setTimeout(()=>reject(Error('Aplikace není připravena. Obnovte stránku.')),9000))])
   const opts={userVisibleOnly:true,applicationServerKey:key(v.pushKey)}
   let sub=await sw.pushManager.getSubscription()
   if(!sub)sub=await sw.pushManager.subscribe(opts)
   const addr=await hex(sub.endpoint)
   if(!v.devices.includes(addr)&&!confirm('Připojit toto osobní zařízení k vašemu účtu? Pokud zde měl oznámení jiný uživatel, odběr se převede na vás.'))return
   v=await send('subscribe',{subscription:sub.toJSON()})
   device=addr
   if(!v.prefs.pushNew&&!v.prefs.pushReminder&&confirm('Povolit v telefonu nové nabídky i připomenutí po 24 hodinách? Jednotlivé volby lze změnit.')){
    v=await send('settings',{prefs:{...v.prefs,pushNew:true,pushReminder:true}})
   }
   paint();flash('Zařízení bylo připojeno.')
  }catch(e){panelError(e.name==='Error'?e.message:'Připojení zařízení se nezdařilo. Zkontrolujte oprávnění a přístup k internetu.')}
  finally{loading(false)}
 }
 async function unpair(all){
  if(!confirm(all?'Odpojit od účtu všechna zařízení pro mobilní upozornění?':'Odpojit tento telefon od upozornění?'))return
  loading(true)
  try{
   const targets=all?[...v.devices]:[device]
   for(const ep of targets)v=await send('unsubscribe',{device:ep})
   if(targets.includes(device)){
    try{const sub=await sw?.pushManager.getSubscription();await sub?.unsubscribe()}catch{}
    device=''
   }
   paint();flash('Odběr byl odpojen.')
  }catch(e){panelError(e.message)}
  finally{loading(false)}
 }
 function pick(food){
  const day=v.days.find(d=>d.date===activeDate)
  const f=day.foods.find(f=>f.id===food)
  const amount=selected().instant?f.basket:f.ordered
  modal('Výběr jídla',`<form id="act" class="stack"><div><p>${esc(fmt(day.date))}</p><h3 style="margin-top:5px">${esc(f.name)}</h3><p>${esc(f.price)}</p></div>
    ${f.allergens?`<p>Alergeny · ${esc(f.allergens)}</p>`:''}
    <label>Výsledný počet porcí<input name="amount" type="number" inputmode="numeric" min="1" max="20" required value="${amount||1}"></label>
    ${amount?`<p class="note">Nyní máte ${amount} porcí. Zadáváte nový celkový počet. Storno vyřídíte na webu jídelny.</p>`:''}
   <div id="err" role="alert" class="error"></div><button type="submit" class="primary">Zkontrolovat cenu a objednávku</button><p class="small center">V tomto kroku se ještě nic neobjedná.</p></form>`)
  processForm(async data=>{
   const args={company:v.canteen,date:day.date,food,amount:Number(data.amount)}
   let result
   try{result=await send('preview',args)}
   catch(error){
    $('dlg').close()
    try{v=await call('lunch');paint()}catch{}
    panelError(error.message)
    return
   }
   if(!$('dlg').open||page!=='obedy'||!$('act')?.elements.amount)return
   const obj=result.preview
   const details=obj.fields.filter(([k,n])=>!((k==='Jídlo'&&n===obj.food.name)||(k==='Počet porcí'&&Number(n)===obj.amount)))
   $('dlg').close()
   modal('Potvrzení objednávky',`<form id="act" class="stack">
    <div><p>${esc(selected().name)} · ${esc(fmt(obj.date))}</p>
    <h3 style="margin:7px 0">${esc(obj.food.name)}</h3>
    <b>${obj.amount}× ${esc(obj.food.price||'dle náhledu jídelny')}</b></div>
    <div class="mealQuote">${details.map(([k,n])=>`<div class="between"><span>${esc(k)}</span><b>${esc(n)}</b></div>`).join('')}</div>
    <p class="note">${obj.instant?'Potvrdíte vložení do košíku. Následnou platbu vyřídíte u jídelny.':'Potvrzením závazně objednáte uvedené porce. Jídelna může odečíst cenu z kreditu.'}</p>
    <div class="error" id="err"></div>
    <div class="between"><button type="button" id="cancelMeal">Zpět</button><button type="submit" id="payMeal" class="primary">${obj.instant?'Potvrdit vložení do košíku':'Závazně objednat'}</button></div></form>`)
   $('cancelMeal').onclick=()=>$('dlg').close()
   processForm(async()=>{
    $('dlg').querySelector('.close').disabled=true
    $('dlg').oncancel=e=>e.preventDefault()
    $('cancelMeal').disabled=true
    $('payMeal').textContent='Čekám na jídelnu…'
    try{await update('confirm',{token:obj.token,approved:true})}
    finally{$('dlg').oncancel=null;$('dlg').close()}
   })
  })
 }
 function action(e){
  if(location.hash!=='#obedy'||lock)return
  const b=e.target.closest('button')
  if(!b)return
  if(b.dataset.day)return move(b.dataset.day)
  if(b.dataset.food)return pick(Number(b.dataset.food))
  switch(b.id){
   case 'linkCanteen':return update('connect')
   case 'disconnect':if(confirm('Odpojit jídelnu a smazat místní kopii její nabídky? Existující objednávky zůstanou v jídelně.'))return update('disconnect',{},'Účet jídelny byl odpojen.');break
   case 'refreshMeals':return update('refresh',{},'Jídelníček byl aktualizován.')
   case 'skipDay':return update('skip',{company:v.canteen,date:activeDate,skip:!v.skip.includes(activeDate)})
   case 'muteAll':return saveSettings(true)
   case 'testMail':if(confirm('Odeslat zkušební upozornění na '+user.email+'?'))return update('testNotice',{channel:'email',approved:true});break
   case 'testPush':if(confirm('Odeslat zkušební upozornění na toto zařízení?'))return update('testNotice',{channel:'push',device,approved:true});break
   case 'pair':return pair()
   case 'unpair':return unpair(false)
   case 'unpairAll':return unpair(true)
   case 'installApp':if(installEvent){installEvent.prompt();installEvent=null;b.hidden=true}break
  }
 }
 return {open}
})()
