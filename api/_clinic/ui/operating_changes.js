const operatingCalendar = (()=>{
 const serviceNames = {dental:'Stomatologie',hygiene:'Dentální hygiena'}
 const kindNames = {closed:'Neordinujeme',limited:'Upravená ordinační doba',cover:'Zástup'}
 const blankRow = ()=>({date:'',service:'dental',kind:'cover',start:'',end:'',provider:'',place:'',phone:''})
 const blankDraft = ()=>({title:'',intro:'',terms:'',confirmed:false,entries:[blankRow()]})
 const options = (values,selected)=>Object.entries(values).map(([v,label])=>
  `<option value="${v}"${selected===v?' selected':''}>${esc(label)}</option>`).join('')
 const limit = 16
 async function open(site,head,uid){
  site.innerHTML=head('Zástupy a změny provozu','Rozpis zadáte jednou. Podklady zveřejňuje recepce ručně.')+
   '<section id="operatingCalendar" class="oc-stack"><p role="status">Načítám rozpisy…</p></section>'
  const el=site.querySelector('#operatingCalendar')
  let state, dirty=false
  const active=()=>el.isConnected&&location.hash==='#zastupy'
  const output=()=>el.querySelector('#ocOutput')
  function status(msg,error=false){
   const target=el.querySelector('#ocStatus')
   if(target){target.textContent=msg;target.classList.toggle('oc-error',error)}
  }
  function mark(){
   if(dirty)return
   dirty=true
   output().hidden=true
   status('Rozpis byl upraven. Pro nové podklady změny nejdřív uložte.')
  }
  function row(r,index){
   const v=k=>esc(r[k]??'')
   return `<fieldset class="oc-entry" data-entry><legend>Termín ${index+1}</legend>
    <div class="oc-grid">
     <label>Datum<input name="date" type="date" required min="2020-01-01" max="2099-12-31" value="${v('date')}"></label>
     <label>Služba<select name="service">${options(serviceNames,r.service)}</select></label>
     <label>Změna<select name="kind">${options(kindNames,r.kind)}</select></label>
    </div>
    <div class="oc-grid" data-open-fields${r.kind==='closed'?' hidden':''}>
     <label>Od<input name="start" type="time" value="${v('start')}"></label>
     <label>Do<input name="end" type="time" value="${v('end')}"></label>
     <label>Jméno ordinujícího<input name="provider" maxlength="90" value="${v('provider')}" autocomplete="off"></label>
     <label class="oc-wide">Ordinace / adresa<input name="place" maxlength="130" value="${v('place')}" autocomplete="off"></label>
     <label>Veřejný telefon ordinace<input name="phone" type="tel" maxlength="24" value="${v('phone')}" autocomplete="off"></label>
    </div>
    <button type="button" data-remove aria-label="Odebrat termín ${index+1}">Odebrat termín</button>
    </fieldset>`
  }
  function toggle(entry){
   const kind=entry.querySelector('[name=kind]').value
   const fields=entry.querySelector('[data-open-fields]')
   fields.hidden=kind==='closed'
   fields.querySelectorAll('input').forEach(input=>{
    input.disabled=kind==='closed'
    input.required=kind!=='closed'&&(['start','end'].includes(input.name)||
     kind==='cover'&&['provider','place'].includes(input.name))
   })
  }
  function renderEntries(entries){
   const list=el.querySelector('#ocEntries')
   list.innerHTML=entries.map(row).join('')
   list.querySelectorAll('[data-entry]').forEach(toggle)
   list.querySelectorAll('[data-remove]').forEach(button=>{button.disabled=entries.length<=1})
   el.querySelector('#ocAdd').disabled=entries.length>=limit
  }
  function values(){
   const form=el.querySelector('#ocForm')
   const text=name=>form.elements.namedItem(name).value
   const entries=Array.from(form.querySelectorAll('[data-entry]'),div=>
    Object.fromEntries(Array.from(div.querySelectorAll('input,select'),input=>
     [input.name,input.disabled?'':input.value])))
   return {title:text('title'),intro:text('intro'),terms:text('terms'),
           confirmed:form.elements.namedItem('confirmed').checked,entries}
  }
  function show(next){
   if(!active())return
   state=next
   dirty=false
   const d=state.drafts.find(x=>x.id===state.selected)??blankDraft()
   const id=state.selected
   el.innerHTML=`<section class="card oc-stack">
    <div class="oc-nav">
    <label>Uložené rozpisy<select id="ocDraft">
      <option value="">Nový rozpis</option>${state.drafts.map(item=>`<option value="${esc(item.id)}"${id===item.id?' selected':''}>${esc(item.title)}</option>`).join('')}
     </select></label>
     <button type="button" id="ocNew">Nový rozpis</button>
    </div>
    <p class="small">Vkládejte jen údaje určené ke zveřejnění, bez jmen pacientů a soukromých kontaktů.</p>
    <form id="ocForm" class="oc-stack">
    <label>Název oznámení<input name="title" maxlength="100" required value="${esc(d.title)}" placeholder="Např. Vánoční provoz" autocomplete="off"></label>
    <label>Úvodní sdělení<input name="intro" maxlength="320" value="${esc(d.intro)}" autocomplete="off"></label>
    <div id="ocEntries" class="oc-stack"></div>
    <button type="button" id="ocAdd">Přidat termín</button>
    <label>Podmínky ošetření a zástupu<input name="terms" maxlength="400" value="${esc(d.terms)}" placeholder="Např. pouze po telefonické domluvě" autocomplete="off"></label>
    <label class="oc-check"><input name="confirmed" type="checkbox"${d.confirmed?' checked':''}>
     Potvrzeno pro interní provoz (zobrazí se v denním přehledu; nic se nezveřejní)</label>
    <div class="oc-actions">
     <button class="primary" type="submit" id="ocSave">Uložit a vytvořit podklady</button>
     ${id?'<button type="button" id="ocDelete">Smazat rozpis</button>':''}
    </div>
    </form>
    <p id="ocStatus" role="status" aria-live="polite"></p>
    </section>
    <section id="ocOutput" class="card oc-stack"${state.preview?'':' hidden'}>
     <h2>Podklady ke kontrole</h2>
     <p class="small">Ověřte termíny, kontakty a podmínky, než podklady zveřejníte.</p>
     ${state.preview?`<label>Text pro web<textarea id="ocWeb" readonly rows="6">${esc(state.preview.web)}</textarea></label>
     <div class="oc-actions"><button type="button" data-copy="ocWeb">Kopírovat text pro web</button></div>
     <details><summary>HTML pro web</summary>
     <label class="oc-stack">HTML k vložení do redakčního systému<textarea id="ocHtml" readonly rows="5">${esc(state.preview.webHtml)}</textarea></label>
     <button type="button" data-copy="ocHtml">Kopírovat HTML</button></details>
     <label>Text pro Facebook<textarea id="ocFb" readonly rows="6">${esc(state.preview.facebook)}</textarea></label>
     <div class="oc-actions">
       <button type="button" data-copy="ocFb">Kopírovat text pro Facebook</button>
       <a class="btn" target="_blank" rel="noopener" href="/zastupy/tisk?draft=${esc(id)}&amp;revision=${state.revision}">Otevřít černobílý tisk A4</a>
     </div><p role="status" id="ocCopyStatus"></p>`:''}
    </section>`
   const form=el.querySelector('#ocForm')
   renderEntries(d.entries)
   form.addEventListener('input',mark)
   form.addEventListener('change',e=>{
    if(e.target.name==='kind')toggle(e.target.closest('[data-entry]'))
    mark()
   })
   el.querySelector('#ocAdd').onclick=()=>{
    const draft=values()
    if(draft.entries.length>=limit)return
    draft.entries.push(blankRow());renderEntries(draft.entries);mark()
    el.querySelector('[data-entry]:last-child input[name=date]').focus()
   }
   el.querySelector('#ocEntries').onclick=e=>{
    const button=e.target.closest('button[data-remove]')
    if(!button)return
    const entries=values().entries
    if(entries.length<=1)return
    const index=Array.from(form.querySelectorAll('[data-entry]')).indexOf(button.closest('[data-entry]'))
    entries.splice(index,1);renderEntries(entries);mark()
    el.querySelector('#ocAdd').focus()
   }
   const select=el.querySelector('#ocDraft')
   async function load(id){
    if(dirty&&!window.confirm('Zahodit neuložené změny?')){select.value=state.selected;return}
    try{show(await call('operating-changes?draft='+encodeURIComponent(id)))}
    catch(e){if(active()){select.value=state.selected;status(e.message,true)}}
   }
   select.onchange=()=>load(select.value)
   el.querySelector('#ocNew').onclick=()=>load('')
   async function save(action){
    if(form.dataset.saving)return
    form.dataset.saving='1'
    el.querySelector('#ocSave').disabled=true
    const button=el.querySelector('#ocDelete')
    if(button)button.disabled=true
    try{
     const updated=await call('operating-changes',{uid,revision:state.revision,action})
     show(updated)
     if(active())status(action.remove?'Rozpis byl smazán.':'Uloženo. Podklady jsou připravené ke kontrole.')
    }catch(e){if(active())status(e.message,true)}
    finally{delete form.dataset.saving;if(form.isConnected){el.querySelector('#ocSave').disabled=false;if(button)button.disabled=false}}
   }
   form.onsubmit=e=>{e.preventDefault();save({id,draft:values()})}
   const del=el.querySelector('#ocDelete')
   if(del)del.onclick=()=>{if(window.confirm('Trvale smazat tento rozpis?'))save({remove:id})}
   el.querySelectorAll('[data-copy]').forEach(btn=>{btn.onclick=async()=>{
    const field=el.querySelector('#'+btn.dataset.copy)
    const result=el.querySelector('#ocCopyStatus')
    try{await navigator.clipboard.writeText(field.value);result.textContent='Zkopírováno.'}
    catch{field.focus();field.select();result.textContent='Text je označený. Zkopírujte ho ručně.'}
   }})
  }
  try{show(await call('operating-changes'))}
  catch(e){if(active()){const error=el.querySelector('p');error.textContent=e.message;error.classList.add('oc-error')}}
 }
 return {open}
})()
