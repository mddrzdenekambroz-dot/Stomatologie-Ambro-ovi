const ops_leave=(()=>{
 const states={
  pending:['Čeká na schválení','amber'],approved:['Schváleno','green'],
  rejected:['Zamítnuto','red'],withdrawn:['Staženo',''],cancelled:['Zrušeno vedením',''],
  changed:['Ověřte změnu s vedením','amber']
 }
 const format=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',day:'numeric',month:'numeric',year:'numeric'})
 const date=d=>format.format(new Date(d+'T12:00:00Z'))
 const stamp=at=>format.format(new Date(at*1000))
 const term=r=>date(r.start)+(r.end===r.start?'':' – '+date(r.end))
 const options=(rows,empty)=>`<option value="">${esc(empty)}</option>`+rows.map(p=>
  `<option value="${esc(p.id)}">${esc(p.name)} · ${esc(p.role)}${p.suffix?' · '+esc(p.suffix):''}</option>`).join('')
 const field=(title,key)=>`<label class="op-wide">${title} (nepovinné)
   <textarea rows="2" name="${key}" maxlength="400" placeholder="Bez zdravotních údajů a údajů pacientů"></textarea></label>`
 function review(r,m){
  const cards=options(m.roster,'Vyberte kartu')
  const hasOverlap=m.requests.some(x=>x.id!==r.id&&['pending','approved'].includes(x.status)&&x.start<=r.end&&x.end>=r.start)
  return `<form data-leave-review="${r.id}" class="stack">
   ${hasOverlap?'<p class="note">Další žádost nebo schválené volno ve stejném termínu. Ověřte obsazení pracoviště.</p>':''}
   ${field('Odpověď žadateli','reply')}
   ${m.roster.length?`<p class="op-meta">Před schválením ověřte karty zaměstnanců. Dovolená se zapíše do plánu ve Vedení kliniky.</p>
    <label>Karta žadatele · ${esc(r.name)}<select required name="card">${cards}</select></label>
    ${r.substitute?`<label>Karta zástupu · ${esc(r.substitute)}<select required name="coverCard">${cards}</select></label>`:''}`
    :'<p class="note">Vedení kliniky zatím nemá aktivní karty. Schválení zůstane pouze v žádostech a zástup se ověří jen podle nich.</p>'}
   <div class="op-actions">
    <button class="primary" type="submit" value="approved">Schválit dovolenou</button>
    <button class="danger" type="submit" formnovalidate value="rejected">Zamítnout</button>
   </div>
  </form>`
 }
 function request(r,m){
  const [label,color]=states[r.status]
  return `<article class="card op-list">
   <div class="between"><b>${esc(r.name)}${r.mine&&m.admin?' · moje žádost':''}</b><span class="pill ${color}">${label}</span></div>
   <div><h3>${term(r)}</h3><p class="op-meta">Pracovní dny · ${r.days} &nbsp;·&nbsp; Podáno ${stamp(r.created)}</p></div>
   ${r.substitute?`<p>${r.status==='approved'?'Zástup':'Navržený zástup'} · ${esc(r.substitute)}</p>`:'<p class="op-meta">Bez navrženého zástupu</p>'}
   ${r.note?`<p class="op-copy">${esc(r.note)}</p>`:''}
   ${r.decided?`<div><div class="op-meta">${esc(r.reviewer_name)} · ${stamp(r.decided)}</div>
    ${r.reply?`<p class="op-copy">${esc(r.reply)}</p>`:''}</div>`:''}
   ${r.status==='approved'?`<p class="op-meta">${r.linked?'Zapsáno také ve Vedení kliniky.':'Schváleno pouze v žádostech, bez zápisu do plánu vedení.'}</p>`:''}
   ${r.status==='pending'?(r.mine?`<div class="op-actions"><button type="button" class="danger" data-withdraw="${r.id}">Stáhnout žádost</button></div>`:review(r,m)):''}
  </article>`
 }
 function draw(root,m,save){
  const pending=m.requests.filter(r=>!r.mine&&r.status==='pending')
  const mine=m.requests.filter(r=>r.mine)
  const history=m.requests.filter(r=>!r.mine&&r.status!=='pending')
  root.innerHTML=`<div class="op-grid">
   <div class="stack">
    <form class="card stack" data-leave-request>
     <h2>Požádat o dovolenou</h2>
     ${m.admin&&!m.otherAdmin?'<p class="note">Vaši žádost může vyřídit jen druhý správce. Zatím žádný další správce není aktivní.</p>':''}
     <div class="op-fields">
      <label>Od<input type="date" name="start" min="${m.today}" required></label>
      <label>Do včetně<input type="date" name="end" min="${m.today}" required></label>
      <label class="op-wide">Navržený zástup (nepovinné)<select name="cover">${options(m.options,'Bez návrhu')}</select></label>
      ${field('Poznámka pro vedení','note')}
     </div>
     <p class="op-meta">Orientační počet dní počítáme od pondělí do pátku bez českých svátků. Zástup si s kolegou předem domluvte.</p>
     <div class="op-actions"><button type="submit" class="primary">Odeslat žádost</button></div>
    </form>
    ${m.covers.length?`<section class="card stack"><h2>Koho zastupuji</h2>
     ${m.covers.map(r=>`<div><b>${esc(r.name)}</b><p>${term(r)}</p></div>`).join('')}</section>`:''}
    ${m.admin?`<section class="stack"><h2>Moje žádosti</h2>${mine.map(r=>request(r,m)).join('')||'<div class="op-empty">Zatím nemáte vlastní žádost.</div>'}</section>`:''}
   </div>
   <div class="stack">
    ${m.admin?`<div class="between"><h2>Ke schválení</h2><span class="pill">${pending.length}</span></div>
     ${pending.map(r=>request(r,m)).join('')||'<div class="op-empty">Žádná žádost nečeká na vaše rozhodnutí.</div>'}
     ${history.length?`<details class="card"><summary>Vyřízené žádosti týmu · ${history.length}</summary><div class="op-list">${history.map(r=>request(r,m)).join('')}</div></details>`:''}
     <a class="btn" href="#leave">Přehled dovolených ve vedení ${ic('arrow-right')}</a>`
     :`<h2>Moje žádosti</h2>${mine.map(r=>request(r,m)).join('')||'<div class="op-empty">Zatím nemáte žádost. Po odeslání zde uvidíte rozhodnutí vedení.</div>'}`}
   </div>
  </div>`
  const form=root.querySelector('[data-leave-request]')
  const {start,end}=form.elements
  start.onchange=()=>{
   end.min=start.value||m.today
   if(start.value&&end.value<start.value)end.value=start.value
  }
  form.onsubmit=e=>{
   e.preventDefault()
   const data=Object.fromEntries(new FormData(form))
   data.cover=Number(data.cover)||null
   save({...data,action:'submit'},'Žádost čeká na schválení.')
  }
  for(const button of root.querySelectorAll('[data-withdraw]'))button.onclick=()=>{
   const id=Number(button.dataset.withdraw)
   if(confirm('Stáhnout žádost o dovolenou na '+term(mine.find(r=>r.id===id))+'?'))
    save({action:'withdrawn',id},'Žádost byla stažena.')
  }
  for(const review of root.querySelectorAll('[data-leave-review]'))review.onsubmit=e=>{
   e.preventDefault()
   if(!e.submitter)return
   const action=e.submitter.value
   const data={action,id:Number(review.dataset.leaveReview),reply:review.elements.reply.value}
   if(action==='approved'){
    data.revision=m.revision
    data.card=review.elements.card?.value||null
    data.coverCard=review.elements.coverCard?.value||null
   }
   save(data,action==='approved'?'Dovolená byla schválena.':'Žádost byla zamítnuta.')
  }
 }
 return {draw}
})()
