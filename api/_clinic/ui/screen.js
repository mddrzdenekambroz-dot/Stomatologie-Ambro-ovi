'use strict';
const $=id=>document.getElementById(id)
const esc=v=>String(v??'').replace(/[<>"'&]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const ic=k=>`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="ic">${icons[k]||icons['circle']}</svg>`
const logo='<img class="logo" src="/logo.png" width="219" height="72" alt="Stomatologie Ambrožovi">'
const modules={
 attendance:['Moje docházka','Vlastní měsíční výkaz a jeho tisk.','calendar-days'],
 submit:['Odeslání výkazu','Výkaz pro účetní, vedení a zaměstnance.','send'],
 diar:['Diář HoboSoft','Obsazenost ordinací a přístup do on-line diáře.','calendar-days'],
 ceniky:['Ceníky','Základní ceny pro pacienty k tisku a stažení.','book-open'],
 agenda:['Program ordinací','Ordinační doba a přestávky.','calendar-clock'],
 stock:['Sklad','Přehled zásob a materiál k doplnění.','package'],
 devices:['Přístroje a revize','Přehled vybavení a servisních termínů.','stethoscope'],
 tasks:['Provozní úkoly','Společný přehled provozu a termínů.','list-checks'],
 leave:['Dovolené','Počty nepřítomných ve schválených termínech.','calendar-off'],
 team:['Tým kliniky','Jména a pracovní pozice.','users'],
}
let state,user,flashId,users=[],page='',busy=false
function noticeTarget(){
 const match=/^#(chat|ukolnicek)\/([1-9]\d{0,15})$/.exec(location.hash)
 if(match&&Number.isSafeInteger(Number(match[2])))return {page:match[1],id:Number(match[2])}
 return null
}
function flash(t){$('flash').textContent=t;clearTimeout(flashId);flashId=setTimeout(()=>$('flash').textContent='',4500)}
async function call(path,body){
 let res
 const proof=document.querySelector('meta[name=clinic-proof]')?.content
 const headers=body?{'Content-Type':'application/json'}:{}
 if(body&&proof)headers['X-Clinic-Proof']=proof
 try{res=await fetch('/api/'+path,{method:body?'POST':'GET',headers,credentials:'same-origin',cache:'no-store',redirect:'error',body:body?JSON.stringify(body):undefined})}
 catch{throw Error('Portál se nemůže spojit se serverem. Zkontrolujte připojení nebo otevřete odkaz znovu v nové kartě.')}
 if(res.status===401){leavePortal();throw Error('Přihlaste se znovu.')}
 let obj
 try{obj=await res.json()}catch{throw Error('Server nevrátil platnou odpověď. Otevřete prosím znovu odkaz na portál.')}
 if(!res.ok)throw Object.assign(Error(obj.error||'Operace se nezdařila.'),{field:obj.field,status:res.status})
 return obj
}
function processForm(fn){
 const form=$('act')
 form.onsubmit=async e=>{
  e.preventDefault()
  const b=form.querySelector('button[type=submit]')
  if(b.disabled)return
  b.disabled=true;$('err').textContent=''
  try{await fn(Object.fromEntries(new FormData(form)),form)}
  catch(e){if(form.isConnected&&form.querySelector('#err'))form.querySelector('#err').textContent=e.message;else flash(e.message)}
  finally{b.disabled=false}
 }
}
function pwd(name,label,current=false){
 return `<label>${label}<span class="pass"><input required type="password" maxlength="256" ${current?'':'minlength="12"'} name="${name}" autocomplete="${current?'current-password':'new-password'}"><button type="button" aria-label="Zobrazit heslo" data-show-password>${ic('eye')}</button></span></label>`
}
document.addEventListener('click',event=>{
 const button=event.target.closest('button[data-show-password]')
 if(button)toggle(button)
})
function toggle(b){
 const f=b.previousElementSibling,is=f.type==='password';f.type=is?'text':'password'
 b.innerHTML=ic(is?'eye-off':'eye');b.setAttribute('aria-label',is?'Skrýt heslo':'Zobrazit heslo')
}
function bindEntry(form,reg){
 const el=k=>form.elements.namedItem(k)
 const inputs=[...form.querySelectorAll('input')]
 const hints={
  code:'Doplňte jednorázový kód správce.',name:'Doplňte jméno a příjmení.',role:'Vyplňte nebo vyberte pracovní pozici.',
  username:'Vyplňte uživatelské jméno.',email:'Doplňte svou e-mailovou adresu.',phone:'Doplňte své telefonní číslo.',
  password:'Zadejte heslo.',repeat:'Napište heslo ještě jednou.'
 }
 const length=s=>Array.from(s).length
 const invisible=s=>/[\p{C}\p{Z}]/u.test(s.replaceAll(' ',''))
 function issue(k){
  const value=el(k).value,s=value.trim().normalize('NFC')
  if(!(k==='password'||k==='repeat'?value:s))return hints[k]
  switch(k){
   case 'name':case 'role':if(/[<>]/.test(s))return 'Vynechte znaky < a >.';break
   case 'email':if(el(k).validity.typeMismatch||!/^.+@.+\.[a-z]{2,}$/i.test(s)||s.includes('..')||s.startsWith('.')||s.includes('.@'))
    return 'Zkontrolujte adresu, například jana@firma.cz.';break
   case 'phone':{
    const number=s.replace(/[\s()-]/g,'')
    if(!/^(?:[1-9]\d{8}|(?:\+|00)[1-9]\d{7,14})$/.test(number))
     return 'Zadejte devět číslic nebo celé číslo s mezinárodní předvolbou.'
    break
   }
   case 'username':
    if(s.includes('@')){
     if(!/^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i.test(s))return 'Zadejte celý e-mail nebo přezdívku bez zavináče.'
    }else if(!/^[\p{L}\p{N}][\p{L}\p{N}._-]{2,63}$/u.test(s))
     return 'Zadejte 3 až 64 znaků bez mezer. Začněte písmenem nebo číslicí. Povolena je i tečka, pomlčka a podtržítko.'
    break
   case 'password':
    if(!reg)break
    if(length(value)<12||length(value)>128)return 'Heslo musí mít 12 až 128 znaků.'
    if(!s)return 'Heslo nemůže obsahovat pouze mezery.'
    if(invisible(value))return 'Heslo obsahuje neviditelný znak. Zkuste ho napsat ručně.'
    break
   case 'repeat':if(value!==el('password').value)return 'Hesla se neshodují. Zkontrolujte obě pole.';break
  }
  return ''
 }
 function message(k,reason){
  const field=el(k)
  if(!field||!$('msg-'+k))return
  $('msg-'+k).textContent=reason
  if(reason)field.setAttribute('aria-invalid','true')
  else field.removeAttribute('aria-invalid')
 }
 function focus(k){
  const target=el(k)
  if(!target)return
  target.focus({preventScroll:true})
  target.closest('label').scrollIntoView({block:'center',behavior:'instant'})
 }
 function progress(){
  if(!reg)return
  const p=el('password').value,match=el('repeat').value
  const valid=p&&!issue('password')
  $('pwdLength').textContent=!p?'12 až 128 znaků':length(p)<12?('Délka '+length(p)+' z 12'):(valid?'✓ Délka vyhovuje':'Zkontrolujte heslo')
  $('pwdLength').classList.toggle('good',!!valid)
  $('pwdSame').textContent=match&&p===match?'✓ Hesla se shodují':match?'Hesla se liší':'Zopakujte stejné heslo'
  $('pwdSame').classList.toggle('good',!!match&&p===match)
  $('pwdSame').classList.toggle('warn',!!match&&p!==match)
 }
 for(const input of inputs){
  const k=input.name
  const msg=document.createElement('span')
  msg.className='fieldIssue';msg.id='msg-'+k
  input.closest('label').appendChild(msg)
  const tip=reg&&k==='password'?' pwdLength':reg&&k==='repeat'?' pwdSame':''
  input.setAttribute('aria-describedby',msg.id+tip)
  input.oninput=()=>{
   $('err').textContent=''
   if(input.hasAttribute('aria-invalid'))message(k,issue(k))
   if(reg&&k==='password'&&el('repeat').hasAttribute('aria-invalid'))message('repeat',issue('repeat'))
   progress()
  }
  input.onblur=()=>{if(input.value)message(k,issue(k))}
 }
 if($('copyEmail'))$('copyEmail').onclick=()=>{
  const why=issue('email')
  if(why){message('email',why);focus('email');return}
  el('username').value=el('email').value.trim()
  el('username').dispatchEvent(new Event('input',{bubbles:true}))
  message('username',issue('username'))
  el('username').focus()
 }
 progress()
 return {
  check(){
   progress()
   let first=''
   for(const f of inputs){
    const why=issue(f.name)
    message(f.name,why)
    if(why&&!first)first=f.name
   }
   if(first)focus(first)
   return !first
  },
  show(k,reason){message(k,reason);focus(k)}
 }
}

function enter(mode='login',notice='',newTab=false){
 const bootstrap=!state.ready,reg=bootstrap||mode==='register'&&state.registration!==false
 if(state.ready&&['/','/registrace'].includes(location.pathname)&&!location.hash)history.replaceState(null,'',reg?'/registrace':'/')
 const title=bootstrap?'Založení účtu správce':reg?'Registrace zaměstnance':'Přihlášení'
 const help=bootstrap?'První účet bude spravovat přístup zaměstnanců. Údaje zadává pouze majitel kliniky.':reg?'Přístup získáte po schválení správcem kliniky. Všechna pole jsou povinná.':'Přihlaste se svým uživatelským jménem a heslem.'
 const un=`<div class="userField full"><label>Uživatelské jméno<input name="username" required autocomplete="username" autocapitalize="off" autocorrect="off" spellcheck="false" maxlength="254" ${reg?'placeholder="např. jana.nováková"':''}></label>${reg?'<button class="plain" id="copyEmail" type="button">Použít e-mail</button>':''}</div>`
 $('root').innerHTML=`<div id="entry"><div class="auth"><div class="identity"><div><div class="num">Ambrož 360°</div><strong>Portál kliniky</strong><p>Docházka, tým a provoz<br>na jednom místě.</p></div>
 <svg class="mark" viewBox="0 0 320 350" aria-hidden="true" fill="none" stroke-linejoin="round" stroke-width="2.8" stroke="url(#metal)"><defs><linearGradient id="metal" x1="0%" x2="95%" y1="0%" y2="100%"><stop stop-color="#f8d9a1"/><stop offset="60%" stop-color="#9f7d48"/><stop offset="100%" stop-color="#b4976344"/></linearGradient></defs>
 <path d="M47 120L107 39 212 135 125 312Z M182 107L254 47 308 134 239 302 184 194 M254 47L212 135 M152 258C178 253 191 284 211 248"/></svg>
 <div class="foot">Stomatologie Ambrožovi</div></div><div class="access">${logo}<h1>${title}</h1><p>${help}</p>
 <form id="act" class="stack" novalidate method="post">${notice?'<div class="note" role="status">'+esc(notice)+(newTab?' <a href="/" target="_blank" rel="noopener">Otevřít portál v nové kartě</a>':'')+'</div>':''}
 ${reg?`<div class="fields entryFields">
 ${bootstrap&&state.codeNeeded?'<label class="full">Jednorázový kód ze serveru<input required name="code" autocomplete="off" placeholder="Kód z okna serveru na počítači kliniky" autocapitalize="characters" spellcheck="false"></label>':''}
 <label>Jméno a příjmení<input name="name" required autocomplete="name" maxlength="80" placeholder="Včetně případného titulu"></label>
 <label>Pracovní pozice<input name="role" required list="roles" autocomplete="organization-title" maxlength="60" placeholder="Vyberte nebo napište"><datalist id="roles">${['Zubní lékař','Zubní lékařka','Ortodontistka','Dentální hygienistka','Zdravotní sestra','Zubní instrumentářka','Recepční','Administrativa','Úklid','Údržba'].map(n=>'<option>'+n+'</option>').join('')}</datalist></label>
 <label>E-mail<input type="email" name="email" autocomplete="email" required maxlength="254" placeholder="např. jana@firma.cz"></label>
 <label>Telefon<input type="tel" name="phone" autocomplete="tel" required maxlength="32" placeholder="např. +420 777 123 456"></label>${un}
 ${pwd('password','Heslo')+pwd('repeat','Heslo znovu')}</div>
 <div class="pwdProgress" aria-live="polite"><span id="pwdLength"></span><span id="pwdSame"></span></div>`:un+pwd('password','Heslo',true)}
 <div class="error" id="err" role="alert"></div>
 <button class="primary" type="submit">${bootstrap?'Vytvořit účet správce':reg?'Požádat o registraci':'Přihlásit se'} ${ic('arrow-right')}</button></form>
 ${bootstrap?'':`<div class="sub">${reg?'Už máte účet? <button class="plain" id="entrySwitch">Přihlásit se</button>':state.registration===false?'Registrace zaměstnanců je pozastavená.':'Jste tu poprvé? <button class="plain" id="entrySwitch">Zaregistrovat se</button>'}</div>`}</div></div></div>`
 if($('entrySwitch'))$('entrySwitch').onclick=()=>enter(reg?'login':'register')
 if(state.online){
  const c=$('act').elements.namedItem('code')
  if(c){
   c.placeholder='Kód ze soukromého aktivačního souboru'
   c.closest('label').firstChild.textContent='Aktivační kód správce'
   document.querySelector('.access h1+p').textContent='První účet zakládá majitel kliniky. Použijte jednorázový kód ze souboru Ambroz-aktivace-spravce.txt.'
  }
  document.querySelector('.access').insertAdjacentHTML('beforeend','<p class="small" style="margin-top:16px;text-align:center">Zkušební provoz · Nezadávejte údaje pacientů.</p>')
 }
 mobileInstall.entry(reg)
 const entry=bindEntry($('act'),reg)
 if(!reg)$('act').addEventListener('input',e=>{
  if(e.target.name!=='otp')$('loginFactor')?.remove()
  $('err').textContent=''
 })
 processForm(async (data,form)=>{
  if(!entry.check())return
  if('otp' in data&&!data.otp.trim()){
   form.elements.otp.focus()
   throw Error('Vyplňte aktuální ověřovací kód nebo jeden ze záložních kódů.')
  }
  const submit=form.querySelector('button[type=submit]')
  const initial=submit.innerHTML
  submit.textContent=bootstrap?'Zakládám účet správce…':reg?'Odesílám žádost…':'Přihlašuji…'
  delete data.repeat
  for(const k of ['name','role','username','email','phone','code'])if(data[k])data[k]=data[k].trim().replace(/\s+/g,' ')
  try{
   let result
   try{result=await call(bootstrap?'bootstrap':reg?'register':'login',data)}
   catch(error){
    if(!form.isConnected)return
    if(!reg&&error.field==='otp'){
     if(!$('loginFactor'))$('err').insertAdjacentHTML('beforebegin','<div id="loginFactor">'+otpField()+'</div>')
     else $('err').textContent=error.message
     form.elements.otp.value=''
     form.elements.otp.focus()
     return
    }
    if(error.field&&form.elements.namedItem(error.field)){entry.show(error.field,error.message);return}
    if(bootstrap){
     let fresh
     try{fresh=await call('state')}catch{}
     if(fresh?.ready){
      if(fresh.user?.admin){location.reload();return}
      return returnToLogin(data.username,'Účet správce už existuje. Přihlaste se zvoleným jménem a heslem.')
     }
    }
    throw error
   }
   if(!form.isConnected)return
   if(reg&&!bootstrap)return returnToLogin(data.username,'Žádost je u správce. Po schválení se můžete přihlásit.')
   if(bootstrap&&result.loginRequired){
    form.elements.password.value=form.elements.repeat.value=''
    return returnToLogin(data.username,'Účet správce byl vytvořen. Zadejte heslo a na váš e-mail pošleme přihlašovací kód.')
   }
   if(result.emailRequired){
    form.elements.password.value=''
    delete data.password
    return emailLogin(result,data.username)
   }
   await finishLogin(result,data.username,bootstrap)
  }finally{if(submit.isConnected)submit.innerHTML=initial}
 })
}

function returnToLogin(username,notice='',link=false){
 state.ready=true
 enter('login',notice,link)
 const form=$('act')
 form.elements.username.value=username
 form.elements.password.focus({preventScroll:true})
 form.querySelector('.note')?.scrollIntoView({block:'center'})
}
async function finishLogin(result,username,bootstrap=false){
 const message=bootstrap?'Účet správce byl vytvořen. ':''
 let fresh
 try{fresh=await call('state')}catch{
  return returnToLogin(username,message+'Spojení se serverem se přerušilo. Zkuste se přihlásit znovu.',true)
 }
 if(!fresh.user||fresh.user.id!==result.user?.id){
  return returnToLogin(username,message+'Prohlížeč neudržel přihlášení. Otevřete portál v nové kartě, povolte pro něj soubory cookie a přihlaste se.',true)
 }
 if(fresh.user.admin&&location.pathname==='/vedeni'&&['#sklad','#katalog','#zamestnanci'].includes(location.hash))location.reload()
 else if(location.pathname==='/dochazka.html'&&(fresh.user.admin||fresh.user.permissions.includes('attendance')))location.reload()
 else if(['/', '/index.html'].includes(location.pathname)&&(noticeTarget()||workdayUI.route(location.hash)||['#profil','#manual','#upozorneni','#obedy','#ucty','#vykazy','#ukolnicek','#chat',...Object.keys(modules).map(k=>'#'+k)].includes(location.hash)))location.reload()
 else location.replace('/')
}
function emailLogin({challenge,maskedEmail,mfa,expiresIn=300,retryAfter=60},username){
 const access=document.querySelector('#entry .access')
 access.innerHTML=`${logo}<h1>Ověření e-mailem</h1>
 <p id="emailHelp">Na adresu <strong dir="ltr">${esc(maskedEmail)}</strong> jsme poslali kód. Platí ${Math.ceil(expiresIn/60)} minut od odeslání.</p>
 <form id="act" class="stack emailLogin" method="post" novalidate>
 <label>Šestimístný kód z e-mailu
 <input name="code" required type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" spellcheck="false" aria-describedby="emailHelp err" dir="ltr"></label>
 ${mfa?otpField(false,true):''}
 <div class="error" id="err" role="alert"></div>
 <button class="primary" type="submit">Ověřit a přihlásit se ${ic('arrow-right')}</button>
 </form>
 <div class="sub"><p id="emailRetry" role="status">E-mail nepřišel? Zkontrolujte i složku se spamem.</p>
 <button class="plain" id="emailBack" type="button">${ic('arrow-left')} Zpět k přihlášení</button></div>`
 const form=$('act'),{code,otp}=form.elements,back=$('emailBack'),submit=form.querySelector('button[type=submit]')
 const retry=setTimeout(()=>{
  if(form.isConnected)$('emailRetry').textContent='Potřebujete nový kód? Vraťte se k přihlášení a znovu zadejte heslo.'
 },retryAfter*1000)
 const expiry=setTimeout(()=>{
  if(form.isConnected&&!submit.disabled)restart('Platnost kódu vypršela. Pro nový kód zadejte znovu heslo.')
 },expiresIn*1000)
 function clearStep(){
  clearTimeout(retry)
  clearTimeout(expiry)
  form.reset()
 }
 function restart(notice){
  clearStep()
  returnToLogin(username,notice)
 }
 back.onclick=()=>restart()
 form.oninput=e=>{
  $('err').textContent=''
  e.target.removeAttribute('aria-invalid')
 }
 code.onpaste=e=>{
  if(!e.clipboardData)return
  const value=e.clipboardData.getData('text').replace(/[\s-]/g,'')
  if(value.length<6)return
  e.preventDefault()
  if(!/^\d{6}$/.test(value)){
   $('err').textContent='Vložte jen šest číslic z e-mailu.'
   return
  }
  code.value=value
  code.dispatchEvent(new Event('input',{bubbles:true}))
 }
 code.focus()
 function invalid(field,message){
  field.setAttribute('aria-invalid','true')
  field.focus()
  field.select()
  $('err').textContent=message
 }
 processForm(async data=>{
  if(!/^\d{6}$/.test(data.code))return invalid(code,'Zadejte šest číslic z e-mailu.')
  if(mfa&&!data.otp.trim())return invalid(otp,'Zadejte kód z aplikace nebo záložní kód.')
  const initial=submit.innerHTML
  back.disabled=true
  submit.textContent='Ověřuji…'
  try{
   const body={challenge,code:data.code}
   if(mfa)body.otp=data.otp.trim()
   const result=await call('login',body)
   if(!form.isConnected)return
   clearStep()
   await finishLogin(result,username)
  }catch(error){
   if(!form.isConnected)return
   if(error.field==='challenge'||error.status===409||error.status===429)return restart(error.message)
   const field=error.field==='code'?code:error.field==='otp'?otp:null
   if(!field)throw error
   field.value=''
   invalid(field,error.message)
  }finally{
   back.disabled=false
   submit.innerHTML=initial
  }
 })
}

let leavingPortal=false
function leavePortal(broadcast=false){
 if(leavingPortal)return
 leavingPortal=true
 if(broadcast)try{localStorage.setItem('clinic-logout',String(Date.now()))}catch{}
 teamPresence.stop();assignments.stop();messenger.stop();clinicDiary.stop()
 $('dlg').close()
 $('dlg').replaceChildren()
 $('root').replaceChildren()
 $('flash').textContent=''
 location.replace('/')
}
async function logout(){
 teamPresence.stop()
 try{await call('logout',{});leavePortal(true)}
 catch(e){if(!leavingPortal){teamPresence.start(user.id);flash('Odhlášení se nezdařilo. Zkuste to znovu.')}}
}
function modal(title,body){
 const dialog=$('dlg')
 dialog.scrollTop=0
 dialog.innerHTML=`<div class="between"><h2 id="modalHeading">${esc(title)}</h2><button aria-label="Zavřít" class="close">${ic('x')}</button></div>${body}`
 dialog.querySelector('.close').onclick=()=>dialog.close()
 dialog.showModal()
}
$('dlg').addEventListener('close',()=>{
 if(!$('dlg').open)$('dlg').replaceChildren()
})
window.addEventListener('pagehide',()=>{
 $('dlg').replaceChildren()
 document.querySelectorAll('#entry input').forEach(input=>input.value='')
})
function otpField(pairing=false,withEmail=false){
 return `<label>${withEmail?'Kód z aplikace nebo záložní kód':'Ověřovací kód'}
 <input name="otp" required type="text" autocomplete="${withEmail?'off':'one-time-code'}" spellcheck="false" autocapitalize="off" autocorrect="off" ${pairing?'inputmode="numeric" pattern="[0-9]{6}" maxlength="6"':'maxlength="32"'} aria-describedby="otpHelp">
 <small id="otpHelp">${pairing?'Použijte šest číslic z ověřovací aplikace.':'Zadejte šest číslic z ověřovací aplikace nebo nepoužitý záložní kód. Každý kód platí jen jednou.'}</small></label>`
}
function securityMenu(){
 const email=user.admin
 const description=email?
  (user.mfa?'Kromě kódu z e-mailu zadáváte také kód z aplikace. Pokud ztratíte telefon, kód z aplikace nahradí záložní kód.':'Volitelně můžete k e-mailu přidat další ověření pomocí aplikace v telefonu.'):
  (user.mfa?'Přihlašujete se heslem a jednorázovým kódem. Záložní kódy uschovejte pro případ ztráty telefonu.':'Přidejte k heslu jednorázové kódy z aplikace v telefonu. Váš účet zůstane chráněný, i když někdo zjistí heslo.')
 modal('Zabezpečení účtu',`<div class="stack accountSecurity">
 ${email?`<section class="stack">
 <div class="between"><h3>Ověření e-mailem</h3><span class="pill green">Povinné</span></div>
 <p>Po zadání hesla vám při každém přihlášení pošleme kód na adresu <b>${esc(user.email)}</b>.</p>
 <a class="btn" href="#profil" id="emailProfile">${ic('mail')}Změnit e-mail v profilu</a>
 </section>`:''}
 <section class="stack">
 <div class="between"><h3>${email?'Ověření aplikací':'Dvoufázové ověření'}</h3><span class="pill ${user.mfa?'green':'amber'}">${user.mfa?'Zapnuto':'Vypnuto'}</span></div>
 <p>${description}</p>
 <button class="${user.mfa?'danger':'primary'}" id="factorAction">${ic('shield-check')}${user.mfa?'Vypnout':'Zapnout'} ${email?'ověření aplikací':'dvoufázové ověření'}</button>
 </section>
 <button id="accountPassword">${ic('key-round')}Změnit heslo</button>
 <button id="otherSessions">${ic('log-out')}Odhlásit ostatní zařízení</button>
 </div>`)
 if(email)$('emailProfile').onclick=()=>{
  $('dlg').close()
  $('profileContacts')?.elements.email.focus()
 }
 $('factorAction').onclick=()=>securityAction(user.mfa?'disable':'begin')
 $('accountPassword').onclick=password
 $('otherSessions').onclick=()=>securityAction('logout_others')
 $('factorAction').focus()
}
function securityAction(action){
 const begin=action==='begin',disable=action==='disable'
 const email=user.admin,factor=email?'ověření aplikací':'dvoufázové ověření'
 const heading=begin?'Nastavit '+factor:disable?'Vypnout '+factor:'Odhlásit ostatní zařízení'
 const hint=begin?'Připravte si ověřovací aplikaci, například Google Authenticator. Po ověření hesla se zobrazí klíč k propojení.':disable?
  (email?'Při dalším přihlášení budete stále potřebovat heslo a kód z e-mailu.':'Pro další přihlášení bude stačit heslo.')+' Všechny záložní kódy přestanou platit.':
  'V tomto prohlížeči zůstanete přihlášeni. Na ostatních zařízeních se budete muset znovu přihlásit.'
 modal(heading,`<form id="act" class="stack" method="post">
 <p id="securityHint">${hint}</p>
 ${pwd('password','Současné heslo',true)}
 ${disable?otpField():''}
 <div class="error" id="err" role="alert"></div>
 <button type="submit" class="${disable?'danger':'primary'}" id="securitySubmit">${begin?'Zobrazit klíč':heading}</button>
 <button type="button" class="plain" id="securityBack">Zpět</button>
 </form>`)
 $('act').elements.password.focus()
 $('securityBack').onclick=securityMenu
 processForm(async (data,form)=>{
  const dlg=$('dlg'),controls=dlg.querySelectorAll('.close,#securityBack')
  const block=e=>e.preventDefault()
  dlg.addEventListener('cancel',block)
  controls.forEach(b=>b.disabled=true)
  try{
   const result=await call('security',{action,...data})
   if(!form.isConnected||!dlg.open)return
   if(action==='begin'){
    action='confirm'
    const pass=form.elements.password
    if(pass.type==='text')toggle(pass.nextElementSibling)
    $('securityHint').textContent='Propojení dokončete do 10 minut. Po zapnutí vás portál odhlásí na ostatních zařízeních.'
    $('err').insertAdjacentHTML('beforebegin',`<div class="note stack securityPair">
    <p>V aplikaci přidejte účet <b>Ambrož 360°</b> a zvolte ruční zadání klíče a časové kódy (TOTP). Tento tajný klíč nikomu nesdělujte.</p>
    <code id="factorKey" dir="ltr"></code></div>${otpField(true)}`)
    $('factorKey').textContent=result.secret
    $('securitySubmit').textContent='Ověřit kód a zapnout'
    form.elements.otp.focus({preventScroll:true})
    return
   }
   if(action==='logout_others'){
    dlg.close()
    flash('Ostatní zařízení jsou odhlášena.')
    return
   }
   user.mfa=result.mfa
   if($('securityTip'))$('securityTip').hidden=user.mfa
   if(user.mfa)showBackupCodes(result.codes)
   else{
    dlg.close()
    flash(email?'Ověření aplikací je vypnuté. Ověření e-mailem zůstává povinné. Ostatní zařízení jsou odhlášena.':'Dvoufázové ověření je vypnuté. Ostatní zařízení jsou odhlášena.')
   }
  }catch(error){
   if(form.elements.otp)form.elements.otp.value=''
   throw error
  }finally{
   dlg.removeEventListener('cancel',block)
   controls.forEach(b=>b.disabled=false)
  }
 })
}
function showBackupCodes(codes){
 modal('Uložte si záložní kódy',`<div class="stack accountSecurity">
 <p class="note green" role="status">${user.admin?'Ověření aplikací je zapnuté. Při přihlášení zadejte kód z e-mailu i kód z aplikace.':'Dvoufázové ověření je zapnuté. Při dalším přihlášení použijte nový kód z aplikace.'}</p>
 <p>Když ztratíte telefon, můžete kód z aplikace nahradit jedním ze záložních kódů. Každý funguje jen jednou.</p>
 <div id="backupCodes" class="securityCodes">${codes.map(code=>`<code dir="ltr">${esc(code)}</code>`).join('')}</div>
 <p><b>Kódy vidíte pouze teď.</b> Uložte je do bezpečného správce hesel nebo si je opište a uschovejte odděleně od telefonu. Nikomu je neposílejte.</p>
 <button id="securityDone" class="primary">Kódy mám uložené</button></div>`)
 $('securityDone').onclick=()=>$('dlg').close()
 $('securityDone').focus({preventScroll:true})
}
function password(){
 modal('Změna hesla',`<form class="stack" id="act" method="post">${pwd('old','Dosavadní heslo',true)+pwd('password','Nové heslo')+pwd('repeat','Nové heslo znovu')}${user.mfa?otpField():''}<p class="small">Zvolte alespoň 12 znaků. Poté se na všech zařízeních přihlaste znovu.</p><div id="err" class="error" role="alert"></div><button class="primary" type="submit">Uložit a odhlásit se</button></form>`)
 $('act').elements.old.focus()
 processForm(async d=>{
  if(d.password!==d.repeat)throw Error('Hesla se liší.')
  await call('password',{old:d.old,password:d.password,otp:d.otp})
  leavePortal(true)
 })
}
function tile(url,title,subtitle,icon,primary=false){
 return `<a class="tile ${primary?'main':''}" href="${url}"><div class="between"><span class="symbol">${ic(icon)}</span>${ic('arrow-up-right')}</div><div><h3>${esc(title)}</h3><p>${esc(subtitle)}</p></div></a>`
}
function shell(){
 $('root').innerHTML=`<div class="bar"><div class="between"><a href="/" class="brand">${logo}</a><div class="row"><button id="noticeSettings" type="button" aria-label="Upozornění" title="Upozornění">${ic('bell')}<span>Upozornění</span></button><button id="accountSecurity">${ic('shield-check')}Zabezpečení</button><button id="logout">${ic('log-out')}Odhlásit se</button></div></div></div>
 <aside id="personalReminders" hidden aria-live="polite"></aside>
 <main id="site"></main>`
 $('accountSecurity').onclick=securityMenu
 $('logout').onclick=logout
 teamPresence.start(user.id)
}
const back=`<a href="#uvod" class="btn">${ic('arrow-left')} Zpět na portál</a>`
async function updateInbox(){
 const chat=document.querySelector('.tile[href="#chat"]'),tasks=document.querySelector('.tile[href="#ukolnicek"]')
 const home=$('opHome')
 if(!user||document.hidden||(!chat&&!tasks&&!home))return
 try{
  const counts=await call('inbox?user='+user.id)
  workdayUI.counts(home,counts.workday)
  for(const [tile,count,label] of [[chat,counts.unread,'Nepřečtené zprávy'],[tasks,counts.opened,'K vyřízení']]){
   if(!tile?.isConnected)continue
   tile.querySelector('.teamCount')?.remove()
   if(!count)continue
   const badge=document.createElement('span')
   badge.className='pill amber teamCount'
   badge.textContent=label+' · '+count
   tile.querySelector('.symbol').after(badge)
  }
 }catch{/* The links remain usable when the summary is temporarily unavailable. */}
}
function priceDate(){
 const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Prague'}).format(new Date())
 const warning=today<'2026-10-01'?'Ceníky zatím neplatí.':today>'2027-09-30'?'Platnost ceníků skončila.':''
 const status=$('priceStatus')
 if(status&&status.textContent!==warning){
  status.textContent=warning
  status.hidden=!warning
 }
}
function priceLists(site,head){
 const lists=[
  ['stomatologie','Stomatologie','16 výkonů'],
  ['ortodoncie','Ortodoncie','5 variant'],
  ['hygiena','Dentální hygiena','9 výkonů'],
  ['vse','Všechny ceníky','Všechny tři obory']
 ]
 site.innerHTML=head('Ceníky','Základní ceny pro pacienty od 1. 10. 2026 do 30. 9. 2027')+`
  <div class="stack priceLists">
   <div id="priceStatus" class="note amber" role="status" hidden></div>
   <div class="card">
    ${lists.map(([id,title,detail])=>{
     const all=id==='vse',href='/ceniky/'+id+'.pdf'
     return `<section class="between priceItem">
      <div class="row"><span class="priceDoc" aria-hidden="true">PDF</span>
       <div><h2>${title}</h2><p>${detail} · ${all?'3 strany':'1 strana'} A4</p></div></div>
      <div class="priceActions">
       <a class="btn primary" href="${href}" target="_blank" rel="noopener noreferrer" aria-label="Otevřít k tisku · ${title} (PDF v nové kartě)">${ic('external-link')} Otevřít k tisku</a>
       <a class="btn" href="${href}?download=1" download aria-label="Stáhnout PDF · ${title}">${ic('download')} Stáhnout</a>
      </div>
     </section>`
    }).join('')}
   </div>
   <div class="between"><p>V otevřeném PDF zvolte <b>Tisk</b>. Pokud se soubor stáhne, otevřete ho ze stažených souborů.</p>
   <a href="https://www.ambroz-dental.cz/cenik/" target="_blank" rel="noopener noreferrer">Ceník na webu kliniky ${ic('arrow-up-right')}</a></div>
  </div>`
 priceDate()
}
let releasePresence
async function render(){
 if(!user)return
 const target=noticeTarget()
 const hash=location.hash
 const enabled=key=>user.admin||!user.permissions.includes('no_'+key)
 // Reuse a mounted conversation or task view so switching via a notice keeps drafts.
 if(target?.page===page){
  if(page==='chat'&&enabled('chat')&&messenger.follow(target.id))return
  if(page==='ukolnicek'&&enabled('assignments')&&assignments.follow(target.id))return
 }
 assignments.stop()
 messenger.stop()
 clinicDiary.stop()
 releasePresence?.()
 releasePresence=null
 clearTimeout(flashId)
 $('flash').textContent=''
 $('dlg').close()
 page=target?.page||hash.slice(1)
 const can=key=>user.admin||user.permissions.includes(key)
 const head=(title,desc)=>`<div class="head between"><div><h1>${esc(title)}</h1><p>${esc(desc)}</p></div>${back}</div>`
 const site=$('site')
 window.scrollTo(0,0)
 if(page==='ucty'&&user.admin)releasePresence=teamPresence.watch('accounts',teamPresence.paint)
 if(page==='ukolnicek'&&enabled('assignments'))releasePresence=teamPresence.watch('assignments',teamPresence.paint)
 if(page==='chat'&&enabled('chat'))return messenger.open(site,head,target?.id)
 if(page==='ukolnicek'&&enabled('assignments'))return assignments.open(site,head,target?.id)
 if(target){
  site.innerHTML=head('Upozornění není dostupné','Tento účet nemá k dané části portálu přístup.')
  return
 }
 const workspace=workdayUI.route(hash)
 if(workspace)return workdayUI.open(site,head,workspace)
 if(page==='dnes'){
  if(can('agenda'))return dailyBoard.open(site,head,user)
  site.innerHTML=head('Dnes na klinice','Přístup k Programu ordinací vám může povolit správce portálu.')
  return
 }
 if(page==='manual')return staffManual.open(site,head)
 if(page==='profil'){await employeeProfile.open(site,head);return}
 if(page==='obedy'){await meals.open();return}
 if(page==='ceniky'){
   if(can('ceniky'))priceLists(site,head)
   else site.innerHTML=head('Ceníky','K ceníkům nemáte přístup. Může vám ho povolit správce portálu.')
   return
 }
 if(page==='zastupy'){
   if(can('agenda')&&can('edit_agenda'))await operatingCalendar.open(site,head,user.id)
   else site.innerHTML=head('Zástupy a změny provozu','Přístup vyžaduje oprávnění k úpravám programu ordinací.')
   return
 }
 if(page==='diar'){
   if(can('diar'))await clinicDiary.open(site,head)
   else site.innerHTML=head('Diář HoboSoft','Přístup k diáři vám může povolit správce portálu.')
   return
 }
 if(page==='vykazy'&&user.admin){await reportOverview(site,head);return}
 if(page==='ucty'&&user.admin){
   await accounts.open(site,head)
 }else if(!['submit','attendance'].includes(page)&&Object.hasOwn(modules,page)&&can(page)){
   await workArea.open(page,site,head)
 }else{
   const pending=user.admin?(await call('users')).users.filter(u=>u.status==='pending').length:0
   if(hash!==location.hash)return
   const personal=[],clinic=[],management=[]
   if(can('agenda'))clinic.push(tile('#dnes','Dnes na klinice','Obsazení ordinací, absence, zástupy a úkoly.','calendar-days',true))
   if(user.admin)management.push(tile('/vedeni','Vedení kliniky','Provoz, plánování a ekonomika kliniky.','layout-dashboard',true),tile('#ucty','Účty a oprávnění',pending?'Žádosti ke schválení · '+pending:'Schvalování registrací a přístupů.','user-round-cog'))
   if(can('diar'))clinic.push(tile('#diar',...modules.diar))
   if(can('ceniky'))clinic.push(tile('#ceniky',...modules.ceniky))
   if(can('agenda')&&can('edit_agenda'))clinic.push(tile('#zastupy','Zástupy a změny provozu','Jeden rozpis, podklady pro web, Facebook a tisk A4.','calendar-clock'))
   if(user.admin)management.push(tile('/vedeni#zamestnanci','Zaměstnanci','Evidence aktivních a neaktivních zaměstnanců.','users'))
   if(user.admin)management.push(tile('/vedeni#sklad','Sklad a nákupy','Načíst EAN, zkontrolovat ceny a připravit objednávku.','scan-barcode'))
   if(enabled('assignments'))personal.push(tile('#ukolnicek','Úkolníček','Zadat úkol kolegovi, změnit stav nebo přidat poznámku.','clipboard-list'))
   if(enabled('chat'))personal.push(tile('#chat','Týmový chat','Soukromé zprávy a skupinové konverzace.','messages-square'))
   if(can('attendance'))personal.push(tile('/dochazka.html','Moje docházka',can('submit')?(state.online&&!state.mail?'Vyplnit výkaz. Čeká se na zapnutí pošty.':'Vyplnit a odeslat měsíční výkaz.'):'Vyplnit a vytisknout měsíční výkaz.','calendar-check',!user.admin))
   personal.push(tile('#profil','Můj profil','Telefon, e-mail a osobní připomínky.','user-round-cog'))
   if(state.manual)personal.push(tile('#manual','Pracovní manuál','Postupy a pravidla pro práci v ordinaci.','book-open'))
   personal.push(tile('#obedy','Obědy','Jídelníček, objednávky a upozornění.','utensils'))
   if(!user.admin)for(const [k,v] of Object.entries(modules))if(can(k)&&!['submit','attendance','diar','ceniky'].includes(k))clinic.push(tile('#'+k,v[0],(can('edit_'+k)?'Správa':'Ke čtení')+' · '+v[1],v[2]))
   const category=(title,links)=>links.length?`<section class="op-category"><h2 class="section">${title}</h2><div class="tiles">${links.join('')}</div></section>`:''
   site.innerHTML=`<div class="head"><div class="kicker">${user.admin?'Správce kliniky':'Zaměstnanecký portál'}</div><h1>${esc(user.name)}</h1><p>${esc(user.role)} · ${esc(user.username)}</p></div>
   ${user.admin?`<div class="between note" id="securityTip" ${user.mfa?'hidden':''}><div class="row">${ic('shield-check')}K povinnému ověření e-mailem můžete přidat ověření aplikací.</div><button id="securityStart">Nastavit aplikaci ${ic('arrow-right')}</button></div>`:''}
   ${workdayUI.dashboard()}
   ${category('Moje práce',personal)}
   ${category('Ordinace a tým',clinic)}
   ${category('Správa kliniky',management)}
   ${user.admin?`<div class="card stack"><h2>Docházka zaměstnanců</h2><div class="between"><div><b>Osobní výkazy</b><p class="small">Po schválení vyplňuje každý zaměstnanec vlastní výkaz ve svém účtu.</p></div><a class="btn" href="/vedeni#dochazka">Otevřít formuláře ${ic('arrow-right')}</a></div>
   <div class="between"><div><b>Odesílání výkazů</b><p class="small">${state.mail?'SMTP nastaveno. Ověřte připojení a zkontrolujte přehled za měsíc.':'Přímé odesílání čeká na nastavení SMTP.'}</p></div><a class="btn" href="#vykazy">Odeslané výkazy ${ic('arrow-right')}</a></div></div>
   ${state.package?`<div class="card stack" style="margin-top:16px"><h2>Nasazení na klinice</h2><p class="small">Balíček pro správce obsahuje portál, formuláře a návod pro Windows. Účty a hesla z tohoto prostředí se do něj nepřenášejí.</p><div class="row"><a class="btn" download href="/Ambroz-portal-Windows.zip">${ic('download')} Portál pro Windows</a>${state.transfer?`<button type="button" id="keyTransfer">${ic('key-round')} Klíč k ekonomice pro Windows</button>`:''}<a class="btn" download href="/Ambroz-dochazka-formulare.zip">${ic('download')} Samostatné formuláře</a></div></div>`:''}`:''}
   ${user.admin?`<details class="card" style="margin-top:16px"><summary style="cursor:pointer;font-weight:650">Společné přehledy týmu</summary><p class="small" style="margin:12px 0">Zde uvidíte stejné možnosti správy jako pověření zaměstnanci.</p><div class="row">${Object.entries(modules).slice(2).map(([k,v])=>`<a href="#${k}" class="btn">${ic(v[2])}${esc(v[0])}</a>`).join('')}</div></details>`:''}
   <div class="footer">${user.admin?state.online?'Zkušební provoz · Pracujte pouze s testovacími údaji. Finanční podklady a živé objednávky obědů tu nejsou připojené.':'Účet správce zahrnuje ekonomiku i správu oprávnění. Ekonomika má samostatný třímístný kód majitele.':'Obědy máte k dispozici ve svém účtu. Ostatní části vám povoluje správce.'}</div>`
   updateInbox()
   if($('securityStart'))$('securityStart').onclick=()=>securityAction('begin')
   if($('keyTransfer'))$('keyTransfer').onclick=transferFinance
   mobileInstall.dashboard(user.id)
   if(page==='upozorneni')teamNotices.open()
 }
 window.scrollTo(0,0)
}
async function init(){
 try{
  state=await call('state');user=state.user
  if(!user){
   const registering=location.pathname==='/registrace'||location.hash==='#registrace'
   if(registering&&state.ready&&state.registration!==false)return enter('register')
   return enter('login',registering&&state.ready?'Registrace je pozastavená. Požádejte správce o její otevření.':'')
  }
  if(location.pathname!=='/'&&location.pathname!=='/index.html'){location.replace('/');return}
  shell();await render()
 }catch(e){
  $('root').innerHTML='<div id="entry"><div class="card stack"><p>'+esc(e.message)+'</p><button id="retryEntry">Načíst znovu</button><a class="btn" href="/">← Zpět na portál</a></div></div>'
  $('retryEntry').onclick=()=>location.reload()
 }
}
async function checkSession(){
 if(document.hidden||!user||leavingPortal||$('securitySubmit')?.disabled)return
 if(page==='ceniky')priceDate()
 const mfaBefore=user.mfa
 try{const latest=await call('state')
 if(leavingPortal||$('securitySubmit')?.disabled||mfaBefore!==user.mfa)return
 if(latest.user===undefined)return
 if(latest.user?.id!==user.id)return leavePortal()
 if(JSON.stringify(user)!==JSON.stringify(latest.user))location.reload()
 else updateInbox()
 }catch{/* Retry transient errors without discarding the active form. */}
}
window.onhashchange=event=>{
 if(mobileInstall.route(event))return
 render().catch(e=>{if($('site'))$('site').innerHTML=`<div class="head between"><p>${esc(e.message)}</p>${back}</div>`})
}
window.addEventListener('clinic-notice',updateInbox)
if('serviceWorker' in navigator)navigator.serviceWorker.addEventListener('message',e=>{
 if(e.data!=='notice:open'||!user)return
 if(location.hash==='#upozorneni')teamNotices.open()
 else if(noticeTarget())window.dispatchEvent(new Event('hashchange'))
})
window.addEventListener('pagehide',()=>{teamNotices.stop();assignments.stop();messenger.stop();clinicDiary.stop()})
document.addEventListener('visibilitychange',checkSession)
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()})
window.addEventListener('storage',e=>{if(e.key==='clinic-logout'&&user)leavePortal()})
setInterval(checkSession,30000)
init()

