const ops_checks=(()=>{
 const shifts={am:'Ranní otevření',pm:'Večerní uzavření'}
 const date=day=>new Date(day+'T12:00:00Z').toLocaleDateString('cs-CZ',{timeZone:'Europe/Prague'})
 const time=at=>new Date(at*1000).toLocaleTimeString('cs-CZ',{hour:'2-digit',minute:'2-digit',timeZone:'Europe/Prague'})
 const total=r=>[...r.marks.am,...r.marks.pm]
 const progress=marks=>`${marks.filter(Boolean).length} / ${marks.length}`
 const qr=n=>'/api/room-qr?room='+n

 function panel(r,slot){
  const marks=r.marks[slot]
  const items=marks.map((mark,i)=>{
   const disabled=mark&&!mark.canUndo
   return `<label class="ck-item">
    <input type="checkbox" data-slot="${slot}" data-index="${i}" ${mark?'checked':''} ${disabled?'disabled':''}>
    <span>${esc(r.lists[slot][i])}${mark?`<small>${esc(mark.name)} · ${time(mark.at)}</small>`:''}</span>
   </label>`
  }).join('')
  return `<section class="card ck-panel"><div class="between"><h2>${shifts[slot]}</h2>
   <span class="pill ${marks.every(Boolean)?'green':''}">${progress(marks)}</span></div>
   <progress value="${marks.filter(Boolean).length}" max="${marks.length}" aria-label="${shifts[slot]}"></progress>
   ${items}</section>`
 }

 function history(m,n){
  const a=m.archive
  const options=m.history.map((h,i)=>{
   const selected=a?a.day===h.day&&a.room===h.room:h.room===n&&h.day===m.day
   return `<option value="${i}" ${selected?'selected':''}>${date(h.day)} · Ordinace ${h.room} · ${h.done}/${h.total}</option>`
  }).join('')
  return `<details class="card ck-details" ${a?'open':''}><summary>Historie kontrol</summary>
   <div class="stack">${!options?'<p class="op-meta">Po první kontrole se zde zobrazí záznamy za posledních 90 dní.</p>':
    `<form class="ck-inline" data-ck-history>
      <label>Záznamy za posledních 90 dní<select name="record">${options}</select></label>
      <button>Zobrazit průběh</button></form>`}
    ${a?`<div><h3>Ordinace ${a.room} · ${date(a.day)}</h3>
     ${a.changes.map(e=>`<div class="line"><div><b>${esc(e.title)}</b>
       <p class="op-meta">${shifts[e.slot]} · ${esc(e.name)} · ${time(e.at)}</p></div>
       <span class="pill ${e.done?'green':'amber'}">${e.done?'Splněno':'Vráceno'}</span></div>`).join('')}</div>`:''}
   </div></details>`
 }

 function settings(m,r){
  const template=m.templates[r.room-1]
  const fields=Object.entries(shifts).map(([slot,title])=>`<label>${title}
    <textarea name="${slot}" required rows="6" maxlength="1212">${esc(template[slot].join('\n'))}</textarea></label>`).join('')
  const counts=Array.from({length:6},(_,i)=>`<option ${i+1===m.rooms.length?'selected':''}>${i+1}</option>`).join('')
  return `<details class="card ck-details"><summary>Nastavení kontrol a tisk QR kódů</summary>
   <div class="stack">
    <form class="stack" data-ck-template><h3>Šablona pro ordinaci ${r.room}</h3>
     <p class="op-meta">Každá položka patří na vlastní řádek. Pro každou část dne lze zadat až 12 položek po 100 znacích. Vynechte údaje pacientů.</p>
     <div class="op-fields">${fields}</div>
     <div class="op-actions"><button class="primary">Uložit šablonu</button>
     <p class="op-meta">${r.version?'Dnešní kontrola už začala. Změny budou platit od zítřka.':'Změny se projeví i dnes.'}</p></div>
    </form>
    <form class="ck-inline" data-ck-count>
     <label>Počet ordinací na klinice<select name="count">${counts}</select></label>
     <button>Uložit počet</button>
    </form>
    <div><h3>QR kódy pro ordinace</h3>
     <p class="op-meta">Po načtení fotoaparátem se otevře kontrola dané ordinace. Přístup vyžaduje přihlášení.</p></div>
    <div class="op-actions">
     <button type="button" data-ck-print="single">Tisk pro ordinaci ${r.room}</button>
     <button type="button" data-ck-print="all">Tisk všech QR kódů</button>
    </div>
   </div></details>`
 }

 async function printCodes(button,numbers){
  if(document.querySelector('.ck-sheet'))return
  const sheet=document.createElement('section')
  sheet.className='ck-sheet'
  sheet.innerHTML=numbers.map(n=>`<div><b>Ambrož 360°</b><h2>Ordinace ${n}</h2>
     <img width="220" height="220" src="${qr(n)}" alt="QR kód ordinace ${n}">
     <p>Kontroly ordinace · Načtěte fotoaparátem</p></div>`).join('')
  button.disabled=true
  document.body.append(sheet)
  try{
   await Promise.all([...sheet.querySelectorAll('img')].map(img=>img.decode()))
   if(button.isConnected)window.print()
  }catch{flash('QR kódy se nepodařilo načíst. Obnovte stránku a zkuste to znovu.')}
  finally{sheet.remove();button.disabled=false}
 }

 function draw(root,m,save){
  const n=Number(location.hash.split('/')[1]||1)
  const r=m.rooms.find(room=>room.room===n)
  const tabs=m.rooms.map(room=>`<a class="btn" href="#kontroly/${room.room}" ${room===r?'aria-current="page"':''}>
   Ordinace ${room.room}<small>${progress(total(room))}</small></a>`).join('')
  root.innerHTML=`<section class="ck-wrap stack">
   <div class="between"><nav aria-label="Ordinace" class="ck-tabs">${tabs}</nav>
    <b class="op-meta">Dnes · ${date(m.day)}</b></div>
   ${r?`<div class="op-grid">${panel(r,'am')}${panel(r,'pm')}</div>
    <p class="op-meta">Zaškrtnutím potvrzujete splnění pod svým jménem. Opravu může udělat autor nebo správce. Změny zůstávají v historii.</p>
    ${history(m,n)}${m.admin?settings(m,r):''}`:
    '<p class="op-empty">Tato ordinace není aktivní. Vyberte některou ze seznamu výše.</p>'}
   </section>`
  if(!r)return
  const base={day:m.day,revision:m.revision}
  const submit=(selector,fn)=>{
   const form=root.querySelector(selector)
   if(form)form.onsubmit=e=>{e.preventDefault();fn(new FormData(form))}
  }
  const checks=root.querySelectorAll('[data-slot]')
  for(const input of checks)input.onchange=async()=>{
   const done=input.checked
   const enabled=[...checks].filter(el=>!el.disabled)
   enabled.forEach(el=>el.disabled=true)
   try{
    await save({...base,action:'mark',room:n,slot:input.dataset.slot,index:Number(input.dataset.index),
     version:r.version,done},done?'Splnění bylo zaznamenáno.':'Položka je znovu k vyřízení.')
   }finally{
    if(input.isConnected){input.checked=!done;enabled.forEach(el=>el.disabled=false)}
   }
  }
  submit('[data-ck-history]',data=>{
   const h=m.history[Number(data.get('record'))]
   save({action:'history',day:h.day,room:h.room},'')
  })
  submit('[data-ck-template]',data=>{
   const lines=key=>data.get(key).split(/\r?\n/).map(s=>s.trim()).filter(Boolean)
   save({...base,action:'template',room:n,am:lines('am'),pm:lines('pm')},
    r.version?'Nová šablona bude platit od zítřka.':'Šablona byla uložena.')
  })
  submit('[data-ck-count]',data=>save({...base,action:'rooms',count:Number(data.get('count'))},'Počet ordinací byl uložen.'))
  for(const button of root.querySelectorAll('[data-ck-print]')){
   button.onclick=()=>printCodes(button,button.dataset.ckPrint==='single'?[n]:m.rooms.map(room=>room.room))
  }
 }
 return {draw}
})()
