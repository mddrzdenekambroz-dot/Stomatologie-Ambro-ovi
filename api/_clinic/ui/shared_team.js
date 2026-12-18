// Only the approved server projection is available on employee pages.
const sharedTeam=(()=>{
 const dates=new Intl.DateTimeFormat('cs-CZ',{day:'numeric',month:'numeric',year:'numeric'})
 const cz=iso=>dates.format(new Date(iso+'T12:00:00'))
 const days=['Ne','Po','Út','St','Čt','Pá','So']
 const range=item=>cz(item.start)+(item.start===item.end?'':' – '+cz(item.end))
 const close='<button type="button" id="teamBack">Zpět</button>'
 function rename(row,save){
  modal('Upravit obsazení',`<form id="act" class="stack" method="post">
    <div><b>${esc(row.role)}</b><p class="small">${esc(row.where)}</p></div>
    <label>Jméno a příjmení<input name="name" autocomplete="off" maxlength="64" value="${row.named?esc(row.name):''}" placeholder="Včetně případného titulu"></label>
    <p class="small">Prázdné pole vrátí původní označení pozice. Změna se projeví v plánu týmu. Účet zaměstnance a jeho oprávnění zůstanou stejné.</p>
    <div class="error" id="err" role="alert"></div>
    <div class="between">${close}<button type="submit" class="primary">Uložit jméno</button></div></form>`)
  $('teamBack').onclick=()=>$('dlg').close()
  processForm(({name})=>save({id:row.id,name:name.trim()}))
 }
 function roster(data,edit,root,save){
  root.innerHTML=`<div class="between"><h2>Aktivní zaměstnanci</h2><span class="pill">${data.current.length}</span></div>
    ${data.current.map(row=>`<div class="line"><div><b>${esc(row.name)}</b><p class="small">${esc(row.role)}</p></div></div>`).join('')||'<p class="empty">V evidenci nejsou aktivní zaměstnanci.</p>'}
    <details style="margin-top:16px"><summary>Plán obsazení pracovišť</summary>
    <div class="between"><h2>${data.six?'Obsazení od 1. 6. 2028':'Obsazení pracovišť'}</h2>
    <span class="pill">${data.six?'6 křesel':'2 křesla'}</span></div>
    ${edit?'<p class="small" style="margin:10px 0">Můžete upravit jména v plánu týmu. Přístup do portálu přiděluje správce samostatně.</p>':''}
    ${data.items.map((row,i)=>`<div class="line"><div><b>${esc(row.name)}</b><p class="small">${esc(row.role)} · ${esc(row.where)}</p></div>
      <div class="row">${row.named?'':'<span class="pill amber">Neobsazeno</span>'}
      ${edit?`<button data-team-edit="${i}" aria-label="Upravit obsazení pro ${esc(row.where)}">${ic('pencil')}${row.named?'Upravit':'Obsadit'}</button>`:''}</div></div>`).join('')}</details>`
  if(edit)for(const button of root.querySelectorAll('[data-team-edit]')){
   button.onclick=()=>rename(data.items[Number(button.dataset.teamEdit)],save)
  }
 }
 function confirmLeave(row,status,save){
  const approve=status==='approved',verb=approve?'Schválit':'Zamítnout'
  modal(verb+' dovolenou?',`<form id="act" class="stack" method="post">
    <div><b>${esc(row.name)}</b><p>${range(row)}</p><p class="small">Pracovní dny bez svátků · ${row.days}</p></div>
    ${approve&&row.overlap?'<div class="note">Ve stejném období je v týmu další žádost nebo schválená dovolená. Zkontrolujte zastupitelnost.</div>':''}
    <div class="error" id="err" role="alert"></div>
    <div class="between">${close}<button type="submit" class="${approve?'primary':'danger'}">${verb} žádost</button></div></form>`)
  $('teamBack').onclick=()=>$('dlg').close()
  processForm(()=>save({id:row.id,status}))
 }
 function leave(data,edit,root,save){
  root.innerHTML=`<div class="stack">
    ${edit?`<section><div class="between"><h2>Žádosti ke schválení</h2><span class="pill ${data.pending.length?'amber':'green'}">${data.pending.length}</span></div>
      <p class="small" style="margin:8px 0">Žádosti pocházejí z plánování dovolených ve Vedení kliniky.</p>
      ${data.pending.map((row,i)=>`<div class="line">
        <div><b>${esc(row.name)}</b><p class="small">${range(row)} · Pracovní dny bez svátků · ${row.days}</p>
        ${row.overlap?'<span class="pill amber">Překryv v týmu</span>':''}</div>
        <div class="row"><button class="danger" data-index="${i}" data-leave-decision="rejected">Zamítnout</button>
          <button class="primary" data-index="${i}" data-leave-decision="approved">Schválit</button></div></div>`).join('')||'<div class="empty">Všechny žádosti jsou vyřízené.</div>'}</section>`:''}
    <section><h2>Schválené dovolené</h2><p class="small">Pracovní dny bez svátků · ${range(data)}</p></section>
    ${data.counts.length?`<div class="tablewrap"><table><thead><tr><th>Den</th><th>Datum</th><th>Počet nepřítomných</th></tr></thead>
      <tbody>${data.counts.map(row=>`<tr><td>${days[new Date(row.date+'T12:00:00').getDay()]}</td><td>${cz(row.date)}</td><td>${row.count}</td></tr>`).join('')}</tbody></table></div>`:
      '<div class="empty">Na toto období není schválena žádná dovolená.</div>'}</div>`
  if(edit)for(const button of root.querySelectorAll('[data-leave-decision]')){
   button.onclick=()=>confirmLeave(data.pending[Number(button.dataset.index)],button.dataset.leaveDecision,save)
  }
 }
 return {draw(mod,data,edit,root,save){
  if(mod==='team')roster(data,edit,root,save)
  else if(mod==='leave')leave(data,edit,root,save)
 }}
})()
