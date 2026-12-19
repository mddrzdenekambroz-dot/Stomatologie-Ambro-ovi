const dailyBoard=(()=>{
 const status={open:'K dořešení',working:'Řeší se',done:'Vyřešeno'}
 const kinds={absence:'Náhlá absence',cover:'Domluvený zástup',gap:'Nepokrytá směna / asistence',
  room:'Změna ordinace',closure:'Omezení provozu'}
 const alerts={meeting:'Porada',training:'Školení',service:'Servis',limited:'Omezený provoz',closed:'Zavřeno'}
 const services={dental:'Stomatologie',hygiene:'Dentální hygiena'}
 const changes={closed:'Zavřeno',limited:'Omezený provoz',cover:'Zástup'}
 const minutes=n=>String(Math.floor(n/60)).padStart(2,'0')+':'+String(n%60).padStart(2,'0')
 const format=d=>new Intl.DateTimeFormat('cs-CZ',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'})
  .format(new Date(d+'T00:00:00Z'))
 const short=d=>d.split('-').reverse().map(n=>Number(n)).join('. ')
 const opts=(entries,placeholder)=> (placeholder===undefined?'':'<option value="">'+esc(placeholder)+'</option>')+
  Object.entries(entries).map(([v,n])=>'<option value="'+esc(v)+'">'+esc(n)+'</option>').join('')
 const line=(title,desc,tail='')=>`<div class="between line"><div><b>${esc(title)}</b><p class="small">${esc(desc)}</p></div>${tail}</div>`
 const select=(title,name,options)=>`<label>${esc(title)}<select name="${name}">${options}</select></label>`
 const badge=(text,color='')=>`<span class="pill ${color}">${esc(text)}</span>`
 const fields=(row,m)=>select('Odpovědná pozice','assignee',opts(m.slots,'Zatím neurčeno'))+
  select('Stav','status',opts(m.states))
 async function open(site,head,account){
  const active=()=>location.hash==='#dnes'&&user===account
  const get=()=>call('today')
  site.innerHTML=head('Dnes na klinice','Načítám přehled provozu…')
  function render(m){
   if(!active())return
   if(!m.configured){
    site.innerHTML=head('Dnes na klinice','Přehled zatím není připravený. Nejprve je potřeba otevřít Vedení kliniky.')
    return
   }
   const schedule=m.schedule.map(s=>line(s.room,s.plannedPerson?'V plánu: '+s.plannedPerson:'Plánované ordinační hodiny',
    badge(s.spans.map(p=>p.map(minutes).join('–')).join(' / ')))).join('')
   const exceptions=m.exceptions.map((r,i)=>{
    const html=line(kinds[r.kind]+' · '+r.slot,
     r.assignee?'Odpovídá: '+(r.assigneeName?r.assigneeName+' · ':'')+r.assignee:'Odpovědná pozice zatím není určená',
     badge(status[r.status],r.status==='done'?'green':r.kind==='gap'?'red':'amber'))
    return html+(m.edit?`<details class="daily-edit"><summary>Upravit výjimku</summary>
     <form data-edit="${i}" class="daily-form">${fields(r,m)}
     <button type="submit">Uložit</button><button type="button" class="link" data-remove="${i}">Odstranit</button>
     </form></details>`:'')
   }).join('')
   const savedChanges=(m.changes||[]).map(r=>line(
    (services[r.service]||'Změna provozu')+' · '+(changes[r.kind]||'Potvrzená změna'),
    [r.start&&r.end?r.start+'–'+r.end:'',r.provider].filter(Boolean).join(' · ')||'Podle potvrzeného rozpisu')).join('')
   const form=m.edit?`<details class="daily-edit"><summary>Přidat provozní výjimku</summary>
      <form class="daily-form" id="dailyAdd">${select('Druh výjimky','kind',opts(m.kinds))}
      ${select('Pracoviště nebo pozice','slot',opts(m.slots))}${fields({},m)}
      <button type="submit">Přidat výjimku</button></form></details>`:''
   site.innerHTML=head('Dnes na klinice',format(m.date))+`<div class="stack daily-board">
    <section class="card"><div class="between"><h2>Obsazení ordinací</h2><a href="#agenda" class="btn">Program ordinací</a></div>
    ${m.notices.length?`<div class="row daily-notices">${m.notices.map(n=>badge(alerts[n],'amber')).join('')}</div>`:''}
    ${savedChanges}
    ${schedule||`<p class="small">${m.scheduleStatus==='closed'?esc(m.holiday||'V běžném programu je dnes zavřeno.'):'Pro dnešek není k dispozici provozní rozpis.'}</p>`}
    <p class="small daily-note">Jde o plán, ne o potvrzenou přítomnost nebo volnou kapacitu. Potvrzené změny mají přednost.</p></section>
    <section class="card"><div class="between"><h2>Absence a zástupy</h2>${Object.hasOwn(m,'absenceCount')?'<a href="#leave" class="btn">Dovolené</a>':''}</div>
    ${Object.hasOwn(m,'absenceCount')?`<p class="small daily-note">Schválené absence v evidenci dnes: <b>${esc(m.absenceCount)}</b>.</p>`:''}
    ${exceptions||'<p class="small daily-note">Žádná provozní výjimka není zapsaná. To samo nepotvrzuje obsazení směn.</p>'}
    ${form}</section>
    ${Object.hasOwn(m,'tasks')?`<section class="card"><div class="between"><h2>Úkoly k dořešení</h2><a href="#tasks" class="btn">Provozní úkoly</a></div>
     ${m.tasks.map(t=>line(t.title,t.role+' · termín '+short(t.due),
      badge(t.due<m.date?'Po termínu':'Dnes',t.due<m.date?'red':'amber'))).join('')||
      '<p class="small daily-note">Žádný otevřený provozní úkol s termínem dnes nebo dříve.</p>'}</section>`:''}
    <p class="small" role="status" id="dailyStatus"></p></div>`
   if(!m.edit)return
   const wrapper=site.querySelector('.daily-board')
   let busy=false
   const change=async(action)=>{
    if(busy||!active())return
    busy=true
    const buttons=[...wrapper.querySelectorAll('form button')]
    for(const button of buttons)button.disabled=true
    const info=wrapper.querySelector('#dailyStatus')
    try{
     const updated=await call('today',{uid:account.id,revision:m.revision,date:m.date,action})
     render(updated)
     if(active())site.querySelector('#dailyStatus').textContent='Změna byla uložena.'
    }catch(error){
     if(active()&&error.status===409){
      try{render(await get())}catch{}
      if(active())site.querySelector('#dailyStatus').textContent=error.message
     }else if(active())info.textContent=error.message
    }finally{
     busy=false
     for(const button of buttons)button.disabled=false
    }
   }
   for(const form of wrapper.querySelectorAll('form')){
    const row=m.exceptions[form.dataset.edit]
    if(row){
     const key=Object.keys(m.slots).find(k=>m.slots[k]===row.assignee)
     form.elements.assignee.value=key||''
     form.elements.status.value=row.status
    }
    form.addEventListener('submit',e=>{
     e.preventDefault()
     const values=Object.fromEntries(new FormData(form))
     if(row)values.id=row.id
     void change(values)
    })
   }
   for(const button of wrapper.querySelectorAll('[data-remove]'))button.addEventListener('click',()=>{
    if(window.confirm('Odstranit tuto provozní výjimku?'))void change({id:m.exceptions[button.dataset.remove].id,remove:true})
   })
  }
  try{render(await get())}
  catch(error){if(active())site.innerHTML=head('Dnes na klinice',error.message)}
 }
 return {open}
})()
