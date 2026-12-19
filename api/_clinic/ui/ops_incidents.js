const ops_incidents=(()=>{
 const local=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',dateStyle:'medium',timeStyle:'short'})
 const stamp=ts=>local.format(new Date(ts*1000))
 const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
 const states={open:'Čeká na převzetí',accepted:'Převzato',working:'Řeší se',done:'Vyřešeno'}
 const actions={take:'Převzato',work:'Zahájeno řešení',close:'Vyřešeno',note:'Poznámka uložena',task:'Úkol je v úkolníčku',removePhoto:'Fotka odstraněna'}
 const option=(value,label)=>'<option value="'+esc(value)+'">'+esc(label)+'</option>'

 function editor(m,issue,others){
  const deviceOptions=Object.entries(m.devices)
  const person=p=>esc(p.name)+' · '+esc(p.role)
  return '<form class="card stack oi-compose" hidden autocomplete="off">'+
   '<h2>'+(issue?'Nahlásit závadu':'Nová předávka')+'</h2>'+
   '<label>'+(issue?'Co nefunguje':'Co je potřeba zařídit')+
   '<input name="title" maxlength="120" required placeholder="'+(issue?'Například netěsní kohoutek':'Například převzít zásilku z laboratoře')+'"></label>'+
   '<div class="op-fields"><label>Pracoviště<select required name="place"><option value="">Vyberte místo</option>'+
   m.places.map(place=>option(place,place)).join('')+'</select></label>'+
   (deviceOptions.length?'<label>Přístroj (volitelně)<select name="device"><option value="">Bez vazby na přístroj</option>'+
    deviceOptions.map(([id,label])=>option(id,label)).join('')+'</select></label>':'')+
   '<label>Příjemci<select name="audience">'+(others.length?'<option value="person">Jeden kolega</option><option value="group">Oddělení · vybrat kolegy</option>':'')+
    '<option value="team">'+(others.length?'Celý tým':'Pouze já')+'</option></select></label>'+
   '<label data-oi-person>Kdo záznam převezme<select name="person"><option value="">Vyberte kolegu</option>'+
    others.map(p=>'<option value="'+p.id+'">'+person(p)+'</option>').join('')+'</select></label>'+
   '<fieldset class="op-wide oi-group"><legend>Kolegové na pracovišti</legend>'+
    others.map(p=>'<label class="row"><input type="checkbox" name="member" value="'+p.id+'">'+person(p)+'</label>').join('')+'</fieldset>'+
   '<p class="op-meta op-wide" data-oi-team></p></div>'+
   '<label>Podrobnosti (volitelně)<textarea name="body" maxlength="900" rows="3" placeholder="'+(issue?'Jak se závada projevuje?':'Co už je hotové a co zbývá?')+'"></textarea></label>'+
   '<div class="op-actions"><label>Fotografie (volitelně, do 15 MB)<input type="file" name="photo" accept="image/*"></label>'+
   '<label class="row"><input type="checkbox" name="urgent">Naléhavé</label></div>'+
   '<p class="note">Neuvádějte údaje pacientů. Na fotce nesmí být lidé, dokumentace ani obrazovky s osobními údaji.</p>'+
   '<div class="op-actions"><button type="submit" class="primary">'+ic('send')+(issue?'Uložit hlášení':'Uložit předávku')+
   '</button><button type="button" data-oi-cancel>Zrušit</button></div></form>'
 }

 function card(r,name){
  const can=a=>r.actions.includes(a), tag=r.status==='done'?'green':r.status==='working'?'blue':'amber'
  const controls=[['take','Převzít'],['work','Začít řešit'],['close','Vyřešeno']]
   .filter(([a])=>can(a)).map(([a,label],i)=>'<button data-oi-action="'+a+'" class="'+(i?'':'primary')+'">'+label+'</button>').join('')
  const task=can('task')?'<div class="op-actions">'+(r.choices.length>1?
    '<select aria-label="Komu zadat úkol" data-oi-target><option value="">Vyberte řešitele úkolu</option>'+
    r.choices.map(i=>option(i,name(i))).join('')+'</select>':'')+
    '<button data-oi-action="task">'+ic('clipboard-list')+'Zadat úkol'+(r.choices.length===1?' · '+esc(name(r.choices[0])):'')+'</button></div>':''
  const history=r.history.length?'<details><summary>Průběh a poznámky</summary>'+
    r.history.map(h=>'<div class="line"><div><div class="op-meta">'+actions[h.action]+' · '+esc(name(h.author))+' · '+stamp(h.at)+'</div>'+
     (h.note?'<p class="op-copy">'+esc(h.note)+'</p>':'')+'</div></div>').join('')+
    (r.version>11?'<p class="op-meta">Zobrazeno posledních 10 změn.</p>':'')+'</details>':''
  const message=r.history.find(h=>h.note)
  const responsible=r.worker||r.assignee
  const audience=r.targets.length===1&&responsible===r.targets[0]?'':('Pro '+r.targets.map(name).join(', '))
  const assigned=responsible?(r.worker?'Převzal/a ':'Úkol pro ')+name(responsible):''
  return '<article class="card op-list oi-item '+(r.urgent&&r.status!=='done'?'oi-urgent':'')+'" data-oi-id="'+r.id+'">'+
   '<div class="between"><b class="op-meta">'+esc(r.place)+' · '+stamp(r.created)+' · '+esc(name(r.author))+'</b>'+
    '<div class="row">'+(r.urgent?'<span class="pill red">Naléhavé</span>':'')+
    (r.late?'<span class="pill amber">Déle než 24 h</span>':'')+
    '<span class="pill '+tag+'">'+states[r.status]+'</span></div></div>'+
   '<h2>'+esc(r.title)+'</h2>'+
   (r.device?'<b>'+ic('stethoscope')+' '+esc(r.device)+'</b>':'')+
   (r.body?'<p class="op-copy">'+esc(r.body)+'</p>':'')+
   '<div class="op-meta">'+esc([audience,assigned].filter(Boolean).join(' · '))+'</div>'+
   (r.photo?'<div class="op-actions"><button data-oi-photo>Zobrazit fotku</button>'+
    (can('removePhoto')?'<button class="plain" data-oi-action="removePhoto">Odstranit fotku</button>':'')+'</div>':'')+
   (message?'<p class="op-copy oi-note"><b>'+esc(name(message.author))+'</b> · '+esc(message.note)+'</p>':'')+
   (controls||task||r.job?'<div class="op-actions">'+controls+task+(r.job?'<a class="btn" href="#ukolnicek/'+r.job+'">'+ic('clipboard-list')+'Otevřít úkol</a>':'')+'</div>':'')+
   (r.job?'<p class="op-meta">Stav úkolu a tohoto záznamu se mění samostatně.</p>':'')+
   (can('note')?'<details><summary>Přidat poznámku</summary><form class="op-list"><label>Poznámka<textarea required name="note" rows="2" maxlength="400"></textarea></label><div><button type="submit">Uložit poznámku</button></div></form></details>':'')+
   history+'</article>'
 }

 function draw(root,m,save,screen){
  const issue=screen==='zavady', others=m.people.filter(p=>p.id!==m.me)
  const names=new Map(m.people.map(p=>[p.id,p.name]))
  const name=id=>names.get(id)||'Nedostupný účet'
  const tabs=[['Otevřené',r=>r.status!=='done'],['Pro mě',r=>r.mine],['Vyřešené',r=>r.status==='done']]
  root.innerHTML='<div class="op-list oi-view"><div class="between"><div class="op-tabs" role="group" aria-label="Zobrazit záznamy">'+
   tabs.map(([label,filter],i)=>'<button data-oi-tab="'+i+'" aria-pressed="false">'+label+' · '+m.items.filter(filter).length+'</button>').join('')+
   '</div><button class="primary" data-oi-new>'+ic('plus')+(issue?'Nahlásit závadu':'Nová předávka')+'</button></div>'+
   editor(m,issue,others)+'<div class="op-list" data-oi-feed><p data-oi-empty class="op-empty"></p>'+
   m.items.map(r=>card(r,name)).join('')+'</div></div>'
  const one=selector=>root.querySelector(selector)
  const form=one('.oi-compose'),fields=form.elements,feed=one('[data-oi-feed]'),add=one('[data-oi-new]')
  const buttons=root.querySelectorAll('[data-oi-tab]'),cards=root.querySelectorAll('[data-oi-id]')
  function show(i){
   buttons.forEach((b,j)=>b.setAttribute('aria-pressed',String(i===j)))
   const matches=tabs[i][1]
   cards.forEach((el,j)=>el.hidden=!matches(m.items[j]))
   const empty=one('[data-oi-empty]')
   empty.hidden=m.items.some(matches)
   empty.textContent=[issue?'Nejsou tu žádné otevřené závady.':'Žádná předávka nezůstala otevřená.',
    'Na vaše převzetí ani řešení nic nečeká.','Zatím nic vyřešeného.'][i]
   if(i===2&&m.items.filter(matches).length===30){
    empty.hidden=false
    empty.textContent='Zobrazeno posledních 30 vyřešených záznamů.'
   }
  }
  buttons.forEach((b,i)=>b.onclick=()=>show(i))
  show(0)
  function audience(){
   const mode=fields.audience.value
   one('[data-oi-person]').hidden=mode!=='person'
   fields.person.required=mode==='person'
   one('.oi-group').hidden=mode!=='group'
   const hint=one('[data-oi-team]')
   hint.textContent=mode==='team'?(others.length?'Uvidí všichni současní příjemci. '+others.map(p=>p.name).join(', '):
    'Další kolegové zatím nejsou dostupní. Záznam uvidíte jen vy.'):mode==='group'?
    'Vyberte kolegy konkrétního oddělení. První z nich, kdo záznam převezme, bude odpovídat za řešení.':'Záznam uvidíte jen vy a vybraný kolega.'
  }
  fields.audience.onchange=audience
  const toggle=open=>{
   form.hidden=!open
   feed.hidden=add.hidden=open
   buttons.forEach(b=>b.disabled=open)
   if(open){audience();fields.title.focus()}
   else add.focus()
  }
  add.onclick=()=>toggle(true)
  one('[data-oi-cancel]').onclick=()=>{form.reset();toggle(false)}
  let last
  form.onsubmit=async e=>{
   e.preventDefault()
   const mode=fields.audience.value
   const to=mode==='team'?others.map(p=>p.id):mode==='person'?[Number(fields.person.value)]:
    Array.from(form.querySelectorAll('[name=member]:checked'),el=>+el.value)
   if(mode==='group'&&!to.length)return flash('Vyberte kolegy, kterým chcete záznam předat.')
   const payload={action:'create',title:fields.title.value,body:fields.body.value,place:fields.place.value,
    audience:mode,to,urgent:fields.urgent.checked,device:fields.device?.value||''}
   const file=fields.photo.files[0]
   const submit=form.querySelector('button[type=submit]')
   if(submit.disabled)return
   const cancel=one('[data-oi-cancel]')
   cancel.disabled=submit.disabled=true
   try{
    if(file)payload.photo=await opPhoto.read(file)
    if(!form.isConnected||form.hidden)return
    const signature=JSON.stringify(payload)
    if(last?.signature!==signature)last={signature,nonce:nonce()}
    await save({...payload,nonce:last.nonce},issue?'Závada je nahlášená.':'Předávka je uložená.')
   }catch(error){flash(error.message)}
   finally{cancel.disabled=submit.disabled=false}
  }
  cards.forEach((el,i)=>{
   const r=m.items[i],update=(action,extra={})=>save({id:r.id,version:r.version,action,...extra},actions[action]+'.')
   const note=el.querySelector('form')
   if(note)note.onsubmit=e=>{e.preventDefault();update('note',{note:note.elements.note.value})}
   const photo=el.querySelector('[data-oi-photo]')
   if(photo)photo.onclick=()=>opPhoto.show(r.id)
   el.querySelectorAll('[data-oi-action]').forEach(button=>button.onclick=()=>{
    const action=button.dataset.oiAction
    if(action==='removePhoto'&&!confirm('Opravdu chcete trvale odstranit fotografii?'))return
    if(action==='task'){
     const assignee=r.choices.length===1?r.choices[0]:Number(el.querySelector('[data-oi-target]').value)
     if(!assignee)return flash('Vyberte řešitele úkolu.')
     return update(action,{assignee})
    }
    const value=note?.elements.note.value.trim()
    return update(action,value&&action!=='removePhoto'?{note:value}:{})
   })
  })
 }
 return {draw}
})()
