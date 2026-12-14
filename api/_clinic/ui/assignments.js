// All task data and drafts stay in the current signed-in view.
const assignments=(()=>{
  let cleanup=null,visit=null,dirty=null
  function stop(){
    if(cleanup)cleanup()
    cleanup=null
    visit=null
    dirty=null
  }
  const statusNames={new:'Nový',rejected:'Zamítnuto',working:'Pracuje se',done:'Hotovo'}
  const statusKeys=Object.keys(statusNames)
  const dateTime=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',dateStyle:'medium',timeStyle:'short'})
  const dateOnly=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',dateStyle:'medium'})
  const dayKey=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Prague',year:'numeric',month:'2-digit',day:'2-digit'})
  const stamp=iso=>`<time datetime="${esc(iso)}">${esc(dateTime.format(new Date(iso)))}</time>`
  const nonce=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
  function badge(status){
    if(!statusKeys.includes(status))return ''
    return `<span class="as-state as-${status}">${statusNames[status]}</span>`
  }
  function due(task){
    if(!task.due)return 'Bez termínu'
    const late=!['done','rejected'].includes(task.status)&&task.due<dayKey.format(new Date())
    return `<span class="${late?'as-late':''}">${late?'Po termínu · ':'Do '}${esc(dateOnly.format(new Date(task.due+'T12:00:00Z')))}</span>`
  }
  function timeline(task){
    // Use the participants on the task itself even if an account is no longer active.
    const events=task.events.map((e,i)=>({e,i})).sort((a,b)=>Date.parse(b.e.at)-Date.parse(a.e.at)||b.i-a.i)
    return `<section class="as-timeline"><h3>Historie <span>${events.length}</span></h3>
      <ol aria-label="Historie úkolu od nejnovější změny" tabindex="0">${events.map(({e})=>{
        const author=e.author===task.creator?task.creatorName:e.author===task.assignee?task.assigneeName:'Člen týmu'
        return `<li><div class="between"><b>${esc(author)}</b>${stamp(e.at)}</div>
          ${e.status==='new'?'<span class="as-event">Zadání úkolu</span>':badge(e.status)}
          ${e.note?`<p>${esc(e.note)}</p>`:''}</li>`
      }).join('')}</ol></section>`
  }
  function open(site,head,requested){
    stop()
    const me=user.id
    site.innerHTML=head('Úkolníček','Úkoly mezi kolegy a společné poznámky k jejich řešení.')+`
      <div class="as-board">
        <div class="as-bar between">
          <div class="as-tabs" role="group" aria-label="Moje úkoly">
            <button type="button" data-as-box="in" aria-pressed="true">Přijaté <span>0</span></button>
            <button type="button" data-as-box="out" aria-pressed="false">Odeslané <span>0</span></button>
          </div>
          <div class="row"><button id="asRefresh" type="button">${ic('refresh-cw')}Obnovit</button>
            <button class="primary" type="button" id="asCreate" disabled>${ic('plus')}Nový úkol</button></div>
        </div>
        <div class="error" id="asError" role="alert"></div>
        <div class="as-workspace">
          <section class="card as-inbox" aria-label="Seznam úkolů">
            <div class="between as-filter"><b id="asCount" aria-live="polite">Načítám…</b>
              <select id="asFilter" aria-label="Filtrovat podle stavu"><option value="">Všechny stavy</option>
                ${statusKeys.map(key=>`<option value="${key}">${statusNames[key]}</option>`).join('')}</select>
            </div>
            <div class="as-list" id="asList"></div>
          </section>
          <section class="card as-detail" id="asPanel" aria-label="Detail úkolu" tabindex="-1"></section>
        </div>
        <p class="as-privacy">${ic('shield-check')}Do úkolů ani poznámek nepište údaje o pacientech.</p>
      </div>`
    const board=site.querySelector('.as-board'),panel=$('asPanel'),list=$('asList'),filter=$('asFilter')
    const refresh=$('asRefresh'),create=$('asCreate'),error=$('asError')
    const tabs=[...board.querySelectorAll('[data-as-box]')]
    const notes=new Map(),requests=new Map()
    dirty=()=>notes.size>0||requests.size>0
    let alive=true,busy=false,loading=false,generation=0,box='in',selected=null,data=null
    const current=()=>alive&&board.isConnected&&user?.id===me
    const taskById=id=>data?.tasks.find(t=>t.id===id)
    const colleagues=()=>data?.people.filter(p=>p.id!==me)||[]
    const back=`<button type="button" class="plain as-back" data-as-back>${ic('arrow-left')}Seznam úkolů</button>`
    function drawList(){
      if(!data)return
      const mine=data.tasks.filter(t=>t.assignee===me)
      const sent=data.tasks.filter(t=>t.creator===me)
      for(const tab of tabs){
        tab.setAttribute('aria-pressed',String(tab.dataset.asBox===box))
        tab.querySelector('span').textContent=tab.dataset.asBox==='in'?mine.length:sent.length
      }
      const tasks=box==='in'?mine:sent
      const visible=tasks.filter(t=>!filter.value||t.status===filter.value)
      $('asCount').textContent=filter.value?`Zobrazeno ${visible.length} z ${tasks.length}`:`Celkem ${tasks.length}`
      const markup=visible.map(t=>`<button type="button" class="as-item" data-as-task="${esc(t.id)}" aria-pressed="${selected===t.id}">
        <span class="between">${badge(t.status)}<span class="as-due">${due(t)}</span></span>
        <strong>${esc(t.title)}</strong>
        <span class="as-peer">${box==='in'?'Od '+esc(t.creatorName):'Pro '+esc(t.assigneeName)}${teamPresence.marker(box==='in'?t.creator:t.assignee)}</span>
        <span class="as-updated">${stamp(t.updated)}${notes.get(t.id)?.note?'<em>Rozepsáno</em>':''}</span></button>`).join('')
      list.innerHTML=markup||`<div class="as-empty">${ic('inbox')}<b>${filter.value?'Tomuto filtru neodpovídá žádný úkol.':box==='in'?'Zatím nemáte žádné přijaté úkoly.':'Zatím jste nikomu úkol nezadali.'}</b>
        ${filter.value?'<button class="plain" type="button" data-as-reset>Zobrazit všechny stavy</button>':''}</div>`
    }
    const noteField=(text,value='')=>`<label>${text}<textarea rows="3" name="note" maxlength="1200" autocomplete="off" placeholder="Napište poznámku pro kolegu…">${esc(value)}</textarea></label>`
    const formError='<div class="error" role="alert" data-as-error></div>'
    function drawNew(){
      const draft=notes.get('create')||{}
      const people=colleagues()
      panel.innerHTML=`${back}<h2>Nový úkol</h2>${!people.length?
        '<p>Pro zadání úkolu je potřeba další aktivní účet. Požádejte správce o schválení kolegy.</p>':
        `<form id="asCreateForm" class="stack" autocomplete="off">
          <label>Komu úkol zadáte<select name="assignee" required>
            <option value="">Vyberte kolegu</option>
            ${people.map(p=>`<option value="${esc(p.id)}" ${Number(draft.assignee)===p.id?'selected':''}>${esc(p.name)} · ${esc(p.role)}</option>`).join('')}
          </select></label>
          <label>Název úkolu<input name="title" type="text" required maxlength="140" value="${esc(draft.title)}" placeholder="Např. Doplnit materiál v ordinaci"></label>
          <label>Termín (volitelně)<input type="date" name="due" value="${esc(draft.due)}"></label>
          ${noteField('Poznámka (volitelně)',draft.note)}
          ${formError}<div class="row end"><button type="button" data-as-cancel>Zrušit</button>
          <button type="submit" class="primary">${ic('send')}Zadat úkol</button></div>
        </form>`}`
      const form=$('asCreateForm')
      if(!form)return
      form.oninput=()=>notes.set('create',Object.fromEntries(new FormData(form)))
      form.onsubmit=e=>{
        e.preventDefault()
        const values=Object.fromEntries(new FormData(form))
        const msg=form.querySelector('[data-as-error]')
        if(!values.title.trim()){msg.textContent='Doplňte název úkolu.';form.elements.title.focus();return}
        if(!colleagues().some(p=>p.id===Number(values.assignee))){msg.textContent='Vyberte aktivního kolegu.';return}
        submit(form,'create',{action:'create',title:values.title.trim(),assignee:Number(values.assignee),due:values.due,note:values.note.trim()})
      }
    }
    function detailHeader(t){
      return `<div class="between">${badge(t.status)}<span class="as-due">${due(t)}</span></div>
        <h2>${esc(t.title)}</h2>
        <div class="as-participants"><div>Zadavatel<b>${esc(t.creatorName)}${teamPresence.marker(t.creator)}</b></div><div>Řeší<b>${esc(t.assigneeName)}${teamPresence.marker(t.assignee)}</b></div></div>`
    }
    function drawTask(task){
      const canChange=task.assignee===me
      const draft=notes.get(task.id)||{note:'',status:'',version:task.version}
      const stale=draft.version!==task.version
      const full=task.events.length>=100
      panel.innerHTML=`${back}<div class="as-summary">${detailHeader(task)}</div>
        ${full?'<p class="note">Tento úkol už má 100 záznamů. Pro další práci zadejte nový úkol.</p>':
        `<form id="asUpdateForm" class="stack" autocomplete="off">
          ${stale?'<p class="note" role="status">Úkol se mezitím změnil. Před odesláním zkontrolujte historii a případně znovu zvolte stav.</p>':''}
          ${canChange?`<div><b class="as-label">Změna stavu</b>
            <div class="as-choices" role="group" aria-label="Nový stav úkolu">
            ${statusKeys.slice(1).map(s=>`<button type="button" class="as-${s}" data-as-status="${s}" aria-pressed="false" ${s===task.status?'disabled':''}>${statusNames[s]}</button>`).join('')}
            </div></div>`:'<p class="small">Stav mění kolega, který má úkol na starosti. Můžete přidat poznámku.</p>'}
          ${noteField('Poznámka',draft.note)}${formError}
          <div class="row end"><button class="primary" type="submit"></button></div>
        </form>`}
        ${timeline(task)}`
      const form=$('asUpdateForm')
      if(!form)return
      let status=canChange&&!stale&&draft.status!==task.status?draft.status:''
      const choices=[...form.querySelectorAll('[data-as-status]')],send=form.querySelector('button[type=submit]')
      function sync(){
        const note=form.elements.note.value
        choices.forEach(btn=>btn.setAttribute('aria-pressed',String(btn.dataset.asStatus===status)))
        send.textContent=status?'Potvrdit stav · '+statusNames[status]:'Přidat poznámku'
        send.disabled=!status&&!note.trim()
        if(note||status)notes.set(task.id,{note,status,version:task.version})
        else notes.delete(task.id)
      }
      choices.forEach(btn=>btn.onclick=()=>{status=status===btn.dataset.asStatus?'':btn.dataset.asStatus;sync()})
      form.elements.note.oninput=sync
      sync()
      form.onsubmit=e=>{
        e.preventDefault()
        const note=form.elements.note.value.trim()
        if(!note&&!status)return
        submit(form,task.id,{action:'update',id:task.id,version:task.version,status,note})
      }
    }
    function drawPanel(){
      board.classList.toggle('as-open',selected!==null)
      if(selected==='create')return drawNew()
      const t=taskById(selected)
      if(t)return drawTask(t)
      panel.innerHTML=`<div class="as-empty">${ic('list-checks')}<h2>${data?.tasks.length?'Vyberte úkol':'Úkoly mezi kolegy'}</h2>
        <p>${data&&!colleagues().length?'Pro zadávání úkolů potřebujete dalšího aktivního kolegu.':'V detailu uvidíte stav, termín a všechny poznámky. Nový úkol můžete zadat tlačítkem nahoře.'}</p></div>`
    }
    function choose(id){
      if(busy)return
      requested=null
      if(location.hash.startsWith('#ukolnicek/')&&location.hash!=='#ukolnicek/'+id)history.replaceState(null,'','#ukolnicek')
      selected=id
      drawList()
      drawPanel()
      if(id!==null)panel.focus({preventScroll:true})
      if(window.matchMedia('(max-width:760px)').matches)board.scrollIntoView({block:'start'})
    }
    async function refreshData(manual=false){
      if(!current()||busy||(loading&&!requested))return
      const seq=++generation
      loading=true
      refresh.disabled=true
      try{
        const result=await call('assignments?user='+encodeURIComponent(me))
        if(!current()||seq!==generation)return
        if(result.me!==me){stop();location.reload();return}
        error.textContent=''
        const prior=taskById(selected)
        const priorPeople=data?.people
        const first=!data
        const changed=first||JSON.stringify(data)!==JSON.stringify(result)
        data=result
        create.disabled=false
        if(requested){
          const task=taskById(requested)
          requested=null
          if(!task)error.textContent='Tento úkol není pro váš účet dostupný.'
          else{
            box=task.assignee===me?'in':'out'
            filter.value=''
            if(selected!==task.id){
              choose(task.id)
              return
            }
            panel.scrollIntoView({block:'nearest'})
          }
        }
        if(changed||manual){
          const next=taskById(selected)
          const focused=panel.contains(document.activeElement)?document.activeElement:null
          const name=focused?.name,caret=focused?.selectionStart
          const formNew=selected==='create'
          const redetail=first||(!formNew&&prior?.version!==next?.version)||
            (formNew&&JSON.stringify(priorPeople)!==JSON.stringify(data.people))||
            (selected===null&&changed)
          if(typeof selected==='number'&&!next){notes.delete(selected);requests.delete(selected);selected=null}
          if(!formNew&&next&&prior?.version!==next.version&&notes.has(next.id)){
            notes.get(next.id).status=''
          }
          if(changed)drawList()
          if(redetail){
            drawPanel()
            const restore=name&&panel.querySelector('form')?.elements.namedItem(name)
            if(restore){
              restore.focus({preventScroll:true})
              if(caret!=null)restore.setSelectionRange(caret,caret)
            }
          }
        }
        if(manual)flash('Přehled je aktuální.')
      }catch(e){
        if(!current()||seq!==generation)return
        if(e.status===403){stop();location.replace('/');return}
        error.textContent=e.message||'Načtení se nezdařilo. Zkuste obnovit přehled.'
        if(!data)$('asCount').textContent='Přehled není dostupný'
      }finally{
        if(current()&&seq===generation){loading=false;refresh.disabled=false}
      }
    }
    async function submit(form,key,payload){
      if(busy||!current())return
      busy=true
      generation++
      loading=false
      const msg=form.querySelector('[data-as-error]')
      msg.textContent=''
      const disabled=[...board.querySelectorAll('button:not(:disabled),input,select,textarea')]
      disabled.forEach(el=>el.disabled=true)
      // Reusing the nonce on an identical retry protects against ambiguous network failures.
      const signature=JSON.stringify(payload)
      if(requests.get(key)?.signature!==signature)requests.set(key,{signature,nonce:nonce()})
      let saved=null,conflict=false
      try{
        saved=await call('assignments',{...payload,user:me,nonce:requests.get(key).nonce})
      }catch(e){
        if(!current())return
        msg.textContent=e.message
        conflict=e.status===409
      }finally{
        if(current()){
          busy=false
          disabled.forEach(el=>el.disabled=false)
          refresh.disabled=false
        }
      }
      if(!current())return
      if(!saved){
        if(conflict)await refreshData()
        return
      }
      notes.delete(key)
      requests.delete(key)
      if(key==='create')box='out'
      filter.value=''
      selected=saved.id
      // Do not leave an already accepted form active if the following read fails.
      panel.innerHTML='<p role="status">Uloženo. Načítám aktuální údaje…</p>'
      data=null
      create.disabled=true
      list.replaceChildren()
      $('asCount').textContent='Načítám…'
      flash(key==='create'?'Úkol byl zadán.':'Změna byla uložena.')
      await refreshData()
      if(current()&&!data)panel.innerHTML=back+'<p>Uloženo. Pro zobrazení změny obnovte přehled.</p>'
    }
    tabs.forEach(tab=>tab.onclick=()=>{box=tab.dataset.asBox;filter.value='';choose(null)})
    filter.onchange=()=>choose(null)
    list.onclick=e=>{
      const row=e.target.closest('[data-as-task]')
      if(row)choose(Number(row.dataset.asTask))
      if(e.target.closest('[data-as-reset]')){filter.value='';choose(null)}
    }
    panel.onclick=e=>{
      if(e.target.closest('[data-as-cancel]')){notes.delete('create');requests.delete('create');choose(null)}
      if(e.target.closest('[data-as-back]'))choose(null)
    }
    create.onclick=()=>choose('create')
    refresh.onclick=()=>refreshData(true)
    visit=id=>{
      if(!current())return false
      requested=id
      refreshData()
      return true
    }
    const poll=()=>{if(!document.hidden)refreshData()}
    const timer=setInterval(poll,20000)
    document.addEventListener('visibilitychange',poll)
    window.addEventListener('clinic-notice',poll)
    window.addEventListener('pagehide',stop)
    cleanup=()=>{
      alive=false
      generation++
      clearInterval(timer)
      document.removeEventListener('visibilitychange',poll)
      window.removeEventListener('clinic-notice',poll)
      window.removeEventListener('pagehide',stop)
      notes.clear()
      requests.clear()
      data=null
      board.replaceChildren()
    }
    return refreshData()
  }
  return {open,stop,follow:id=>visit?.(id),hasDraft:()=>!!dirty?.()}
})()
