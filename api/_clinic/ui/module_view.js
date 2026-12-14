const workArea=(()=>{
 const flags={meeting:'Porada týmu',training:'Školení',service:'Servis vybavení',limited:'Omezený provoz',closed:'Zavřeno'}
 function notices(box,list,edit,save){
  if(!edit&&!list.length)return
  box.className='card stack'
  box.innerHTML=`<div class="between"><h2>Provozní upozornění</h2>${edit?'<button class="primary" id="addNotice">'+ic('plus')+'Přidat upozornění</button>':''}</div>
    ${list.length?'<div>'+list.map((r,i)=>`<div class="line"><b>${esc(new Date(r.date+'T12:00:00').toLocaleDateString('cs-CZ'))} · ${esc(flags[r.kind])}</b>${edit?`<button data-remove="${i}">Odebrat</button>`:''}</div>`).join('')+'</div>':''}
    <p class="small">Upozornění pro tým nemění ordinační hodiny ani objednané návštěvy.</p>`
  if(!edit)return
  const form=(title,body,label,action)=>{
   modal(title,`<form id="act" class="stack">${body}<div class="error" id="err" role="alert"></div><button type="submit" class="primary">${label}</button></form>`)
   processForm(v=>save(action(v)))
  }
  $('addNotice').onclick=()=>form('Nové upozornění',`<label>Datum<input name="date" type="date" min="2000-01-01" max="2099-12-31" required></label><label>Událost<select required name="kind">${Object.entries(flags).map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label>`,'Zveřejnit pro tým',v=>v)
  box.querySelectorAll('[data-remove]').forEach(btn=>btn.onclick=()=>form('Odebrat upozornění?',`<p>${esc(btn.previousElementSibling.textContent)}</p>`,'Odebrat',()=>({remove:list[Number(btn.dataset.remove)].id})))
 }
 async function open(key,site,head){
  const res=await call('view/'+key)
  if(page!==key)return
  const edit=res.edit
  site.innerHTML=head(modules[key][0],edit?'Zobrazení a správa':'Pouze ke čtení')+`<div class="stack" style="padding-bottom:32px"><div class="between"><span class="pill ${edit?'green':'blue'}">${edit?'Můžete upravovat':'Můžete prohlížet'}</span><button id="refreshModule">${ic('refresh-cw')}Obnovit</button></div><div id="advisory" hidden></div><div class="card" id="workModule"></div></div>`
  $('refreshModule').onclick=()=>render()
  const root=$('workModule')
  if(key==='agenda'&&(user.admin||user.permissions.includes('diar')))$('refreshModule').insertAdjacentHTML('beforebegin','<a class="btn" href="#diar">Diář HoboSoft '+ic('arrow-right')+'</a>')
  if(key==='tasks'&&(user.admin||!user.permissions.includes('no_assignments')))$('refreshModule').insertAdjacentHTML('beforebegin','<a class="btn" href="#ukolnicek">Úkolníček · zadat úkol kolegovi</a>')
  if(key==='stock'&&user.admin)$('refreshModule').insertAdjacentHTML('beforebegin','<a class="btn" href="/vedeni#sklad">Ceny a nákupy ve vedení</a>')
  if(!res.data){
   root.innerHTML=`<p>Správce zatím nepřipravil podklady.${user.admin?' <a href="/vedeni">Otevřít Vedení kliniky</a>':''}</p>`
   return
  }
  let pending=false
  async function save(action){
   if(pending||!edit||page!==key||!root.isConnected)return false
   pending=true
   try{
    await call('view/'+key,{uid:user.id,action,revision:res.revision})
    if(page===key){
     $('dlg').close()
     try{await open(key,site,head)}catch{flash('Změna je uložená. Pro aktuální údaje obnovte stránku.');return true}
    }
    flash('Změny byly uloženy.')
    return true
   }catch(e){
    if(e.status===403){location.reload();return false}
    const err=$('dlg').open&&$('err')
    if(err)err.textContent=e.message
    else flash(e.message)
    return false
   }finally{pending=false}
  }
  if(key==='agenda'&&(edit||res.notices?.length)){
   $('advisory').hidden=false
   notices($('advisory'),res.notices||[],edit,save)
  }
  const helper=['agenda','shifts'].includes(key)?sharedShifts:['leave','team'].includes(key)?sharedTeam:sharedOps
  helper.draw(key,res.data,key!=='agenda'&&edit,root,save)
 }
 return {open}
})()