function transferFinance(){
 modal('Klíč k ekonomice pro Windows',`<form id="act" class="stack" autocomplete="off" method="post">
 <p>Jen při instalaci na vlastní server. Uložte <b>ekonomika.key</b> do složky <b>soukrome</b> v instalaci portálu. Soubor ponechte jen správci a zálohujte ho odděleně od instalačního balíčku.</p>
 <label>Kód majitele pro ekonomiku<input type="password" name="pin" inputmode="numeric" pattern="[0-9]{3}" required autocomplete="one-time-code" placeholder="Tři číslice"></label>
 <div id="err" class="error" role="alert"></div><button type="submit" class="primary">Stáhnout klíč</button></form>`)
 processForm(async (data,form)=>{
  form.elements.pin.value=''
  const res=await fetch('/api/economy',{method:'POST',headers:{'Content-Type':'application/json','X-Clinic-Proof':document.querySelector('meta[name=clinic-proof]')?.content||''},body:JSON.stringify({action:'transfer',pin:data.pin}),credentials:'same-origin',cache:'no-store',redirect:'error'})
  if(!res.ok)throw Error((await res.json()).error||'Stažení se nezdařilo.')
  if(res.headers.get('Content-Type')!=='application/octet-stream')throw Error('Zkontrolujte přihlášení.')
  if(!$('dlg').open||!form.isConnected)return
  const a=document.createElement('a')
  a.href=URL.createObjectURL(await res.blob());a.download='ekonomika.key'
  a.click();setTimeout(()=>URL.revokeObjectURL(a.href),30000)
  $('dlg').close()
 })
}

