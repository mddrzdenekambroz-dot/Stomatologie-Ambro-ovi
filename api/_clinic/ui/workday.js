const workdayUI=(()=>{
 const sections={
  predavky:['Předávky','Převzít práci','inbox','incidents',ops_incidents,'Předejte kolegům, co zbývá vyřídit. Záznam uvidí autor a vybraní příjemci.'],
  nastenka:['Nástěnka','Zprávy vedení','pin','board',ops_board,'Oznámení vedení a potvrzení o přečtení.'],
  kontroly:['Kontroly ordinací','Ráno a večer','list-checks','checks',ops_checks,'Otevření a uzavření ordinací podle společných seznamů.'],
  zavady:['Závady','Hlášení a opravy','settings','incidents',ops_incidents,'Nahlaste problém odpovědnému kolegovi a sledujte průběh opravy.'],
  volno:['Dovolená','Žádosti a zástupy','calendar-off','leave_requests',ops_leave,'Vlastní žádosti, domluvené zástupy a rozhodnutí vedení.']
 }
 const badgeLabels={predavky:'K vyřízení',nastenka:'K potvrzení',kontroly:'Rozpracováno',zavady:'K řešení',volno:'Ke schválení'}
 const available=k=>user.admin||!user.permissions.includes('no_'+sections[k][3])
 const all=()=>Object.keys(sections).filter(available)
 function route(hash){
  const k=hash.slice(1)
  if(/^kontroly\/[1-6]$/.test(k))return 'kontroly'
  return Object.hasOwn(sections,k)?k:''
 }
 function dashboard(){
  const entries=all()
  if(!entries.length)return ''
  return '<section id="opHome" aria-labelledby="opTitle"><h2 class="section" id="opTitle">Provoz týmu</h2>'+
   '<div id="opDue" aria-live="polite"></div><div class="op-hub">'+entries.map(k=>{
    const [title,subtitle,icon]=sections[k]
    return `<a href="#${k}" class="op-shortcut" data-work="${k}">
     <span class="op-icon">${ic(icon)}</span>
     <span><b>${title}</b><small>${subtitle}</small></span>
     <span class="op-number" hidden></span></a>`
   }).join('')+'</div></section>'
 }
 function counts(home,summary){
  if(!home?.isConnected||!summary)return
  for(const a of home.querySelectorAll('[data-work]')){
   const k=a.dataset.work,n=summary.counts?.[k]||0,amount=a.querySelector('.op-number')
   amount.hidden=!n
   amount.textContent=String(n)
   amount.title=badgeLabels[k]+' · '+n
   amount.setAttribute('aria-label',amount.title)
  }
  const lines=[]
  if(summary.alerts?.includes('board'))lines.push(['nastenka','Na nástěnce čeká oznámení na vaše potvrzení déle než 24 hodin.'])
  if(summary.alerts?.includes('predavky'))lines.push(['predavky','Čeká na vás naléhavá předávka nebo předávka starší než 24 hodin.'])
  if(summary.alerts?.includes('zavady'))lines.push(['zavady','Zkontrolujte naléhavé nebo déle než den otevřené závady.'])
  const due=home.querySelector('#opDue')
  const key=lines.map(r=>r[0]).join(',')
  if(due.dataset.alerts===key)return
  due.dataset.alerts=key
  due.innerHTML=lines.map(([k,label])=>`<a class="op-alert" href="#${k}">${ic('bell')}<span>${label}</span>${ic('arrow-right')}</a>`).join('')
 }
 async function open(site,head,k){
  if(!available(k)){
   site.innerHTML=head('Chybí oprávnění','Přístup k této části vám může povolit správce portálu.')
   return
  }
  const account=user,hash=location.hash
  const [title,,,,module,description]=sections[k]
  const nav=all().map(t=>`<a href="#${t}" ${k===t?'aria-current="page"':''}>${ic(sections[t][2])}${sections[t][0]}</a>`).join('')
  site.innerHTML=head(title,description)+`<main class="op-page">
   <div class="op-bar"><nav aria-label="Provoz týmu">${nav}</nav>
    <button id="opReload" type="button" aria-label="Obnovit přehled" title="Obnovit přehled">${ic('refresh-cw')}</button>
   </div>
   <div class="op-problem" role="alert" hidden></div>
   <div id="opBody"><p class="op-empty" role="status">Načítám přehled…</p></div></main>`
  const root=$('opBody'),reload=$('opReload'),alert=site.querySelector('.op-problem')
  const current=()=>root.isConnected&&account===user&&location.hash===hash
  let pending=false,dirty=false
  const edited=()=>{dirty=true}
  root.addEventListener('input',edited)
  async function send(data,message){
   if(!current()||pending)return false
   pending=reload.disabled=true
   root.setAttribute('aria-busy','true')
   alert.hidden=true
   try{
    const model=data?await call('workday',{...data,screen:k,user:account.id}):
     await call('workday?screen='+k+'&user='+account.id)
    if(!current())return false
    module.draw(root,model,send,k)
    dirty=false
    if(message)flash(message)
    return true
   }catch(error){
    if(!current())return false
    if(!data||[401,403].includes(error.status))root.replaceChildren()
    const content=error.message||'Načtení se nezdařilo. Zkuste přehled obnovit.'
    alert.textContent=content
    alert.hidden=false
    if($('dlg').open){
     let problem=$('dlg').querySelector('.op-problem')
     if(!problem){problem=document.createElement('div');problem.className='op-problem';$('dlg').append(problem)}
     problem.textContent=content
     problem.scrollIntoView({block:'nearest'})
    }else if(alert.getBoundingClientRect().bottom<0)alert.scrollIntoView({block:'center'})
    return false
   }finally{
    pending=reload.disabled=false
    root.removeAttribute('aria-busy')
   }
  }
  reload.onclick=()=>{if(!dirty||confirm('Obnovit přehled a zahodit rozepsané změny?'))send()}
  await send()
 }
 return {route,dashboard,open,counts}
})()
