// The browser add-on only returns times and anonymous column positions.
const clinicDiary=(()=>{
 const extension='ockelebhegpkkdfapjiliefdgckdabnd'
 const zone='Europe/Prague'
 const today=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:zone}).format(new Date())
 const dayLabel=(day,options)=>new Date(day+'T12:00:00Z').toLocaleDateString('cs-CZ',{timeZone:zone,...options})
 const stamp=t=>new Date(t*1000).toLocaleString('cs-CZ',{timeZone:zone,day:'numeric',month:'numeric',hour:'2-digit',minute:'2-digit'})
 const time=m=>String(Math.floor(m/60)).padStart(2,'0')+':'+String(m%60).padStart(2,'0')
 const period=g=>dayLabel(g.days[0],{day:'numeric',month:'numeric'})+(g.days.length>1?' – '+dayLabel(g.days.at(-1),{day:'numeric',month:'numeric'}):'')
 const scope=g=>JSON.stringify([g.days,g.columns,g.start,g.end,g.step])
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
 let dispose
 function stop(){dispose?.();dispose=null}
 async function fromExtension(move=null){
  let res
  try{
   res=await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error()),12000)
    chrome.runtime.sendMessage(extension,move?{action:'prepare',move}:{action:'read'},response=>{
     clearTimeout(timer)
     if(chrome.runtime.lastError||!response)return reject(Error())
     resolve(response)
    })
   })
  }catch{
   throw Error('Nelze se spojit s doplňkem. Zkontrolujte instalaci na tomto počítači, obnovte portál a spárujte otevřený diář.')
  }
  if(!res?.ok)throw Error(res?.error||'Diář se nepodařilo načíst.')
  if(move){
   if(res.prepared!==true)throw Error('Změnu se nepodařilo připravit.')
   return
  }
  const g=res.grid
  if(!g||!Array.isArray(g.days)||!g.days.length||g.days.length>14||
    !g.days.every(d=>typeof d==='string'&&/^\d{4}-\d\d-\d\d$/.test(d))||
    ![g.columns,g.start,g.end,g.step].every(Number.isInteger)||g.columns<1||g.columns>12||
    !Array.isArray(g.slots)||g.slots.length>2000||!g.slots.every(row=>Array.isArray(row)&&row.length===4&&row.every(Number.isInteger)))throw Error('Nerozpoznaný formát diáře. Přenos se nespustil.')
  return {days:g.days,columns:g.columns,start:g.start,end:g.end,step:g.step,slots:g.slots}
 }
 async function stableRead(){
  const first=await fromExtension()
  await new Promise(resolve=>setTimeout(resolve,1500))
  const second=await fromExtension()
  if(!same(first,second))throw Error('Během načítání se diář změnil. Počkejte na dokončení změn a načtěte náhled znovu.')
  return second
 }
 function planner(host,g,selected,choose){
  const day=g.days.includes(selected)?selected:g.days.includes(today())?today():g.days[0]
  const index=g.days.indexOf(day)
  const rows=g.slots.filter(r=>r[0]===index)
  const width=g.end-g.start
  const days=g.days.map((d,i)=>`<button type="button" class="hdDay" data-day="${i}" aria-pressed="${d===day}">
     <span>${d===today()?'Dnes':dayLabel(d,{weekday:'short'})}</span>
     <b>${dayLabel(d,{day:'numeric',month:'numeric'})}</b></button>`).join('')
  const columns=Array.from({length:g.columns},(_,i)=>{
   const blocks=rows.filter(s=>s[1]===i+1)
   const timeline=blocks.map(([,col,s,e])=>`<i style="left:${(s-g.start)*100/width}%;width:${(e-s)*100/width}%"></i>`).join('')
   const list=blocks.map(([,col,s,e])=>`<span>${time(s)}–${time(e)}</span>`).join('')
   return `<section class="hdColumn">
     <div class="between"><b>Sloupec ${i+1}</b><span class="small muted">${time(g.start)} – ${time(g.end)}</span></div>
     <div class="hdTrack" aria-hidden="true">${timeline}</div>
     <div class="hdBlocks">${list||'<p class="small">Žádné načtené bloky</p>'}</div>
    </section>`
  }).join('')
  host.innerHTML=`<div class="hdDays" aria-label="Přenesené dny">${days}</div>
    <div class="between"><h3>${dayLabel(day,{dateStyle:'full'})}</h3><span class="pill">Obsazené bloky · ${rows.length}</span></div>
    <div class="hdColumns">${columns}</div>
    <p class="small">Sloupce odpovídají pořadí v diáři při přenosu. Chybějící blok neznamená volný termín. Před objednáním ověřte dostupnost v HoboSoftu.</p>`
  host.querySelectorAll('[data-day]').forEach(btn=>btn.onclick=()=>{
   const date=g.days[Number(btn.dataset.day)]
   choose(date)
   planner(host,g,date,choose)
   host.querySelector('[aria-pressed=true]')?.focus({preventScroll:true})
  })
  const chosen=host.querySelector('[aria-pressed=true]')
  chosen.parentElement.scrollLeft=Math.max(0,chosen.offsetLeft-chosen.parentElement.clientWidth/2+chosen.offsetWidth/2)
 }
 async function open(site,head){
  stop()
  const uid=user.id
  let alive=true,auto=false,loading=false,preview=null,selected='',current=null,failed=0
  let syncTimer,updateTimer,pendingMove
  dispose=()=>{alive=false;auto=false;clearInterval(syncTimer);clearInterval(updateTimer)}
  const here=()=>alive&&page==='diar'&&uid===user?.id
  const data=await call('diar')
  if(!here())return
  if(data.uid!==uid)return location.reload()
  const edit=data.edit
  site.innerHTML=head('Diář HoboSoft','Přehled obsazenosti ordinací')+`<div id="hd" class="stack">
   <div class="card hdLaunch">
    <div class="hdLead"><span class="hdMark">${ic('calendar-days')}</span>
     <div><h2>On-line diář</h2><p>Objednávky se otevřou v nové kartě. Přihlaste se u HoboSoftu a na sdíleném počítači se tam také odhlaste.</p></div>
    </div>
    <a class="btn primary" id="hdLaunch" href="https://hobosoftonline.cz/diar" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">Otevřít HoboSoft ${ic('arrow-up-right')}</a>
   </div>
   <div class="card stack">
    <div class="between"><div><h2>Obsazenost</h2><p class="small" id="hdStamp"></p></div>
     <button id="hdRefresh">${ic('refresh-cw')}Obnovit přehled</button></div>
    <div id="hdGrid" class="stack"></div>
    ${edit?`<div class="row"><button id="hdMove" hidden>Připravit přesun termínu ${ic('arrow-right')}</button>
     <p id="hdMoveStatus" class="small" role="status"></p></div>`:''}
    <div id="hdReadError" class="error" role="alert"></div>
   </div>
   ${edit?`<section class="card stack" id="hdLink">
    <div class="between"><h2>Přenos z recepce</h2><span id="hdBadge" class="pill">Vypnuto</span></div>
    <p>Portál načte dny, pořadí sloupců a obsazené časy bez údajů o pacientech. Při zapnutém přenosu můžete připravit přesun. Uložení potvrdíte přímo v HoboSoftu.</p>
    <details id="hdHelp" ${data.grid?'':'open'}><summary>Nastavení ve Windows</summary>
     <ol>
      <li><a href="/diar/prenos.zip" download="Ambroz-prenos-terminu.zip">Stáhněte doplněk pro Chrome nebo Edge</a> a rozbalte ZIP do vlastní složky.</li>
      <li>Na stránce <b>chrome://extensions</b> nebo <b>edge://extensions</b> zapněte režim pro vývojáře. Zvolte <b>Načíst rozbalené</b> a vyberte složku se souborem manifest.json.</li>
      <li>Ve stejném profilu prohlížeče otevřete HoboSoft, přihlaste se a zobrazte mřížku s hodinami. V nabídce rozšíření klikněte na <b>Ambrož – propojení diáře</b> nebo stiskněte <b>Alt + Shift + D</b>. Značka ON znamená spárování karty.</li>
      <li>Vraťte se sem, načtěte náhled a porovnejte časy. Spuštěním nahradíte dosavadní přehled pro oprávněné kolegy. Nechte obě karty otevřené a přihlášené.</li>
     </ol>
    </details>
    <div class="row"><button id="hdPreview" class="primary">Načíst náhled</button><button id="hdStop" hidden>Zastavit přenos</button>${user.admin?'<button class="danger" id="hdClear" hidden>Smazat přehled</button>':''}</div>
    <p id="hdSync" role="status" class="small"></p>
    <div id="hdPreviewArea" hidden>
     <h3>Náhled před přenosem</h3><p id="hdCount"></p>
     <div id="hdSample" class="stack"></div>
     <div class="row"><button class="primary" id="hdStart">Spustit přenos</button><button id="hdCancel">Zrušit</button></div>
    </div>
    <p class="small">Kontrola probíhá přibližně každou minutu. Přenos skončí po opuštění této stránky, odhlášení nebo změně zobrazeného období. Při ukončení směny odpojte kartu opětovným kliknutím na doplněk.</p>
   </section>`:''}
   </div>`
  function report(msg,error=false){
   if(!here()||!edit)return
   $('hdSync').textContent=msg
   $('hdSync').classList.toggle('error',error)
  }
  function controls(){
   if(!here()||!edit)return
   $('hdBadge').textContent=auto?'Zapnuto na tomto počítači':preview?'Náhled':'Zde vypnuto'
   $('hdBadge').className='pill'+(auto?' green':'')
   $('hdPreview').hidden=auto||!!preview
   $('hdStop').hidden=!auto
   $('hdMove').hidden=!auto||!current?.grid?.slots.length
   $('hdMove').disabled=loading
   $('hdPreviewArea').hidden=!preview
   if($('hdClear'))$('hdClear').hidden=auto||!!preview||!current?.grid
   for(const id of ['hdPreview','hdStart','hdClear','hdCancel','hdRefresh','hdStop'])if($(id))$(id).disabled=loading
  }
  function show(data){
   if(!here())return
   if(data.uid!==uid||data.edit!==edit)return location.reload()
   current=data
   const grid=data.grid
   $('hdStamp').textContent=grid?'Poslední přenos '+stamp(data.updated)+' · pražský čas':'Zatím bez přenosu'
   $('hdStamp').className='small'+(grid&&Date.now()/1000-data.updated>900?' hdOld':'')
   if(grid){
    if(Date.now()/1000-data.updated>900)$('hdStamp').textContent+=' · starší přehled'
    planner($('hdGrid'),grid,selected,d=>selected=d)
   }else $('hdGrid').innerHTML=`<div class="hdEmpty">${ic('calendar-clock')}<div><b>Termíny zatím nejsou přenesené</b><p>${edit?'Spusťte přenos na počítači recepce.':'Přenos může spustit pověřený kolega na recepci.'} Diář můžete otevřít tlačítkem výše.</p></div></div>`
   controls()
  }
  async function save(grid){
   if(!here())return
   const result=await call('diar',{uid,revision:current.revision,grid})
   if(here())show(result)
  }
  function halt(msg,err=false){
   auto=false;preview=null;failed=0
   pendingMove=null
   if(here()&&edit)$('hdMoveStatus').textContent=''
   clearInterval(syncTimer);controls();report(msg,err)
  }
  async function refresh(){
   if(!here()||loading||$('dlg').open)return
   loading=true;controls()
   try{
    const next=await call('diar')
    if(!here())return
    if(next.revision!==current.revision&&(auto||preview))halt('Přehled změnil jiný uživatel. Pro nový přenos zkontrolujte náhled.',true)
    show(next)
    $('hdReadError').textContent=''
   }catch(e){if(here()){
    if(e.status===403)return location.reload()
    $('hdReadError').textContent='Přehled se nepodařilo obnovit. Zobrazené časy mohou být zastaralé.'
   }}finally{loading=false;controls()}
  }
  show(data)
  $('hdRefresh').onclick=refresh
  updateTimer=setInterval(()=>{if(!document.hidden&&!auto&&!preview)refresh()},60000)
  if(!edit)return
  async function act(fn){
   if(loading||!here())return
   loading=true;controls()
   try{await fn()}
   catch(e){
    if(!here())return
    if(e.status===403)return location.reload()
    if(auto&&e.status!==409&&e.status!==400&&++failed<3)report('Kontrola se nezdařila. Za minutu ji zopakuji. '+e.message,true)
    else halt(e.message,true)
   }finally{loading=false;controls()}
  }
  $('hdPreview').onclick=()=>act(async()=>{
   report('Ověřuji zobrazené časy…')
   const grid=await stableRead()
   if(!here())return
   preview=grid
   $('hdCount').textContent=period(grid)+' · sloupců za den '+grid.columns+' · bloků celkem '+grid.slots.length
   planner($('hdSample'),grid,'',()=>{})
   report('Zkontrolujte dny a časy vůči otevřenému diáři. Náhled dosud nikdo jiný nevidí.')
  })
  $('hdCancel').onclick=()=>halt('Náhled byl zrušen.')
  const checked=()=>report('Poslední kontrola zobrazené mřížky v '+new Date().toLocaleTimeString('cs-CZ',{timeZone:zone})+'. Vychází z obsahu otevřené karty HoboSoft.')
  // Only an operator present at the paired computer can prepare an edit.
  // This form never receives a patient name or a booking identifier.
  $('hdMove').onclick=()=>{
   if(!auto||loading||!here())return
   const g=current.grid,rev=current.revision
   const date=d=>dayLabel(d,{weekday:'short',day:'numeric',month:'numeric'})
   const list=g.slots.map(([d,c,s,e],i)=>({d,c,s,e,i})).filter(o=>g.days[o.d]>=today()&&o.e<1440)
   if(!list.length){$('hdMoveStatus').textContent='Pro zobrazené období není dostupný termín k přesunu.';return}
   const defaultDay=selected||today()
   const chosen=list.find(r=>g.days[r.d]===defaultDay)||list[0]
   modal('Připravit přesun termínu',`<form class="stack" id="hdMoveForm">
    <label>Původní termín<select id="hdOrigin">${list.map(o=>`<option value="${o.i}" ${o===chosen?'selected':''}>${date(g.days[o.d])} · ${time(o.s)}–${time(o.e)} · sloupec ${o.c}</option>`).join('')}</select></label>
    <div class="fields">
     <label>Nový den<select id="hdDay">${g.days.map((d,i)=>d>=today()?`<option value="${i}">${date(d)}</option>`:'').join('')}</select></label>
     <label>Nový začátek<input type="time" required step="${g.step*60}" id="hdTime"></label>
    </div>
    <p class="small" id="hdRange"></p>
    <p class="note">Ve spárované kartě HoboSoftu nejprve otevřete úpravu původního termínu. Zkontrolujte pacienta a ordinaci. Vraťte se sem a odešlete návrh. Potvrzení i uložení proběhne v HoboSoftu.</p>
    <div class="error" role="alert" id="hdMoveError"></div>
    <button class="primary" type="submit">Předat návrh do HoboSoftu ${ic('arrow-up-right')}</button></form>`)
   const form=$('hdMoveForm'),error=$('hdMoveError'),when=$('hdTime'),origin=$('hdOrigin'),day=$('hdDay')
   const minutes=()=>{const [h,m]=when.value.split(':').map(Number);return h*60+m}
   const range=()=>{
    error.textContent=''
    const [,c,s,e]=g.slots[origin.value],next=minutes()
    $('hdRange').textContent=`Sloupec ${c} · délka ${e-s} min${Number.isInteger(next)?' · nový konec '+time(next+e-s):''}. Volno ověřte v HoboSoftu.`
   }
   origin.onchange=()=>{
    const [d,,s]=g.slots[origin.value]
    day.value=String(d);when.value=time(s);range()
   }
   when.oninput=range;day.onchange=range;origin.onchange()
   form.onsubmit=async ev=>{
    ev.preventDefault()
    const btn=form.querySelector('button')
    if(btn.disabled||!here()||!auto)return
    const [d,column,start,end]=g.slots[origin.value],idx=Number(day.value),nextStart=minutes(),nextEnd=nextStart+end-start
    const reject=msg=>{error.textContent=msg}
    if(d===idx&&start===nextStart)return reject('Vyberte nový den nebo čas.')
    if(!Number.isInteger(nextStart)||nextStart%g.step||nextStart<g.start||nextEnd>g.end||nextEnd>=1440)return reject('Zvolte čas v rozsahu a kroku zobrazené mřížky.')
    if(nextStart<780&&nextEnd>720)return reject('Od 12:00 do 13:00 je polední přestávka.')
    if(g.days[idx]===today()&&time(nextStart)<=new Intl.DateTimeFormat('cs-CZ',{timeZone:zone,hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date()))return reject('Zvolte budoucí čas.')
    if(g.slots.some(([n,c,s,e],i)=>i!==Number(origin.value)&&n===idx&&c===column&&s<nextEnd&&e>nextStart))return reject('V tomto sloupci už je jiný blok. Zvolte jiný čas.')
    btn.disabled=true;error.textContent=''
    const move={day:g.days[d],column,start,end,nextDay:g.days[idx],nextStart,nextEnd}
    try{
     const latest=await call('diar')
     if(!here()||!form.isConnected||!$('dlg').open||!auto)return
     if(!latest.edit||latest.uid!==uid||latest.revision!==rev||current.revision!==rev)return reject('Přehled nebo oprávnění se změnily. Obnovte stránku.')
     await fromExtension(move)
     if(!here())return
     if(form.isConnected)$('dlg').close()
     pendingMove=move
     $('hdMoveStatus').textContent='Návrh předán. V HoboSoftu zkontrolujte pacienta, potvrďte předvyplnění a po kontrole termín uložte.'
    }catch(e){reject(e.message)}finally{btn.disabled=false}
   }
  }
  async function sync(){
   if($('dlg').open)return
   const next=await stableRead()
   if(!here()||!auto)return
   if(scope(next)!==scope(current.grid))return halt('Změnil se rozsah dní, hodin nebo sloupců. Před dalším přenosem zkontrolujte nový náhled.',true)
   if(!next.slots.length&&current.grid.slots.length)return halt('Mřížka je nyní prázdná. Přenos prázdného přehledu potvrďte novým náhledem.',true)
   if(!same(next,current.grid)||Date.now()/1000-current.updated>=600)await save(next)
   else{
    const nextState=await call('diar')
    if(!here())return
    if(nextState.revision!==current.revision){
     show(nextState)
     return halt('Přehled se změnil na jiném zařízení. Spusťte nový náhled.',true)
    }
   }
   failed=0
   if(pendingMove&&here()){
    const m=pendingMove,has=(day,s,e)=>next.slots.some(([d,c,a,b])=>day===next.days[d]&&m.column===c&&s===a&&e===b)
    if(!has(m.day,m.start,m.end)&&has(m.nextDay,m.nextStart,m.nextEnd)){
     $('hdMoveStatus').textContent='Mřížka už odpovídá novému času. Správného pacienta ověřte v HoboSoftu.'
     pendingMove=null
    }
   }
   checked()
  }
  $('hdStart').onclick=()=>act(async()=>{
   report('Ověřuji náhled před přenosem…')
   const verified=await stableRead()
   if(!here())return
   if(!same(preview,verified))return halt('Diář se změnil. Načtěte nový náhled.',true)
   await save(verified)
   if(!here())return
   auto=true;preview=null;failed=0
   $('hdHelp').open=false
   checked()
   syncTimer=setInterval(()=>act(sync),60000)
  })
  $('hdStop').onclick=()=>halt('Přenos na tomto počítači skončil. Poslední přehled zůstává k dispozici.')
  if(user.admin)$('hdClear').onclick=()=>act(async()=>{
   if(!confirm('Smazat sdílený přehled obsazenosti z portálu? Objednávky v HoboSoftu zůstanou beze změny.'))return
   await save(null)
   report('Přehled byl smazán.')
  })
 }
 return {open,stop}
})()
