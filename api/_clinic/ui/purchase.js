// Part of clinicStock. Keep supplier prices and purchase drafts in the admin view only.
const searchTemplates=/*SHOP_SEARCHES*/null
const shopKeys=Object.keys(shops)
const cartRows=()=>db.purchaseCart||[]
function searchUrl(shop,ean){
  return safeLink(shop,searchTemplates[shop].replace('{ean}',ean))
}
function shopLink(o){
  return o.url?external(o,'Otevřít výrobek'):external({...o,url:searchUrl(o.shop,o.ean)},'Hledat EAN')
}
function addToCart(o,ean,qty){
  if(conflict)return toast('Před úpravou košíku obnovte aktuální data.')
  const tracked=items().find(x=>x.ean===ean)
  if(tracked&&onOrder(tracked))return toast('Položka už čeká na dodání. Zkontrolujte evidované objednávky.')
  const rows=cartRows().slice()
  const i=rows.findIndex(r=>r.ean===ean&&r.shop===o.shop)
  if(i<0&&rows.length>=200)return toast('Košík je plný. Nejprve odeberte některou položku.')
  const row={shop:o.shop,ean,qty,name:o.name.slice(0,240),price:o.price??null,
             currency:o.currency||'',checked:(o.checked||'').slice(0,48),url:safeLink(o.shop,o.url)}
  if(row.url.length>1600)row.url=''
  if(i<0)rows.push(row)
  else rows[i]=row
  db.purchaseCart=rows
  save()
  showCart()
}
function showCart(){
  const rows=cartRows()
  const groups=shopKeys.map(shop=>{
    const lines=rows.filter(r=>r.shop===shop)
    if(!lines.length)return ''
    return `<section class="basketGroup">
      <h3>${esc(shops[shop].title)}</h3>
      ${lines.map(r=>{
        const i=rows.indexOf(r)
        return `<article class="basketLine">
          <div><b>${esc(r.name)}</b><p class="small muted">EAN ${esc(r.ean)}</p>
          <p class="small">${r.price?display(r.price,r.currency)+' za balení · '+esc(when(r.checked)):'Cena k ověření v e-shopu'}</p></div>
          <div class="row"><label>Balení<input data-basket-qty="${i}" value="${r.qty}" type="number" step="1" min="1" max="999999" required inputmode="numeric"></label>
          <b data-subtotal="${i}"></b></div>
          <div class="between">${shopLink(r)}<button class="link" data-remove="${i}">Odebrat</button></div>
        </article>`
      }).join('')}
      <button type="button" class="btn sm" data-record-shop="${esc(shop)}">Zaevidovat již potvrzenou objednávku</button>
    </section>`
  }).join('')
  modal('Košík kliniky',`<div class="stack stockPanel purchase">
    <p class="small muted">${rows.length?'Otevřete výrobek a vložte požadovaný počet balení do košíku e-shopu. Objednávku potvrďte u dodavatele. Sklad se nemění.':'Košík je prázdný. Načtěte EAN výrobku ve skladu.'}</p>
    <p class="small" role="status" id="cartSync" hidden></p>
    ${groups}
    <div id="cartEstimate" class="stockInfo" role="status" ${rows.length?'':'hidden'}></div>
    <div class="between"><button class="btn" id="moreScans">${ic('scan-barcode')} Zpět ke čtečce</button>
    <button class="btn primary" id="cartSave" hidden>Uložit množství</button></div>
  </div>`)
  const sync=$('cartSync')
  function syncStatus(){
    if(!sync.isConnected||!$('dialog').open)return
    sync.hidden=!saveRunning&&!saveError
    sync.textContent=saveRunning?'Ukládám košík…':saveError?'Změny se neuložily. Zavřete košík a zkontrolujte hlášení ve skladu.':''
    if(saveRunning)setTimeout(syncStatus,200)
  }
  syncStatus()
  const inputs=[...$('dialog').querySelectorAll('[data-basket-qty]')]
  function calculate(){
    const totals={},next=rows.slice()
    let valid=true,changed=false,unpriced=0
    for(const input of inputs){
      const i=Number(input.dataset.basketQty),row=rows[i],qty=input.valueAsNumber
      const subtotal=$('dialog').querySelector('[data-subtotal="'+i+'"]')
      if(!input.validity.valid){
        valid=false;changed=true;subtotal.textContent='Zkontrolujte počet';continue
      }
      changed=changed||qty!==row.qty
      next[i]={...row,qty}
      if(!row.price){unpriced++;continue}
      const cost=Math.round(row.price*qty*100)
      totals[row.currency]=(totals[row.currency]||0)+cost
      subtotal.textContent=display(cost/100,row.currency)
    }
    const sums=Object.entries(totals).map(([k,v])=>display(v/100,k)).join('  /  ')
    $('cartEstimate').textContent=valid?(sums?'Odhad bez dopravy · '+sums:'')+
      (unpriced?(sums?' · ':'')+'Bez ceny: '+unpriced:''):'Zadejte celý počet balení od 1 do 999 999.'
    $('cartSave').hidden=!changed
    $('cartSave').disabled=!valid
    for(const b of $('dialog').querySelectorAll('[data-remove]'))b.disabled=!valid
    for(const b of $('dialog').querySelectorAll('[data-record-shop]'))b.disabled=!valid||changed
    return valid?next:null
  }
  for(const b of $('dialog').querySelectorAll('[data-record-shop]'))b.onclick=()=>recordSupplier(b.dataset.recordShop)
  for(const input of inputs)input.oninput=calculate
  const commit=next=>{db.purchaseCart=next;save('Košík byl upraven.')}
  $('cartSave').onclick=()=>{const next=calculate();if(next){commit(next);showCart()}}
  for(const b of $('dialog').querySelectorAll('[data-remove]'))b.onclick=()=>{
    const next=calculate()
    if(next){next.splice(Number(b.dataset.remove),1);commit(next);showCart()}
  }
  $('moreScans').onclick=()=>{
    const next=calculate()
    if(!next)return
    if(!$('cartSave').hidden)commit(next)
    else closeModal()
    $('stockReader')?.scrollIntoView({block:'center'})
  }
  calculate()
}
function assignCode(code,name){
  const free=items().filter(r=>!r.ean)
  modal('Přiřadit EAN',`<div class="stack"><p>EAN ${esc(code)} · množství se nezmění.</p>
    ${free.length?`<label>Propojit s existující položkou<select id="chooseStock"><option value="">Vyberte položku bez EAN</option>${free.map((r,i)=>opt(i,r.name+' · '+r.unit+' · '+(r.supplier||'bez dodavatele'),-1)).join('')}</select></label>
    <button class="btn primary" id="bindStock" disabled>Přiřadit EAN</button>`:''}
    <button id="newStockCode" class="btn">${ic('plus')} Založit novou položku</button></div>`)
  $('newStockCode').onclick=()=>{
    ops.edit('stock',null,code)
    if(name)$('modalForm').elements.namedItem('name').value=name.slice(0,80)
  }
  if(!free.length)return
  $('chooseStock').onchange=()=>$('bindStock').disabled=$('chooseStock').value===''
  $('bindStock').onclick=()=>{
    const r=free[$('chooseStock').value]
    if(!r||r.ean||!checkCode(code,r.id))return
    r.ean=code
    save('EAN byl přiřazen.')
    scanned(code)
  }
}
async function scanned(code){
  if(!stockScan.valid(code))return
  const x=items().find(r=>r.ean===code)
  const saved=x?offers(x).filter(o=>match(x,o)&&!o.error&&o.price<100000000):[]
  const n=x&&x.qty<=x.min&&!onOrder(x)?plan(x):1
  const quantityHint=x&&onOrder(x)?'Část zboží už je na cestě. Před nákupem ověřte množství.':
    n>1?'Návrh doplní dvojnásobek minima, pokud jedna jednotka odpovídá balení.':'Ověřte počet kusů v balení a DPH.'
  modal('Nákup podle EAN',`<div class="stack stockPanel purchase">
    ${x?itemHead(x):`<div class="stockInfo"><h3 id="eanName">EAN ${esc(code)}</h3><span id="eanDesc">Kód zatím není přiřazený ve skladu.</span></div>`}
    <div class="row">${x?`<button class="btn sm" id="moveScanned">Příjem nebo výdej</button><button class="btn sm" id="manageScanned">Ceny a e-shopy</button>`:
      '<button class="btn sm" id="assignScanned">Přiřadit nebo založit položku</button>'}</div>
    <div class="scanQty"><label>Balení<input id="scanQty" type="number" min="1" max="999999" step="1" required inputmode="numeric" value="${n}"></label>
      <p class="small muted">${quantityHint}</p></div>
    <p class="small muted" role="status" id="scanStatus">Hledám přesnou shodu EAN u dodavatelů…</p>
    <div class="stack" id="scanOffers"></div>
    <button class="btn" id="searchByName">${ic('search')} Hledat podle názvu v katalogu</button>
    <div><h3>Vyhledat EAN v obchodě</h3>
    <div class="row scanShops">${shopKeys.map(shop=>external({shop,url:searchUrl(shop,code)},shops[shop].title)).join('')}</div></div>
    <p class="small muted">Košík kliniky slouží k přípravě nákupu. Zboží do košíku e-shopu vložíte na jeho stránce.</p>
  </div>`)
  const result=$('scanOffers'),status=$('scanStatus'),qty=$('scanQty')
  $('searchByName').onclick=()=>showCatalog(x?.name||result.dataset.name||'',x,code)
  if(x){
    $('moveScanned').onclick=()=>move(x)
    $('manageScanned').onclick=()=>manage(x)
  }else $('assignScanned').onclick=()=>assignCode(code,result.dataset.name)
  function draw(found){
    const choices=[...found,...saved.filter(o=>!found.some(f=>f.shop===o.shop))]
    // Only rank prices in the same currency, never treat an unverified code as an exact match.
    choices.sort((a,b)=>Number(b.ean===code)-Number(a.ean===code)||
      a.currency.localeCompare(b.currency)||a.price-b.price)
    if(!x&&found.length){
      result.dataset.name=found[0].name
      $('eanName').textContent=found[0].name
      $('eanDesc').textContent='EAN '+code+' · zatím není ve skladu'
    }
    result.innerHTML=choices.map((o,i)=>{
      const live=found.includes(o)
      const inCart=cartRows().find(r=>r.shop===o.shop&&r.ean===code)
      const exact=o.ean===code
      const tag=live?'Shoda EAN':exact?'Uložená shoda EAN':'Ověřte EAN'
      return `<section class="offerLine scanChoice">
        <div class="between"><b>${esc(shops[o.shop].title)}</b><span class="pill ${exact?'green':'amber'}">${tag}</span></div>
        ${o.name!==($('eanName')?.textContent||x?.name)?'<p>'+esc(o.name)+'</p>':''}
        <div class="offerCost">${display(o.price,o.currency)} <span class="muted small">/ balení</span></div>
        <p class="small muted">${live?'Veřejná cena':o.source==='manual'?'Ruční cena':'Poslední uložená cena'} · ${esc(when(o.checked))}</p>
        <p class="small muted">${esc(o.note)}</p>
        ${!exact?'<label class="stockCheck"><input type="checkbox" required>Ověřil(a) jsem výrobek i balení.</label>':''}
        ${inCart?`<p class="small">V košíku je ${num(inCart.qty)} balení. Nový počet ho nahradí.</p>`:''}
        <div class="row">${shopLink({...o,ean:code})}
          <button class="btn primary" data-cart-add="${i}">${ic('shopping-cart')} ${inCart?'Upravit počet v košíku':'Do košíku kliniky'}</button></div>
      </section>`
    }).join('')
    for(const b of result.querySelectorAll('[data-cart-add]'))b.onclick=()=>{
      const o=choices[b.dataset.cartAdd]
      const check=b.closest('section').querySelector('input')
      if(!qty.reportValidity()||(check&&!check.reportValidity()))return
      addToCart({...o,name:o.name||x.name},code,qty.valueAsNumber)
    }
    if(!choices.length&&x){
      result.innerHTML=`<div class="stockInfo"><p class="small">Připravit nákup bez ověřené ceny</p>
        <label>Dodavatel<select id="scanShop"><option value="">Vyberte e-shop</option>${shopKeys.map(k=>opt(k,shops[k].title,'')).join('')}</select></label>
        <button id="cartUnpriced" class="btn primary" disabled>Do košíku kliniky bez ceny</button></div>`
      const select=$('scanShop'),btn=$('cartUnpriced')
      select.onchange=()=>{
        btn.disabled=!select.value
        btn.textContent=cartRows().some(r=>r.shop===select.value&&r.ean===code)?'Nahradit položku v košíku bez ceny':'Do košíku kliniky bez ceny'
      }
      btn.onclick=()=>{if(select.value&&qty.reportValidity())addToCart({shop:select.value,name:x.name},code,qty.valueAsNumber)}
    }
  }
  if(saved.length)draw([])
  const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),18000)
  try{
    const res=await fetch('/api/price',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
      headers:{'Content-Type':'application/json','X-Clinic-Proof':document.querySelector('meta[name=clinic-proof]')?.content||''},
      body:JSON.stringify({ean:code}),signal:controller.signal})
    if(res.status===401){location.replace('/');return}
    if(!res.ok)throw Error()
    const data=await res.json()
    if(!result.isConnected||!$('dialog').open)return
    const found=data.offers.filter(o=>o.ean===code&&safeLink(o.shop,o.url)&&o.price>0)
    status.textContent=found.length?'Veřejné nabídky se shodným EAN · '+found.length:
      'Přesnou veřejnou nabídku se nepodařilo ověřit. Zkontrolujte zboží přímo v e-shopu.'
    if(found.length||!saved.length)draw(found)
  }catch{
    if(!result.isConnected||!$('dialog').open)return
    status.textContent='Kontrola obchodů se nezdařila. Použijte uložené nabídky nebo vyhledejte EAN přímo v e-shopu.'
    if(!saved.length)draw([])
  }finally{clearTimeout(timeout)}
}