async function reportOverview(site,head){
 const fmt=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',dateStyle:'short',timeStyle:'short'})
 const month=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Prague',year:'numeric',month:'2-digit'}).format(new Date())
 site.innerHTML=head('Odeslané výkazy','Přehled odeslání přímo z portálu.')+`<div class="stack reportOverview">
 <section class="card stack"><div class="between"><h2>Odesílání výkazů</h2><span id="mailState" class="pill">Načítám…</span></div>
 <div id="mailInfo" class="small"></div><div class="row"><button id="mailCheck" disabled>${ic('shield-check')} Ověřit SMTP</button><a class="btn" href="/navod-gmail.pdf" target="_blank" rel="noopener">${ic('book-open')} Návod k nastavení Gmailu · PDF</a></div>
 <p class="small">Kontrola neodešle žádný e-mail. Pokud se PDF neotevře, <a href="/navod-gmail.pdf" download="Navod-Gmail.pdf" style="text-decoration:underline">stáhněte si návod</a>.</p>
 <p role="status" id="mailResult" hidden class="note"></p></section>
 <section class="card stack"><div class="between"><h2>Výkazy podle zaměstnanců</h2><div class="row"><input aria-label="Měsíc výkazu" type="month" id="mailMonth" value="${month}" min="2000-01" max="2099-12"><button aria-label="Obnovit" id="refreshReports">${ic('refresh-cw')}</button></div></div>
 <p class="small" id="reportCount"></p><div id="reportList" aria-live="polite"></div>
 <p class="small">Pro každý účet vidíte poslední pokus za vybraný měsíc. Přijetí serverem nepotvrzuje doručení do schránky. U nejasného výsledku nejprve zkontrolujte odeslanou poštu. Ruční zprávy mimo portál se zde nezobrazí.</p></section></div>`
 const picker=$('mailMonth'),check=$('mailCheck'),result=$('mailResult')
 let version=0
 async function load(){
  const v=++version
  $('reportList').textContent='Načítám přehled…'
  $('reportCount').textContent=''
  try{
   const r=await call('reports?month='+encodeURIComponent(picker.value))
   if(!picker.isConnected||v!==version)return
   $('mailState').className='pill '+(r.configured?'green':'amber')
   $('mailState').textContent=r.configured?'Nastaveno':'Čeká na nastavení'
   $('mailInfo').innerHTML=`<div class="mailGrid">${[['Odesílatel',r.sender],['Účetní',r.to],['Kopie',r.cc]].map(([k,val])=>`<div>${k}<b>${esc(val&&!val.endsWith('.invalid')?val:'Nenastaveno')}</b></div>`).join('')}</div>`
   if(!r.configured)$('mailInfo').insertAdjacentHTML('beforeend',state.online?'<p class="note">Ve Vercelu nastavte pro Production citlivou proměnnou GMAIL_APP_PASSWORD s heslem aplikace Google pro uvedeného odesílatele. Pak proveďte nové nasazení a ověřte SMTP.</p>':'<p class="note">Na serveru nastavte poštu podle návodu pro správce a restartujte portál.</p>')
   check.disabled=!r.configured
   $('reportCount').textContent='Přijato serverem · '+r.entries.filter(x=>x.state==='ok').length+' z '+r.entries.length
   $('reportList').innerHTML=r.entries.map(row=>`<div class="between reportRow"><b>${esc(row.name)}</b><div class="row"><span class="small">${row.when?fmt.format(new Date(row.when)):''}</span><span class="pill ${row.state==='ok'?'green':'amber'}">${row.state==='ok'?'Přijato serverem':row.state==='pending'?'Ověřit v poště':'Zatím bez výkazu'}</span></div></div>`).join('')
  }catch(e){if(picker.isConnected&&v===version)$('reportList').textContent=e.message}
 }
 check.onclick=async()=>{
  check.disabled=true
  result.hidden=false
  result.textContent='Ověřuji šifrované spojení, přihlášení a obě adresy…'
  try{
   await call('mailcheck',{})
   result.textContent='Přihlášení funguje. Poštovní server přijal obě adresy k odeslání. Kontrola skončila bez odeslání zprávy.'
  }catch(e){result.textContent=e.message}
  finally{check.disabled=false}
 }
 picker.onchange=load
 $('refreshReports').onclick=load
 await load()
}
