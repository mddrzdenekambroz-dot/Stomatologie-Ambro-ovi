// Internal conversation data and drafts stay in memory only while this screen is open.
const messenger=(()=>{
  let cleanup,visit,dirty
  function stop(){
    if(cleanup)cleanup()
    cleanup=null
    visit=null
    dirty=null
  }
  async function open(site,head,requested){
    stop()
    const me=user.id
    site.innerHTML=head('Týmový chat','Pro domluvu v týmu. Nesdílejte údaje pacientů ani přístupové údaje.')+`
      <div id="chatNotice" class="note" role="status" hidden></div>
      <section id="chatPanel" aria-label="Interní komunikace">
        <aside class="msgSide">
          <div class="msgTop"><h2>Konverzace</h2>
            <button type="button" class="primary" id="chatNew" disabled>${ic('plus')}Nová</button>
          </div>
          <div class="msgLists" id="chatRooms"><p class="msgInfo">Načítám konverzace…</p></div>
        </aside>
        <div id="chatDetail" class="msgDetail"></div>
      </section>`
    const panel=$('chatPanel'),roomList=$('chatRooms'),detail=$('chatDetail'),notice=$('chatNotice')
    const people=new Map(),drafts=new Map(),pending=new Map()
    dirty=()=>drafts.size>0||pending.size>0
    const base='chat?user='+me
    const clock=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',hour:'2-digit',minute:'2-digit'})
    const date=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',day:'numeric',month:'long',year:'numeric'})
    const short=new Intl.DateTimeFormat('cs-CZ',{timeZone:'Europe/Prague',day:'numeric',month:'numeric'})
    const today=d=>date.format(d)===date.format(new Date())
    let active=true,rooms=[],thread=null,loaded=false,indexSeq=0,loading=false
    const alive=()=>active&&panel.isConnected&&user?.id===me
    const current=t=>alive()&&thread===t
    const fullName=id=>people.get(id)?.name||'Bývalý člen týmu'
    const name=r=>r.title||fullName(r.members.find(id=>id!==me))
    const initials=s=>String(s).trim().split(/\s+/).filter(w=>!w.endsWith('.')).slice(0,2).map(w=>Array.from(w)[0]).join('').toLocaleUpperCase('cs-CZ')
    let online=new Set(),typing={}
    function dot(id,label){
      if(!Number.isInteger(id)||id===me)return ''
      const description=esc(label+' je online')
      return `<span data-online-user="${id}" class="msgDot${online.has(id)?' is-online':''}" title="${description}" role="img" aria-label="${description}"></span>`
    }
    const avatar=(label,id)=>`<span class="msgAvatar${id?'':' msgGroup'}"><span aria-hidden="true">${id?esc(initials(label)):ic('users')}</span>${dot(id,label)}</span>`
    const back=`<button type="button" data-chat-back title="Konverzace" aria-label="Zpět na konverzace">${ic('arrow-left')}</button>`
    const request=(action,data)=>call('chat',{user:me,action,...data})
    const room=id=>rooms.find(r=>r.id===id)
    const membership=r=>r.members.map(id=>people.has(id)?id:-id).join(',')
    const closeError=e=>[401,403].includes(e?.status)
    function typingLabel(r){
      if(!r||!Array.isArray(typing[r.id]))return ''
      const others=r.members.filter(id=>id!==me&&people.has(id))
      const writers=others.filter(id=>typing[r.id].includes(id))
      if(!writers.length)return ''
      const first=id=>fullName(id).trim().split(/\s+/).find(s=>!s.endsWith('.'))||fullName(id)
      const names=writers.slice(0,2).map(id=>others.some(k=>k!==id&&first(k)===first(id))?fullName(id):first(id))
      if(writers.length===1)return names[0]+' píše…'
      if(writers.length===2)return names.join(' a ')+' píší…'
      return names.join(', ')+' a další píší…'
    }
    // Update presence in place, keeping the composer, selection and scroll intact.
    function showTyping(){
      const line=$('chatTyping')
      const text=thread&&thread.writable?typingLabel(room(thread.id)):''
      if(line&&line.textContent!==text)line.textContent=text
      for(const row of roomList.querySelectorAll('[data-chat-room]')){
        const label=typingLabel(room(Number(row.dataset.chatRoom)))
        const preview=row.querySelector('.msgTyping')
        if(preview.textContent===label)continue
        preview.textContent=label
        preview.hidden=!label
        row.querySelector('.msgLast').hidden=!!label
      }
    }
    function presenceChanged(status){
      if(!alive())return
      online=new Set(status.available?status.online:[])
      typing=status.available&&status.typing||{}
      for(const marker of panel.querySelectorAll('[data-online-user]')){
        marker.classList.toggle('is-online',online.has(Number(marker.dataset.onlineUser)))
      }
      showTyping()
    }
    function leave(){
      if(thread)teamPresence.input(thread.id,false)
      thread=null
      teamPresence.room(0)
    }
    function alertText(text=''){
      if(!alive())return
      notice.textContent=text
      notice.hidden=!text
    }
    function fail(e){
      if(!alive())return
      if(closeError(e)){
        stop()
        notice.hidden=false
        notice.textContent='Přístup k chatu se změnil. Otevřete portál znovu.'
      }else alertText(e.message||'Načítání se nezdařilo. Zkusím to znovu.')
    }
    function drawList(){
      const html=rooms.map(r=>{
        const last=r.last,d=last?new Date(last.at):null
        const title=name(r)
        const snippet=last?(last.author===me?'Vy: ':r.title?fullName(last.author)+': ':'')+last.text:'Zatím bez zpráv'
        return `<button type="button" class="msgRoom" data-chat-room="${r.id}" aria-current="${thread?.id===r.id}">
          ${avatar(title,r.title?null:r.members.find(id=>id!==me))}
          <span class="msgPreview"><b>${esc(title)}</b><span class="msgLast">${esc(snippet.slice(0,160))}</span><span class="msgTyping" hidden></span></span>
          <span class="msgMeta">${d?`<time datetime="${esc(last.at)}">${today(d)?clock.format(d):short.format(d)}</time>`:''}
          ${r.unread?`<b class="msgBadge" aria-label="Nepřečteno ${r.unread}">${r.unread>99?'99+':r.unread}</b>`:''}</span>
        </button>`
      }).join('')||'<p class="msgInfo">Zatím nemáte žádné konverzace. Začněte tlačítkem Nová.</p>'
      if(roomList._html===html)return
      const previous=roomList.scrollTop, focus=document.activeElement?.dataset?.chatRoom
      roomList.innerHTML=roomList._html=html
      showTyping()
      roomList.scrollTop=previous
      if(focus)roomList.querySelector('[data-chat-room="'+Number(focus)+'"]')?.focus({preventScroll:true})
    }
    function selection(id){
      requested=null
      if(location.hash.startsWith('#chat/')&&location.hash!=='#chat/'+id)history.replaceState(null,'','#chat')
    }
    function welcome(){
      if(loaded)selection(null)
      leave()
      panel.classList.remove('msgShow')
      detail.innerHTML=`<div class="msgWelcome">${ic('messages-square')}<h2>Domluva s kolegy</h2>
        <p>Vyberte konverzaci nebo napište kolegovi či skupině.</p>
        <button type="button" id="chatStart">${ic('square-pen')}Nová konverzace</button></div>`
      $('chatStart').onclick=()=>create(false)
      if(loaded)drawList()
    }
    function create(group){
      selection(null)
      leave()
      panel.classList.add('msgShow')
      drawList()
      const other=Array.from(people.values()).filter(p=>p.id!==me).sort((a,b)=>a.name.localeCompare(b.name,'cs'))
      detail.innerHTML=`<div class="msgTop">${back}<h2>Nová konverzace</h2></div>
        <form id="chatCreate" class="msgChoose">
          <div class="msgTabs"><button type="button" data-chat-direct aria-pressed="${!group}">${ic('user')}Ve dvou</button>
            <button type="button" data-chat-group aria-pressed="${group}">${ic('users')}Skupina</button></div>
          ${group?'<label>Název skupiny<input name="title" maxlength="80" autocomplete="off" placeholder="Např. Recepce" required></label>':''}
          <div><h3>${group?'Vyberte alespoň dva kolegy':'Komu chcete napsat?'}</h3>
          ${!other.length?'<p class="msgInfo">Zatím tu nejsou další aktivní kolegové.</p>':
            group&&other.length<2?'<p class="msgInfo">K vytvoření skupiny potřebujete dva další aktivní kolegy.</p>':''}</div>
          <div class="msgContacts">${other.map(p=>`<label class="msgContact">
            <input type="${group?'checkbox':'radio'}" name="members" value="${p.id}">
            ${avatar(p.name,p.id)}<span><b>${esc(p.name)}</b><small>${esc(p.role)}</small></span></label>`).join('')}</div>
          <div class="msgFoot"><div class="error" role="alert"></div>
            <button type="submit" class="primary" disabled>${group?'Vytvořit skupinu':'Otevřít konverzaci'}${ic('arrow-right')}</button></div>
        </form>`
      const form=$('chatCreate'),btn=form.querySelector('button[type=submit]')
      const members=()=>new FormData(form).getAll('members').map(Number)
      form.querySelector('[data-chat-direct]').onclick=()=>{if(group)create(false)}
      form.querySelector('[data-chat-group]').onclick=()=>{if(!group)create(true)}
      form.oninput=()=>{btn.disabled=members().length<(group?2:1)||group&&!form.elements.title.value.trim()}
      form.onsubmit=async e=>{
        e.preventDefault()
        if(btn.disabled)return
        const ids=members(),title=group?form.elements.title.value.trim():''
        for(const ctrl of form.elements)ctrl.disabled=true
        try{
          const result=await request('create',{title,members:ids})
          if(!alive()||!form.isConnected)return
          await refresh()
          if(!alive()||!form.isConnected)return
          if(room(result.id))select(result.id)
          else throw Error('Konverzaci se nepodařilo načíst. Obnovte seznam.')
        }catch(e){
          if(!alive()||!form.isConnected)return
          for(const ctrl of form.elements)ctrl.disabled=false
          form.querySelector('.error').textContent=e.message
        }
      }
    }
    function select(id){
      if(!room(id))return
      selection(id)
      alertText()
      if(thread?.id===id)return
      if(thread)teamPresence.input(thread.id,false)
      const t=thread={id,messages:[],writable:false,readBusy:false,older:false,seq:0,more:false,forceEnd:false}
      teamPresence.room(id)
      panel.classList.add('msgShow')
      drawList()
      detail.innerHTML=`<div class="msgTop">${back}<div id="chatTitle" class="msgWho"><h2>${esc(name(room(id)))}</h2></div></div>
        <div class="msgFlow">
          <div id="chatScroll" tabindex="0" aria-label="Historie konverzace">
            <button type="button" id="chatOlder" hidden>${ic('chevron-up')}Starší zprávy</button>
            <div id="chatMessages" role="log" aria-live="polite" aria-relevant="additions"><p class="msgInfo">Načítám zprávy…</p></div>
          </div>
          <button type="button" id="chatJump" hidden>Nové zprávy ${ic('arrow-down')}</button>
        </div>
        <form id="chatCompose">
          <div id="chatError" class="error" role="alert"></div>
          <div class="msgTypingLine"><div id="chatTyping" role="status" aria-live="polite" aria-atomic="true"></div></div>
          <div class="msgWrite"><textarea id="chatText" aria-label="Zpráva" placeholder="Napište zprávu…" rows="2" maxlength="2000" autocomplete="off" disabled></textarea>
          <button type="submit" id="chatSend" class="primary" disabled>${ic('send')}<span>Odeslat</span></button></div>
          <div class="msgHints"><span id="chatHint">Bez údajů pacientů</span><span id="chatCount"></span></div>
        </form>`
      t.scroller=$('chatScroll')
      t.text=$('chatText')
      t.text.oninput=()=>{
        if(!current(t))return
        if(t.text.value)drafts.set(id,{text:t.text.value})
        else drafts.delete(id)
        teamPresence.input(id,t.writable&&!!t.text.value.trim())
        controls(t)
      }
      t.text.onblur=()=>{if(current(t))teamPresence.input(id,false)}
      t.text.onkeydown=e=>{
        if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){
          e.preventDefault()
          $('chatCompose').requestSubmit()
        }
      }
      $('chatCompose').onsubmit=e=>{e.preventDefault();send(t)}
      $('chatOlder').onclick=()=>load(t,true)
      $('chatJump').onclick=()=>end(t)
      t.scroller.onscroll=()=>{if(current(t)&&nearEnd(t))mark(t)}
      controls(t)
      load(t)
    }
    function controls(t){
      if(!current(t))return
      $('chatCount').textContent=t.text.value.length+' / 2 000'
      t.text.disabled=!t.writable
      $('chatSend').disabled=!t.writable||!t.text.value.trim()||pending.has(t.id)
      $('chatSend').setAttribute('aria-label',pending.has(t.id)?'Odesílám':'Odeslat')
      $('chatHint').textContent=t.writable?'Bez údajů pacientů · Ctrl + Enter odešle zprávu':t.loaded?'Konverzace je jen pro čtení.':'Načítám…'
    }
    async function send(t){
      const id=t.id,draft=drafts.get(id)
      if(!current(t)||!t.writable||pending.has(id)||!draft?.text.trim())return
      teamPresence.input(id,false)
      if(!draft.nonce)draft.nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
      pending.set(id,draft.nonce)
      $('chatError').textContent=''
      controls(t)
      try{
        await request('send',{room:id,text:draft.text.trim(),nonce:draft.nonce})
        if(!alive())return
        if(drafts.get(id)===draft){
          drafts.delete(id)
          if(thread?.id===id)thread.text.value=''
        }
        if(thread?.id===id){
          thread.forceEnd=true
          if(document.activeElement===$('chatSend'))thread.text.focus({preventScroll:true})
        }
        await refresh()
      }catch(e){
        if(!alive())return
        if(thread?.id===id)$('chatError').textContent=e.message
        else flash('Zpráva se neodeslala. Zkontrolujte rozepsaný text v konverzaci.')
      }finally{
        pending.delete(id)
        if(alive()&&thread?.id===id)controls(thread)
      }
    }

    function nearEnd(t){
      const s=t.scroller
      return s.scrollHeight-s.clientHeight-s.scrollTop<42
    }
    function end(t){
      t.scroller.scrollTop=t.scroller.scrollHeight
      mark(t)
    }
    async function mark(t){
      if(!current(t)||document.hidden||!nearEnd(t))return
      $('chatJump').hidden=true
      const r=room(t.id),until=t.messages.at(-1)?.id
      if(!until||!r?.unread||t.readBusy||until<r.last?.id||t.readUntil>=until)return
      t.readBusy=true
      try{
        await request('read',{room:t.id,until})
        if(!current(t))return
        t.readUntil=until
        const currentRoom=room(t.id)
        if(currentRoom?.last?.id<=until){currentRoom.unread=0;drawList()}
      }catch(e){if(current(t))fail(e)}
      finally{t.readBusy=false}
    }
    function paint(t,older,first){
      const area=t.scroller,target=$('chatMessages')
      const atEnd=nearEnd(t),top=area.scrollTop,height=area.scrollHeight
      let day=''
      const html=t.messages.map(m=>{
        const d=new Date(m.at),title=date.format(d),change=day!==title
        day=title
        const self=m.author===me
        return `${change?`<div class="msgDay">${today(d)?'Dnes':title}</div>`:''}
          <div class="msgBubble${self?' msgMine':''}" data-chat-message="${m.id}">
            <div class="msgBy"><b>${room(t.id)?.title?dot(m.author,fullName(m.author)):''}${self?'Vy':esc(t.names.get(m.author)||fullName(m.author))}</b>
            <time datetime="${esc(m.at)}">${clock.format(d)}</time></div><div class="msgText" dir="auto">${esc(m.text)}</div>
          </div>`
      }).join('')
      $('chatOlder').hidden=!t.more
      target.innerHTML=html||'<p class="msgInfo">Zatím tu nejsou žádné zprávy.</p>'
      if(older)area.scrollTop=top+area.scrollHeight-height
      else if(first||atEnd||t.forceEnd){
        t.forceEnd=false
        end(t)
      }else{
        area.scrollTop=top
        $('chatJump').hidden=false
      }
    }
    async function load(t,older=false){
      if(!current(t)||t.older||older&&!t.more)return
      const seq=++t.seq,id=t.id
      const url=base+'&room='+id
      const before=older?t.messages[0]?.id:null
      t.older=older
      t.busy=true
      $('chatOlder').disabled=true
      try{
        const result=await call(url+(older?'&before='+before:''))
        if(!current(t)||seq!==t.seq)return
        const first=!t.loaded
        const last=t.messages.at(-1)?.id
        const newer=result.messages
        // Fill a gap if more than one page arrived while the tab was hidden.
        let more=result.more
        while(!older&&last&&more&&newer.length&&newer[0].id>last){
          const block=await call(url+'&before='+newer[0].id)
          if(!current(t)||seq!==t.seq)return
          if(!block.messages.length||block.messages[0].id>=newer[0].id)break
          newer.unshift(...block.messages)
          more=block.more
        }
        t.names=new Map(result.members.map(p=>[p.id,p.name]))
        t.loaded=true
        t.writable=result.writable
        // Restore a draft only once the recipient and current write access are confirmed.
        if(first&&t.writable)t.text.value=drafts.get(id)?.text||''
        if(!t.writable)teamPresence.input(id,false)
        t.members=membership(room(id))
        const members=result.members.filter(p=>p.id!==me)
        const title=room(id).title||members[0]?.name||name(room(id))
        const group=!!room(id).title
        const subtitle=group?result.members.map(p=>p.id===me?'Vy':dot(p.id,p.name)+esc(p.name)).join(', '):esc(members[0]?.role||'')
        $('chatTitle').innerHTML=`<div class="msgTitleLine"><h2>${esc(title)}</h2>${group?'':dot(members[0]?.id,title)}</div>${subtitle?`<p>${subtitle}</p>`:''}`
        showTyping()
        if(older||first)t.more=result.more
        const previous=t.messages.length
        const byId=new Map(t.messages.map(m=>[m.id,m]))
        for(const m of newer)byId.set(m.id,m)
        t.messages=Array.from(byId.values()).sort((a,b)=>a.id-b.id)
        controls(t)
        if(first||older||previous!==t.messages.length||t.forceEnd)paint(t,older,first)
        if(!older)mark(t)
      }catch(e){
        if(!current(t)||seq!==t.seq)return
        if(closeError(e)||e.status===404){welcome();refresh()}
        else fail(e)
      }finally{
        if(current(t)&&seq===t.seq){
          t.older=false
          t.busy=false
          $('chatOlder').disabled=false
        }
      }
    }
    async function refresh(){
      if(!alive())return
      const seq=++indexSeq
      loading=true
      try{
        const data=await call(base)
        if(!alive()||seq!==indexSeq)return
        if(data.me!==me){stop();return}
        alertText()
        loaded=true
        people.clear()
        for(const p of data.people)people.set(p.id,p)
        rooms=data.rooms
        // Only navigate to rooms present in this user's latest membership list.
        if(requested){
          const id=requested
          requested=null
          if(room(id)){
            select(id)
            if(thread.loaded)end(thread)
            panel.scrollIntoView({block:'nearest'})
          }else alertText('Tato konverzace není pro váš účet dostupná.')
        }
        if(thread&&!room(thread.id))welcome()
        const t=thread
        const r=t&&room(t.id)
        if(r&&t.readUntil>=r.last?.id)r.unread=0
        drawList()
        $('chatNew').disabled=false
        if(t&&!t.busy){
          if(!t.loaded||t.forceEnd||r.last?.id!==t.messages.at(-1)?.id||membership(r)!==t.members)
            await load(t)
          else mark(t)
        }
      }catch(e){
        if(alive()&&seq===indexSeq)fail(e)
      }finally{if(seq===indexSeq)loading=false}
    }
    function tick(){
      if(!alive()){if(active)stop();return}
      if(!document.hidden&&!loading&&!pending.size)refresh()
    }
    $('chatNew').onclick=()=>create(false)
    roomList.onclick=e=>{
      const btn=e.target.closest('[data-chat-room]')
      if(btn)select(Number(btn.dataset.chatRoom))
    }
    detail.onclick=e=>{if(e.target.closest('[data-chat-back]'))welcome()}
    const unwatch=teamPresence.watch('chat',presenceChanged)
    visit=id=>{
      if(!alive())return false
      requested=id
      refresh()
      return true
    }
    const timer=setInterval(tick,8000)
    document.addEventListener('visibilitychange',tick)
    window.addEventListener('clinic-notice',tick)
    window.addEventListener('pagehide',stop)
    cleanup=()=>{
      active=false
      leave()
      unwatch()
      online.clear()
      typing={}
      clearInterval(timer)
      document.removeEventListener('visibilitychange',tick)
      window.removeEventListener('clinic-notice',tick)
      window.removeEventListener('pagehide',stop)
      people.clear()
      rooms=[]
      drafts.clear()
      pending.clear()
      roomList._html=''
      panel.replaceChildren()
      panel.remove()
      notice.textContent=''
      notice.hidden=true
    }
    welcome()
    await refresh()
  }
  return {open,stop,follow:id=>visit?.(id),hasDraft:()=>!!dirty?.()}
})()
