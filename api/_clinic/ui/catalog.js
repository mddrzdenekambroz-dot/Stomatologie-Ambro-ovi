// The supplier directory is read-only and separate from the clinic inventory.
function showCatalog(term='',material=null,scanCode=''){
 const vendors=['medplus','top','dv']
 modal('Katalog dodavatelů',`<section class="catalog stockPanel">
  <form id="catalogFilter" role="search">
   <div class="catalogQuery">
    <input id="catalogTerm" type="search" aria-label="Název výrobku nebo kód dodavatele" maxlength="256" placeholder="Název, značka nebo kód" value="${esc(term.slice(0,256))}" autocomplete="off" enterkeyhint="search">
    <button class="btn primary" type="submit">${ic('search')} Hledat</button>
   </div>
   <div class="catalogQuery">
    <select id="catalogShop" aria-label="Dodavatel"><option value="">Všichni dodavatelé</option>${vendors.map(v=>opt(v,shops[v].title,'')).join('')}</select>
    <select id="catalogLabels" aria-label="Názvy produktů"><option value="">Všechny odkazy</option><option value="yes">S názvem</option><option value="no">Bez názvu</option></select>
   </div>
  </form>
  ${scanCode?`<div class="small">Načtený EAN · ${esc(scanCode)}</div>`:''}
  <div class="between catalogCount"><strong id="catalogCount" role="status"></strong>
   <button id="catalogReset" class="link">Zrušit filtry</button></div>
  <div class="small muted catalogHelp"><span id="catalogDate"></span> U některých variant chybí název. Ceny a dostupnost ověřte v obchodě. Edenta zde není zahrnuta.
   <a id="catalogEdenta" target="_blank" rel="noopener noreferrer">Hledat u Edenty ${ic('external-link')}</a>
  </div>
  <div id="catalogList"></div>
  <nav class="between" id="catalogNav" aria-label="Stránky katalogu" hidden>
   <button class="btn" id="catalogPrev">Předchozí</button><span id="catalogPage" class="small"></span>
   <button class="btn" id="catalogNext">Další ${ic('chevron-right')}</button>
  </nav>
 </section>`,true)
 const dialog=$('dialog'),list=$('catalogList'),form=$('catalogFilter'),count=$('catalogCount')
 const q=$('catalogTerm'),supplier=$('catalogShop'),labels=$('catalogLabels'),nav=$('catalogNav')
 let request,activePage=1,criteria
 const visible=()=>dialog.open&&form.isConnected
 function filter(){
  return {q:q.value.trim(),shop:supplier.value,labels:labels.value}
 }
 function edenta(){
  const url=new URL('https://edenta.eu/search-result')
  url.searchParams.set('search_query',q.value.trim())
  $('catalogEdenta').href=q.value.trim()?url.href:'https://edenta.eu/'
 }
 function productTitle(o){
  return o.name||decodeURIComponent(new URL(o.url).pathname.split('/').filter(Boolean).pop()).replaceAll('-',' ')
 }
 function showDetails(product,article){
  const box=article.querySelector('.catalogDetail')
  const toggle=article.querySelector('[data-detail]')
  box.hidden=!box.hidden
  toggle.setAttribute('aria-expanded',String(!box.hidden))
  if(box.hidden||box.childElementCount)return
  const allowed=items().filter(x=>!offers(x).some(o=>o.shop===product.shop))
  box.innerHTML=`<div class="row"><button class="btn" data-price>Zjistit cenu</button>${external(product,'Otevřít výrobek')}</div>
    <div role="status" class="small" data-quote></div>
    ${allowed.length?`<details><summary>Připojit nabídku ke skladu</summary>
      <p class="small muted">Vyberte položku, která zatím nemá nabídku tohoto obchodu. Před uložením zkontrolujte variantu i velikost balení.</p>
      <select aria-label="Skladová položka"><option value="">Vyberte položku</option>${allowed.map((r,i)=>opt(i,r.name+' · '+r.unit,allowed.indexOf(material))).join('')}</select>
      <button class="btn" data-attach>Připravit nabídku</button></details>`:''}`
  const read=box.querySelector('[data-price]'),answer=box.querySelector('[data-quote]')
  read.onclick=async()=>{
   read.disabled=true
   answer.textContent='Načítám veřejnou cenu…'
   try{
    const price=await lookup({},product.shop,product.url)
    if(!visible()||!box.isConnected)return
    answer.innerHTML=`<b>${display(price.price,price.currency)}</b> · ${esc(price.name)}
      ${price.ean?'<p>EAN '+esc(price.ean)+'</p>':''}
      <p class="muted">${esc(price.note)} · ${esc(when(price.checked))}</p>`
    if(scanCode&&price.ean&&price.ean!==scanCode){
     const warning=document.createElement('strong')
     warning.className='warn'
     warning.textContent='EAN se liší od načteného kódu. Zkontrolujte variantu a balení.'
     answer.append(warning)
    }else if(stockScan.valid(price.ean)){
     const buy=document.createElement('button')
     buy.className='btn primary'
     buy.textContent='Nákup podle EAN'
     buy.onclick=()=>scanned(price.ean)
     answer.append(buy)
    }
   }catch{
    answer.textContent='Veřejnou cenu nelze ověřit. Otevřete výrobek v obchodě.'
   }finally{read.disabled=false}
  }
  if(allowed.length){
   const select=box.querySelector('select'),attach=box.querySelector('[data-attach]')
   select.onchange=()=>attach.disabled=select.value===''
   select.onchange()
   attach.onclick=()=>{
    const x=allowed[select.value]
    if(x&&items().includes(x)&&!offers(x).some(o=>o.shop===product.shop))editOffer(x,null,product)
   }
  }
 }
 async function loadPage(n,filters){
  request?.abort()
  const controller=request=new AbortController()
  const timeout=setTimeout(()=>controller.abort(),25000)
  count.textContent='Načítám katalog…'
  list.replaceChildren()
  nav.hidden=true
  dialog.scrollTop=0
  criteria=filters
  edenta()
  try{
   const res=await fetch('/api/catalog',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
    headers:{'Content-Type':'application/json','X-Clinic-Proof':document.querySelector('meta[name=clinic-proof]')?.content||''},
    body:JSON.stringify({...filters,page:String(n)}),signal:controller.signal})
   if(res.status===401){location.replace('/');return}
   if(res.status===400&&visible()&&request===controller){count.textContent='Zadejte kratší název nebo kód výrobku.';return}
   if(!res.ok)throw Error()
   const data=await res.json()
   if(!visible()||request!==controller)return
   if(data.unavailable){count.textContent='Katalog zatím není nahraný.';return}
   activePage=data.page
   const totalPages=Math.ceil(data.count/data.pageSize)
   count.textContent='Nalezeno · '+num(data.count)
   $('catalogDate').textContent='Odkazy z '+new Date(data.updated+'T12:00:00Z').toLocaleDateString('cs-CZ',{timeZone:'Europe/Prague'})+'.'
   vendors.forEach((v,i)=>supplier.options[i+1].textContent=shops[v].title+' · '+num(data.totals[v]))
   list.innerHTML=data.items.map((o,i)=>`<article class="catalogRow">
    <button data-detail="${i}" aria-expanded="false" aria-controls="catalogDetail${i}">
     <span><span class="catalogVendor">${esc(shops[o.shop].title)}${o.ident?' · '+esc(o.ident):''}</span>
     <b>${esc(productTitle(o))}</b>${o.name?'':'<span class="small muted">Bez názvu · text z odkazu</span>'}</span>
     ${ic('chevron-right')}</button>
    <div class="catalogDetail" id="catalogDetail${i}" hidden></div></article>`).join('')||
      '<p class="empty">Nenašli jsme žádný odkaz. Zkuste kratší název nebo změňte dodavatele.</p>'
   for(const button of list.querySelectorAll('[data-detail]')){
    button.onclick=()=>showDetails(data.items[button.dataset.detail],button.closest('article'))
   }
   nav.hidden=totalPages<=1
   $('catalogPrev').disabled=activePage<=1
   $('catalogNext').disabled=activePage>=totalPages
   $('catalogPage').textContent=num(activePage)+' / '+num(totalPages)
  }catch{
   if(visible()&&request===controller)count.textContent='Katalog se nepodařilo načíst. Zkuste vyhledat znovu.'
  }finally{clearTimeout(timeout)}
 }
 form.onsubmit=e=>{e.preventDefault();q.blur();loadPage(1,filter())}
 q.oninput=edenta
 supplier.onchange=labels.onchange=()=>loadPage(1,filter())
 $('catalogPrev').onclick=()=>loadPage(activePage-1,criteria)
 $('catalogNext').onclick=()=>loadPage(activePage+1,criteria)
 $('catalogReset').onclick=()=>{q.value=supplier.value=labels.value='';loadPage(1,filter())}
 loadPage(1,filter())
}
