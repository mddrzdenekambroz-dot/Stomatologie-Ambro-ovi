const ops_board=(()=>{
 const local=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',dateStyle:'medium',timeStyle:'short'})
 const stamp=ts=>local.format(new Date(ts*1000))

 function receipts(rows,archived){
  const n=rows.filter(r=>r.confirmed!==null).length
  const waiting=rows.filter(r=>r.confirmed===null&&r.available).length
  const count=archived?'':` · Čeká na potvrzení ${waiting}`
  return `<details class="ob-receipts"><summary>Potvrzeno ${n} z ${rows.length}${count}</summary>
   ${rows.map(r=>`<div class="line"><span>${esc(r.name)}</span><span class="op-meta">${r.confirmed!==null?
    'Potvrzeno '+stamp(r.confirmed):archived?'Nepotvrzeno':r.available?'Čeká na potvrzení':'Bez přístupu'}</span></div>`).join('')}
   </details>`
 }

 function entry(p,admin){
  return `<article class="card op-list ${p.urgent?'ob-urgent':''}">
   <div class="between"><div class="op-meta">${esc(p.author)} · ${stamp(p.published)}</div>
    <div class="row">${p.urgent?'<span class="pill red">Naléhavé</span>':''}
    ${p.pending?'<span class="pill amber">K potvrzení</span>':''}
    ${p.confirmed!==null?`<span class="pill green">Potvrzeno ${stamp(p.confirmed)}</span>`:''}</div></div>
   <h2>${esc(p.title)}</h2><p class="op-copy">${esc(p.body)}</p>
   ${p.overdue?`<div class="note">${ic('bell')} Od zveřejnění uplynulo 24 hodin. Potvrďte prosím přečtení.</div>`:''}
   ${p.pending?`<div><button class="primary" data-ob-confirm="${p.id}">${ic('check')}Přečetl/a jsem a rozumím</button></div>`:''}
   ${p.receipts?receipts(p.receipts,p.archived!==null):''}
   ${p.archived!==null?`<div class="op-meta">Přesunuto do archivu ${stamp(p.archived)}</div>`:
    admin?`<details class="ob-archive"><summary>Přesunout do archivu</summary>
     <p class="small">Oznámení zmizí z nástěnky a připomínání skončí. Správci uvidí dosavadní potvrzení v archivu.</p>
     <button data-ob-archive="${p.id}">Potvrdit archivaci</button></details>`:''}
  </article>`
 }

 function editor(total){
  return `<form hidden class="card stack ob-compose">
   <h2>Nové oznámení</h2>
   <label>Nadpis<input name="title" maxlength="120" required placeholder="Například změna ordinační doby"></label>
   <label>Text oznámení<textarea name="body" rows="4" maxlength="2000" required placeholder="Co se mění a od kdy?"></textarea></label>
   <div class="op-actions">
    <label class="row"><input type="checkbox" name="urgent">Naléhavé</label>
    <label class="row"><input type="checkbox" name="required" ${total?'':'disabled'}>Vyžádat potvrzení přečtení</label>
   </div>
   <p class="op-meta">Oznámení uvidí každý s přístupem k nástěnce. ${total?
    `Potvrzení lze vyžádat od kolegů s přístupem v okamžiku zveřejnění (nyní ${total}). Po 24 hodinách se jim na portálu připomene.`:
    'Zatím nemá kdo potvrdit přečtení.'}</p>
   <p class="note">Neuvádějte údaje pacientů. Po zveřejnění lze oznámení pouze archivovat.</p>
   <div class="op-actions"><button type="submit" class="primary">${ic('send')}Zveřejnit</button>
    <button type="button" data-ob-cancel>Zrušit</button></div>
  </form>`
 }

 function draw(root,m,save){
  const active=m.items.filter(p=>p.archived===null), pending=active.filter(p=>p.pending)
  const tabs=[['Všechna',active],['K potvrzení',pending]]
  if(m.admin)tabs.push(['Archiv',m.items.filter(p=>p.archived!==null)])
  root.innerHTML=`<div class="op-list ob-board">
   <div class="between"><div class="op-tabs" role="group" aria-label="Zobrazit oznámení">
    ${tabs.map(([title,items],i)=>`<button data-ob-tab="${i}" aria-pressed="false">${title} · ${items.length}</button>`).join('')}
   </div>${m.admin?`<button class="primary" data-ob-new>${ic('plus')}Nové oznámení</button>`:''}</div>
   ${m.admin?editor(m.audience):''}<div class="op-list" data-ob-feed></div></div>`
  const feed=root.querySelector('[data-ob-feed]'), tabsUI=root.querySelectorAll('[data-ob-tab]')
  function show(i){
   const items=tabs[i][1]
   tabsUI.forEach((b,index)=>b.setAttribute('aria-pressed',String(i===index)))
   const empty=['Na nástěnce zatím nejsou žádná oznámení.','Všechna požadovaná potvrzení máte vyřízená.','Archiv je prázdný.']
   feed.innerHTML=(i===2&&items.length===m.archiveLimit?`<p class="op-meta">Zobrazeno posledních ${m.archiveLimit} archivovaných oznámení.</p>`:'')+
     (items.map(p=>entry(p,m.admin)).join('')||`<div class="op-empty">${empty[i]}</div>`)
   feed.querySelectorAll('[data-ob-confirm]').forEach(b=>b.onclick=()=>save({action:'confirm',id:+b.dataset.obConfirm},'Přečtení potvrzeno.'))
   feed.querySelectorAll('[data-ob-archive]').forEach(b=>b.onclick=()=>save({action:'archive',id:+b.dataset.obArchive},'Oznámení je v archivu.'))
  }
  tabsUI.forEach((b,i)=>b.onclick=()=>show(i))
  show(0)
  if(!m.admin)return
  const form=root.querySelector('.ob-compose'), add=root.querySelector('[data-ob-new]')
  const toggle=open=>{
   form.hidden=!open
   add.hidden=open
   feed.hidden=open
   tabsUI.forEach(b=>b.disabled=open)
   if(open)form.elements.title.focus()
   else add.focus()
  }
  add.onclick=()=>toggle(true)
  form.querySelector('[data-ob-cancel]').onclick=()=>{form.reset();toggle(false)}
  const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
  form.onsubmit=e=>{
   e.preventDefault()
   const f=form.elements
   save({action:'publish',nonce,title:f.title.value,body:f.body.value,urgent:f.urgent.checked,
    required:f.required.checked},'Oznámení bylo zveřejněno.')
  }
 }
 return {draw}
})()
