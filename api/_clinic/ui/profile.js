// The two forms save independently. Never keep personal details in browser storage.
const employeeProfile=(()=>{
 const kinds=['attendance','lunch']
 const weekdays=['Pondělí','Úterý','Středa','Čtvrtek','Pátek']
 const title={attendance:'Docházka',lunch:'Obědy'}
 const on=v=>v?' checked':''
 const contactOf=p=>({email:p.email,phone:p.phone})
 function feedback(el,text,bad=false){
  el.className=bad?'error':'pr-status'
  el.textContent=text
 }
 function reminder(p,k){
  const v=p.prefs[k],attendance=k==='attendance',allowed=!attendance||p.canAttendance
  const hint=attendance?(allowed?'Jen pokud v osobním výkazu chybí dnešní zápis.':'K osobní docházce potřebujete oprávnění od správce.'):
    'Připomeneme vám vyplnění obědů. Objednávky v jídelně portál nevidí.'
  return `<section class="pr-kind" aria-labelledby="${k}Title">
   <label class="pr-switch">
    <span class="pr-symbol">${ic(attendance?'calendar-check':'utensils')}</span>
    <strong id="${k}Title">${title[k]}</strong>
    <input type="checkbox" role="switch" name="${k}Enabled" aria-describedby="${k}Hint"${on(allowed&&v.enabled)}${allowed?'':' disabled'}>
   </label>
   <p class="pr-hint" id="${k}Hint">${hint}</p>
   <div id="${k}Options" class="pr-options stack" hidden>
    <fieldset class="pr-days"><legend>Dny v týdnu</legend>
     <div>${weekdays.map((day,i)=>`<label><input type="checkbox" name="${k}Day" value="${i+1}" aria-label="${day}"${on(v.days.includes(i+1))}><span>${day.slice(0,2)}</span></label>`).join('')}</div>
    </fieldset>
    <label>Čas připomínky<select name="${k}Slot">${['morning','afternoon'].map(slot=>`<option value="${slot}"${slot===v.slot?' selected':''}>${esc(p.slots[slot])}</option>`).join('')}</select></label>
    <label class="pr-push"><input type="checkbox" name="${k}Push"${on(v.push)}>Také na zařízení</label>
   </div>
  </section>`
 }
 function body(p){
  const initials=p.name.trim().split(/\s+/).filter(w=>!w.endsWith('.')).slice(0,2).map(w=>w[0]).join('').toLocaleUpperCase('cs')
  return `<div class="pr-layout">
   <section class="card stack" aria-labelledby="profileName">
    <div class="pr-user"><span aria-hidden="true">${esc(initials)||ic('user')}</span>
     <div><h2 id="profileName">${esc(p.name)}</h2><p>${esc(p.role)}</p></div></div>
    <form class="stack" id="profileContacts" method="post">
     <h3>Kontaktní údaje</h3>
     <label>E-mail<input type="email" name="email" autocomplete="email" required maxlength="254" value="${esc(p.email)}"></label>
     <label>Telefon<input type="tel" name="phone" autocomplete="tel" required maxlength="32" placeholder="např. +420 777 123 456" value="${esc(p.phone)}"></label>
     <p class="pr-login">Přihlašovací jméno zůstane <b>${esc(p.username)}</b>.</p>
     ${pwd('password','Potvrďte změnu současným heslem',true)}
     <div id="profileContactStatus" role="status" aria-live="polite"></div>
     <button id="saveContacts" class="primary" type="submit" disabled>Uložit kontakty</button>
    </form>
    <button class="plain" id="profileSecurity" type="button">${ic('shield-check')}Zabezpečení účtu</button>
   </section>
   <form class="card stack" id="profileSettings" method="post" aria-labelledby="profileReminders">
    <div><h2 id="profileReminders">Připomínky</h2>
    <p>Zapnuté připomínky se zobrazí v portálu. O víkendech a českých svátcích je vynecháme.</p></div>
    <div>${kinds.map(k=>reminder(p,k)).join('')}</div>
    <div class="pr-device">
      ${ic('smartphone')}<div><b>Systémová oznámení</b><p id="profileDeviceInfo"></p></div>
      <button id="profileDevices" type="button">Nastavit zařízení</button>
    </div>
    <div id="profileReminderStatus" role="status" aria-live="polite"></div>
    <button id="saveReminders" class="primary" type="submit" disabled>Uložit připomínky</button>
   </form>
  </div>`
 }
 function syncFactor(){
  const form=$('profileContacts')
  if(!form||!user)return
  const otp=form.elements.otp
  if(otp&&!user.mfa)otp.closest('label').remove()
  if(!otp&&user.mfa)$('profileContactStatus').insertAdjacentHTML('beforebegin',otpField().replaceAll('otpHelp','profileOtpHelp'))
 }
 function contacts(p,current){
  const form=$('profileContacts'),f=form.elements,status=$('profileContactStatus'),save=$('saveContacts')
  syncFactor()
  $('dlg').addEventListener('close',syncFactor)
  let previous=contactOf(p)
  function controls(){
   save.disabled=f.email.value.trim()===previous.email&&f.phone.value.trim()===previous.phone
  }
  form.oninput=()=>{feedback(status,'');controls()}
  form.onsubmit=async e=>{
   e.preventDefault()
   if(save.disabled||!current())return
   const data={action:'contacts',uid:p.id,email:f.email.value.trim(),phone:f.phone.value.trim(),previous,
     password:f.password.value,otp:f.otp?.value}
   if(!/^(?:[1-9]\d{8}|(?:\+|00)[1-9]\d{7,14})$/.test(data.phone.replace(/[\s()-]/g,''))){
    feedback(status,'Zadejte devět číslic nebo celé číslo s mezinárodní předvolbou.',true)
    f.phone.focus()
    return
   }
   for(const el of f)el.disabled=true
   feedback(status,'Ukládám kontakty…')
   let focus
   try{
    const updated=await call('profile',data)
    if(!current()||updated.id!==p.id)return
    previous=contactOf(updated)
    user.email=f.email.value=updated.email
    f.phone.value=updated.phone
    feedback(status,'Kontaktní údaje jsou uložené.')
   }catch(error){
    feedback(status,error.message,true)
    focus=f.namedItem(error.field||'')
   }finally{
    f.password.value=''
    if(f.password.type==='text')toggle(f.password.nextElementSibling)
    if(f.otp)f.otp.value=''
    for(const el of f)el.disabled=false
    controls()
    if(current())focus?.focus()
   }
  }
  $('profileSecurity').onclick=securityMenu
 }
 function reminders(p,current,load){
  const form=$('profileSettings'),f=form.elements,status=$('profileReminderStatus'),save=$('saveReminders')
  const devices=$('profileDevices'),info=$('profileDeviceInfo')
  let previous=p.prefs,canPush=false
  const field=(k,name)=>f.namedItem(k+name)
  function choices(){
   const data=new FormData(form),prefs={}
   for(const k of kinds){
    if(k==='attendance'&&!p.canAttendance){prefs[k]=previous[k];continue}
    const enabled=field(k,'Enabled').checked
    prefs[k]={enabled,push:enabled&&canPush&&field(k,'Push').checked,
              days:data.getAll(k+'Day').map(Number),slot:field(k,'Slot').value}
   }
   return prefs
  }
  function controls(){
   const next=choices()
   for(const k of kinds)$(k+'Options').hidden=!field(k,'Enabled').checked
   save.disabled=devices.disabled||!kinds.some(k=>['enabled','push','slot','days'].some(v=>String(previous[k][v])!==String(next[k][v])))
  }
  function deviceState(data){
   canPush=data.devices>0&&data.pushAvailable
   info.textContent=!data.pushAvailable?'Doručování na zařízení teď není k dispozici.':
      !data.devices?'Připojte telefon nebo počítač a povolte oznámení.':
      'Počet připojených zařízení · '+data.devices+'. Každý telefon nebo počítač připojte zvlášť.'
   for(const k of kinds){
    field(k,'Push').disabled=!canPush
    if(!canPush)field(k,'Push').checked=false
   }
   controls()
  }
  devices.onclick=()=>teamNotices.open({reminders:true})
  form.addEventListener('deviceschange',async()=>{
   if(!current()||devices.disabled)return
   devices.disabled=save.disabled=true
   try{
    const updated=await load()
    if(current()&&updated.id===p.id)deviceState(updated)
   }catch(error){feedback(status,error.message,true)}
   finally{
    devices.disabled=false
    if(current())controls()
   }
  })
  form.oninput=()=>{feedback(status,'');controls()}
  form.onsubmit=async e=>{
   e.preventDefault()
   if(save.disabled||!current())return
   const prefs=choices()
   for(const k of kinds)if(prefs[k].enabled&&!prefs[k].days.length){
    feedback(status,'Vyberte alespoň jeden den pro připomínku '+(k==='attendance'?'docházky.':'obědů.'),true)
    field(k,'Day')[0].focus()
    return
   }
   const enabled=[...f].filter(el=>!el.disabled)
   for(const el of enabled)el.disabled=true
   feedback(status,'Ukládám připomínky…')
   try{
    const updated=await call('profile',{action:'settings',uid:p.id,prefs,previous})
    if(!current()||updated.id!==p.id)return
    previous=updated.prefs
    teamNotices.receive({due:updated.due})
    for(const k of kinds)field(k,'Push').checked=previous[k].push
    if(Array.isArray(updated.due))teamNotices.receive(updated)
    feedback(status,'Připomínky jsou uložené.')
   }catch(error){feedback(status,error.message,true)}
   finally{
    for(const el of enabled)el.disabled=false
    if(current())controls()
   }
  }
  deviceState(p)
 }
 async function open(site,head){
  const uid=user.id,load=()=>call('profile?uid='+uid)
  const heading=head('Můj profil','Kontakty a osobní připomínky')
  site.innerHTML=heading+'<p role="status">Načítám profil…</p>'
  const loading=site.lastElementChild
  const p=await load()
  if(!loading.isConnected||page!=='profil'||user?.id!==uid)return
  if(p.id!==uid){location.reload();return}
  teamNotices.receive({due:p.due})
  site.innerHTML=heading+body(p)
  const card=$('profileContacts'),current=()=>card.isConnected&&page==='profil'&&user?.id===uid
  contacts(p,current)
  reminders(p,current,load)
 }
 return {open}
})()
