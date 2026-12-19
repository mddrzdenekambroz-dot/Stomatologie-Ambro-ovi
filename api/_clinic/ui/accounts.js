// Account decisions belong to the administrator. The server independently checks every permission.
const accounts=(()=>{
 const sections={
  diar:'Vidět časové bloky. Správa dovolí přenos a přípravu přesunů na recepci. Termín ukládá obsluha v HoboSoftu.',
  agenda:'Přidat a odebrat provozní upozornění.',
  shifts:'Vybrat platnou variantu rozvrhu.',
  stock:'Upravit zásoby, minima a objednaná množství.',
  devices:'Změnit termín další kontroly.',
  tasks:'Přidat úkol z nabídky, upravit termín a splnění.',
  leave:'Vidět jména žadatelů a rozhodovat o žádostech.',
  team:'Upravit jména v plánu obsazení.',
  project:'Přidat milník z nabídky, upravit termín a splnění.'
 }
 const keys=Object.keys(sections)
 const personal={assignments:'Úkolníček',chat:'Týmový chat',board:'Nástěnka',incidents:'Předávky a závady',
  checks:'Kontroly ordinací',leave_requests:'Žádosti o dovolenou'}
 const personalHelp={assignments:'Zadávat a přijímat osobní úkoly.',chat:'Psát kolegům a vytvářet skupiny.',
  board:'Číst oznámení vedení a potvrzovat přečtení.',incidents:'Předávat práci kolegům a hlásit závady.',
  checks:'Vyplnit ranní a večerní seznam v ordinaci.',leave_requests:'Požádat o vlastní volno a vidět domluvené zástupy.'}
 const allowed=perms=>Object.keys(personal).filter(k=>!perms.includes('no_'+k)).map(k=>personal[k])
 const labels={all:'Všechny',pending:'Ke schválení',active:'Aktivní',disabled:'Pozastavené'}
 const status={pending:['Čeká','amber'],active:['Aktivní','green'],disabled:['Pozastaveno','red']}
 const date=new Intl.DateTimeFormat('cs-CZ',{dateStyle:'medium',timeStyle:'short',timeZone:'Europe/Prague'})
 const normal=t=>t.toLocaleLowerCase('cs-CZ').normalize('NFD').replace(/\p{M}/gu,'')
 const iconName=name=>name.trim().split(/\s+/).filter(w=>!w.endsWith('.')).slice(0,2).map(w=>Array.from(w)[0]).join('').toLocaleUpperCase('cs-CZ')
 const badge=u=>`<span class="pill ${status[u.status][1]}">${status[u.status][0]}</span>`
 function person(u){
  return `<div class="ac-person"><span class="ac-avatar" aria-hidden="true">${u.admin?ic('shield-check'):esc(iconName(u.name))}</span>
   <div><b>${esc(u.name)}${u.status==='active'?teamPresence.marker(u.id):''}</b><p class="small">${esc(u.role)} · ${esc(u.username)}</p></div></div>`
 }
 function accessText(perms){
  const read=keys.filter(k=>perms.includes(k)&&!perms.includes('edit_'+k))
  const edit=keys.filter(k=>perms.includes('edit_'+k))
  const lines=[perms.includes('submit')?'Docházka s odesláním':perms.includes('attendance')?'Vlastní docházka':'']
  lines.push(...allowed(perms))
  if(perms.includes('ceniky'))lines.push(modules.ceniky[0])
  if(read.length)lines.push('Čtení ('+read.length+')')
  if(edit.length)lines.push('Správa ('+edit.length+')')
  return lines.filter(Boolean).join(' · ')||'Pouze obědy'
 }
 function row(u){
  const summary=u.admin?(u.owner?'Hlavní správce':'Druhý správce')+' · plný přístup':u.status==='active'?accessText(u.permissions):'Bez přístupu'
  const title={pending:'Posoudit',active:'Oprávnění',disabled:'Obnovit účet'}[u.status]
  return `<div class="line${u.admin?' admin':''}" data-user="${u.id}">
   ${person(u)}
   <div class="ac-info"><div>${esc(u.email)}</div><div>${esc(u.phone||'Telefon neuveden')}</div><p>${summary}</p></div>
   <div>${badge(u)}</div><div class="actions">${u.admin?(user.owner&&!u.owner?`<button data-revoke="${u.id}">Odebrat správu</button>`:''):`<button class="${u.status==='pending'?'primary':''}" data-rights="${u.id}">${title}</button>`}</div>
   </div>`
 }
 async function open(site,head){
  const data=await call('users')
  if(page!=='ucty'||!user?.admin)return
  users=data.users
  site.innerHTML=head('Účty a oprávnění','Schvalujte nové registrace a nastavte přístup každému zvlášť.')+`
  <div class="ac-view stack">
    <section class="card ac-intro between">
     <div class="row"><span class="ac-symbol">${ic('user-round-plus')}</span>
      <div><h2>Registrace zaměstnanců</h2>
      <p class="small">${data.registration?'Noví zaměstnanci mohou požádat o účet. Přihlásí se až po schválení.':'Příjem nových žádostí je pozastavený. Existující účty dál fungují.'}</p></div></div>
     <div class="row"><button id="registrationToggle" class="${data.registration?'':'primary'}">${data.registration?'Pozastavit registrace':'Otevřít registrace'}</button>
      ${data.registration?`<button class="primary" id="addEmployee">${ic('plus')} Přidat zaměstnance</button>`:''}</div>
    </section>
    ${data.initialized?'':`<div class="note between">Pro vytvoření prvních týmových přehledů otevřete Vedení kliniky.<a class="btn" href="/vedeni">Otevřít vedení ${ic('arrow-right')}</a></div>`}
    <section class="card ac-directory">
     <div class="between"><h2>Účty <span class="ac-total">${users.length}</span></h2>
      <div class="row"><button id="accountHistory">${ic('history')} Historie změn</button><button id="refreshAccounts" aria-label="Obnovit seznam" title="Obnovit seznam">${ic('refresh-cw')}</button></div></div>
     <div class="between ac-tools">
      <div class="ac-filters" role="group" aria-label="Filtrovat účty podle stavu">
       ${Object.entries(labels).map(([k,label])=>{
         const count=users.filter(u=>k==='all'||u.status===k).length
         return `<button type="button" data-status="${k}" aria-pressed="${k==='all'}">${label} <span class="${k==='pending'&&count?'amber':''}">${count}</span></button>`
       }).join('')}
      </div>
      <label class="ac-search">${ic('search')}<input type="search" id="accountSearch" aria-label="Hledat účet" placeholder="Jméno, kontakt nebo pozice"></label>
     </div>
     <div id="list"></div>
     <div id="emptyUsers" class="empty" hidden role="status">Tomuto výběru neodpovídá žádný účet.</div>
    </section>
    <p class="footer">Každý aktivní účet může objednávat vlastní obědy. Správu účtů a ekonomiku má pouze správce.</p>
  </div>`
  let filter='all'
  const draw=()=>{
   const q=normal($('accountSearch').value.trim())
   const phone=q.replace(/[\s()-]/g,'').replace(/^00/,'+')
   const found=users.filter(u=>(filter==='all'||u.status===filter)&&(
    normal([u.name,u.username,u.role,u.email].join(' ')).includes(q)||(phone&&u.phone?.includes(phone))))
   $('list').innerHTML=found.map(row).join('')
   $('emptyUsers').hidden=!!found.length
   for(const btn of site.querySelectorAll('[data-status]'))btn.setAttribute('aria-pressed',String(btn.dataset.status===filter))
  }
  for(const btn of site.querySelectorAll('[data-status]'))btn.onclick=()=>{filter=btn.dataset.status;draw()}
  $('accountSearch').oninput=draw
  $('list').onclick=e=>{
   const revoke=e.target.closest('[data-revoke]')
   if(revoke)return coadmin(users.find(u=>u.id===Number(revoke.dataset.revoke)),false)
   const b=e.target.closest('[data-rights]')
   if(b)rights(Number(b.dataset.rights))
  }
  $('refreshAccounts').onclick=()=>render().catch(e=>flash(e.message))
  $('registrationToggle').onclick=async e=>{
   const b=e.currentTarget
   b.disabled=true
   try{
    await call('registration',{open:!data.registration})
    await render()
    flash(data.registration?'Příjem žádostí je pozastavený.':'Registrace jsou otevřené.')
   }catch(error){flash(error.message)}
   finally{b.disabled=false}
  }
  if($('addEmployee'))$('addEmployee').onclick=()=>invite(data.link)
  $('accountHistory').onclick=history
  draw()
 }

 function invite(link){
  modal('Přidat zaměstnance',`<div class="stack ac-invite">
   ${link?`<p>Pošlete zaměstnanci tento odkaz. Každý člen týmu si vytvoří vlastní přihlašovací údaje.</p>
     <label>Odkaz na registraci<input readonly id="registrationLink" value="${esc(link)}"></label>
     <button id="copyRegistration" class="primary">${ic('copy')}Kopírovat odkaz</button>
     <p id="copyResult" role="status" class="small"></p>`:
     `<div class="note">${state.transfer?'Tento soukromý náhled je dostupný jen vám.':'Tato instalace je dostupná jen na tomto počítači.'} Po spuštění portálu na sdíleném serveru s HTTPS zde najdete odkaz pro zaměstnance.</div>`}
    <ol class="ac-steps">
     <li>Zaměstnanec vyplní registraci a zvolí <b>Požádat o registraci</b>.</li>
     <li>U nové žádosti klikněte na <b>Posoudit</b>. Ověřte osobně jméno, pracovní pozici, e-mail a telefon.</li>
     <li>Nastavte oprávnění a zvolte <b>Schválit účet</b>. Dejte zaměstnanci vědět, že se může přihlásit.</li>
    </ol></div>`)
  if(link)$('copyRegistration').onclick=async ()=>{
   const input=$('registrationLink'),result=$('copyResult')
   try{await navigator.clipboard.writeText(link);result.textContent='Odkaz je ve schránce.'}
   catch{input.focus();input.select();result.textContent='Označený odkaz zkopírujte ručně.'}
  }
 }

 function historyItem(item){
  const desc={grant_admin:'Přidělen plný přístup druhého správce',revoke_admin:'Odebrána správa a pozastaven účet',opened:'Registrace otevřeny',closed:'Registrace pozastaveny',active:'Účet je aktivní',disabled:'Přístup odebrán',pending:'Čeká na schválení'}[item.status]
  const perms=item.permissions
  const lines=item.status==='active'?['Vlastní obědy',...allowed(perms),...Object.entries(modules)
   .filter(([k])=>perms.includes(k))
   .map(([k,v])=>v[0]+(keys.includes(k)?(perms.includes('edit_'+k)?' (správa)':' (čtení)'):''))]:[]
  return `<div class="ac-entry"><div class="small muted">${esc(date.format(item.stamp*1000))}</div>
    <b>${item.name?esc(item.name)+' · '+esc(item.username)+' · ':''}${esc(desc)}</b>
    ${lines.length?`<p class="small">${esc(lines.join(' · '))}</p>`:''}</div>`
 }
 async function history(){
  try{
   const data=await call('history')
   if(page!=='ucty'||$('dlg').open)return
   modal('Historie změn',`<p class="small">Posledních až 50 rozhodnutí správce o přístupu a registracích. Časy jsou uvedeny pro Prahu.</p>
    <div class="ac-history">${data.changes.map(historyItem).join('')||'<p class="empty">Zatím nejsou zaznamenané žádné změny.</p>'}</div>`)
  }catch(e){flash(e.message)}
 }

 function coadmin(u,grant){
  if(!user?.owner||!u||u.owner)return
  const title=grant?'Schválit jako druhého správce':'Odebrat správu a pozastavit účet'
  modal(title,`<form class="stack" id="act" method="post">
    ${person(u)}
    <p>${esc(u.email)} · ${esc(u.phone||'Telefon neuveden')}</p>
    <p class="note">${grant?'Tento účet získá plný přístup ke společným datům kliniky, ekonomice, přehledům i správě zaměstnanců a jejich účtů. Přihlašovací údaje a osobní výkazy zůstanou oddělené.':'Uživatel se ihned odhlásí na všech zařízeních a ztratí přístup. Sdílená data kliniky zůstanou zachována.'}</p>
    <label class="row"><input type="checkbox" required name="verified"> ${grant?'Osobně jsem ověřil(a) totožnost majitele účtu a souhlasím s plným přístupem.':'Potvrzuji pozastavení tohoto účtu.'}</label>
    ${pwd('password','Vaše heslo hlavního správce',true)}${user.mfa?otpField():''}
    <div id="err" role="alert" class="error"></div>
    <button class="${grant?'primary':'danger'}" type="submit">${title}</button></form>`)
  processForm(async d=>{
   await call('users',{action:'coadmin',grant,id:u.id,username:u.username,previous:u.status,password:d.password,otp:d.otp})
   $('dlg').close()
   if(page==='ucty')await render()
   flash(grant?'Druhý správce má plný přístup.':'Správa odebrána a účet pozastaven.')
  })
 }

 function edit(id){
  const u=users.find(a=>a.id===id)
  if(!user?.admin||!u||u.admin)return
  const pending=u.status==='pending',disabled=u.status==='disabled'
  const check=(name,label,description='')=>`<input type="checkbox" name="${name}" aria-label="${esc(label)}" ${description?'aria-describedby="'+description+'"':''} ${u.permissions.includes(name)?'checked':''}>`
  const button=pending?'Schválit účet':disabled?'Aktivovat účet':'Uložit oprávnění'
  modal(pending?'Posoudit registraci':disabled?'Obnovit účet':'Oprávnění zaměstnance',`
   <form id="act" class="ac-rights stack" method="post">
    <div class="ac-id"><div class="between">${person(u)} ${badge(u)}</div>
     <p class="small">${esc(u.email)} · ${esc(u.phone||'Telefon neuveden')}</p>
     ${pending?'<p class="small">Před schválením ověřte osobně jméno, pracovní pozici, e-mail a telefon.</p>':''}</div>
    <div class="ac-own">
      <label>${check('attendance','Moje docházka')}<span>Moje docházka<small>Vyplnit a vytisknout vlastní výkaz.</small></span></label>
      <label>${check('submit','Odeslání výkazu')}<span>Odeslání výkazu<small>Odeslat výkaz účetní s kopií majiteli.</small></span></label>
      ${Object.entries(personal).map(([key,title])=>`<label><input type="checkbox" name="${key}" aria-label="${title}" ${u.permissions.includes('no_'+key)?'':'checked'}><span>${title}<small>${personalHelp[key]}</small></span></label>`).join('')}
      <label class="ac-prices">${check('ceniky','Ceníky')}<span>Ceníky<small>Otevřít, tisknout a stáhnout ceníky pro pacienty.</small></span></label>
    </div>
    <div class="ac-grid">
     <div class="ac-heading"><b>Týmové přehledy</b><span>Vidět</span><span>Spravovat</span></div>
     ${keys.map(k=>{
       const title=modules[k][0]
       return `<div class="ac-right">
          <div><b>${esc(title)}</b><p id="help-${k}">${sections[k]}</p></div>
          <label>${check(k,'Vidět · '+title)}</label>
          <label>${check('edit_'+k,'Spravovat · '+title,'help-'+k)}</label>
         </div>`
     }).join('')}
    </div>
    <p class="small">Správa zahrnuje i zobrazení přehledu. Účty a ekonomiku spravují pouze správci.</p>
    ${user.owner&&!disabled&&!users.some(x=>x.admin&&!x.owner)?'<button type="button" id="coadmin">Schválit jako druhého správce</button>':''}
    <div class="ac-bottom">
     <div id="err" role="alert" class="error"></div>
     <div class="between" id="acActions">
       ${disabled?'<span></span>':`<button type="button" class="danger" id="disable">${pending?'Zamítnout':'Pozastavit účet'}</button>`}
       <button class="primary" type="submit">${button}</button>
     </div>
     <div id="acConfirm" hidden>
      <p>${pending?'Opravdu zamítnout žádost? Zaměstnanec se nebude moci přihlásit.':'Pozastavit přístup? Zaměstnanec se odhlásí na všech zařízeních a přijde o přidělená oprávnění.'}</p>
      <div class="between"><button type="button" id="cancelDisable">Zpět</button>
       <button type="button" id="confirmDisable" class="danger">${pending?'Zamítnout žádost':'Pozastavit přístup'}</button></div>
     </div>
    </div>
   </form>`)
  const form=$('act'),field=k=>form.elements.namedItem(k)
  if($('coadmin'))$('coadmin').onclick=()=>coadmin(u,true)
  const sync=()=>{
   field('submit').disabled=!field('attendance').checked
   if(field('submit').disabled)field('submit').checked=false
  }
  field('attendance').onchange=sync
  sync()
  for(const key of keys){
   const view=field(key),manage=field('edit_'+key)
   view.onchange=()=>{if(!view.checked)manage.checked=false}
   manage.onchange=()=>{if(manage.checked)view.checked=true}
  }
  let sending=false
  const apply=async status=>{
   if(sending)return
   sending=true
   const permissions=status==='active'?[...form.querySelectorAll('input:checked')].map(input=>input.name).filter(k=>!Object.hasOwn(personal,k)):[]
   if(status==='active')for(const key of Object.keys(personal))if(!field(key).checked)permissions.push('no_'+key)
   const previous={status:u.status,permissions:u.permissions}
   try{
    await call('users',{id,status,permissions,previous})
    if(page==='ucty')await render()
    flash(status==='active'?(pending?'Účet byl schválen.':disabled?'Účet je znovu aktivní.':'Oprávnění uložena.'):pending?'Žádost byla zamítnuta.':'Přístup pozastaven.')
   }finally{sending=false}
  }
  processForm(()=>{if($('acConfirm').hidden)return apply('active')})
  const prompt=value=>{
   $('err').textContent=''
   $('acConfirm').hidden=!value
   $('acActions').hidden=value
   value?$('cancelDisable').focus():$('disable').focus()
  }
  if($('disable'))$('disable').onclick=()=>prompt(true)
  $('cancelDisable').onclick=()=>prompt(false)
  $('confirmDisable').onclick=async e=>{
   const b=e.currentTarget
   b.disabled=true
   try{await apply('disabled')}
   catch(error){if(form.isConnected)$('err').textContent=error.message;else flash(error.message)}
   finally{b.disabled=false}
  }
 }
 return {open,edit}
})()
function rights(id){accounts.edit(id)}
