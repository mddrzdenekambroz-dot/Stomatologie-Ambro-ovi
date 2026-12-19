// Part of clinicStock. All changes are recorded locally; nothing is sent to suppliers.
const supplierOrders=()=>db.supplierOrders||[]
const pendingFor=x=>supplierOrders().reduce((sum,o)=>o.status==='open'?
  sum+o.lines.filter(r=>r.item===x.id).reduce((n,r)=>n+(r.packages-r.received)*r.units,0):sum,0)
const onOrder=x=>(x.order||0)+pendingFor(x)
let supplierBusy=false
async function commitSupplier(change,after){
  if(supplierBusy)return
  const form=$('modalForm'),status=$('supplierStatus')
  if(saveRunning||saveError||conflict){status.textContent='Nejprve vyčkejte na uložení nebo načtěte aktuální data.';return}
  supplierBusy=true
  const dialog=$('dialog'), controls=[...dialog.querySelectorAll('button:not([type=submit]),button[type=submit],input')].filter(el=>!el.disabled)
  for(const el of controls)el.disabled=true
  const keepOpen=e=>e.preventDefault()
  dialog.addEventListener('cancel',keepOpen)
  const revision=portalInfo.revision
  status.textContent='Ukládám…'
  try{
    const reply=await fetch('/api/supplier-orders',{method:'POST',credentials:'same-origin',cache:'no-store',redirect:'error',
      headers:{'Content-Type':'application/json','X-Clinic-Proof':document.querySelector('meta[name=clinic-proof]')?.content||''},
      body:JSON.stringify({uid:portalInfo.id,revision,change})})
    if(reply.status===401||reply.status===403){leaveManager();return}
    const result=await reply.json()
    if(!reply.ok)throw Error(result.error||'Uložení se nepodařilo.')
    if(result.duplicate&&result.revision!==revision){
      status.textContent='Doklad už je uložený bez opakovaného příjmu. Načítám aktuální údaje.'
      location.reload();return
    }
    portalInfo.revision=result.revision
    db.supplierOrders=result.orders
    db.purchaseCart=result.cart
    db.ops.stock=result.stock
    render()
    if(form.isConnected)after()
    toast(result.duplicate?'Tento doklad už je uložený. Zásoba se znovu neměnila.':'Doklad byl uložen.')
  }catch(e){
    if(status.isConnected)status.textContent=e.message+' Případný opakovaný pokus uložte pod stejným číslem dokladu.'
  }finally{
    dialog.removeEventListener('cancel',keepOpen)
    supplierBusy=false
    for(const el of controls)if(el.isConnected)el.disabled=false
  }
}
const supplierStatus='<p id="supplierStatus" class="small" role="status"></p>'
const referenceField=label=>'<label>'+label+'<input required maxlength="64" name="reference" autocomplete="off"></label>'
function recordSupplier(shop){
  const rows=cartRows().filter(r=>r.shop===shop)
  const choices=rows.map((r,i)=>{
    const x=items().find(s=>s.ean===r.ean)
    const blocked=!x||onOrder(x)
    return `<article class="offerLine"><b>${esc(r.name)}</b><p class="small">EAN ${esc(r.ean)} · ${num(r.qty)} balení</p>
      ${blocked?`<p class="small muted">${x?'Již je evidováno nedodané množství.':'Nejprve přiřaďte EAN ke skladové kartě.'}</p>`:
      `<label class="stockCheck"><input data-pick="${i}" type="checkbox" checked>Zařadit do objednávky</label>
      <label>Počet skladových jednotek (${esc(x.unit)}) v 1 balení<input data-units="${i}" type="number" step="1" min="1" max="${Math.floor(999999/r.qty)}" required inputmode="numeric" placeholder="Ověřte na obalu"></label>`}
      </article>`
  }).join('')
  form('Zaevidovat objednávku u dodavatele',`<div class="stack stockPanel">
    <p><b>${esc(shops[shop].title)}</b> · zapište pouze zboží, které už dodavatel potvrdil. Nic se neodesílá a sklad se zatím nezmění.</p>
    ${referenceField('Číslo potvrzené objednávky')}${choices}
    ${supplierStatus}
    </div>`,v=>{
      const lines=[...$('modalForm').querySelectorAll('[data-pick]:checked')].map(p=>{
        const i=+p.dataset.pick, row=rows[i]
        return {ean:row.ean,packages:row.qty,units:$('modalForm').querySelector('[data-units="'+i+'"]').valueAsNumber}
      })
      if(!lines.length){$('supplierStatus').textContent='Vyberte alespoň jednu přiřazenou položku z košíku.';return}
      commitSupplier({action:'record',shop,reference:v.reference,lines},()=>showSupplierOrders())
    },'Zaevidovat potvrzenou objednávku')
  for(const p of $('modalForm').querySelectorAll('[data-pick]'))p.onchange=()=>{
    $('modalForm').querySelector('[data-units="'+p.dataset.pick+'"]').disabled=!p.checked
  }
}
function showSupplierOrders(item=''){
  const all=supplierOrders().filter(o=>!item||o.lines.some(l=>l.item===item))
  const rows=all.slice().reverse().sort((a,b)=>Number(b.status==='open')-Number(a.status==='open'))
  const status={open:'Čeká na dodání',received:'Dodáno',closed:'Zbytek uzavřen'}
  modal('Dodavatelské objednávky',`<div class="stack stockPanel">
    <p class="small">Potvrzené objednávky z košíku a jejich příjem. Zapisujte pouze fyzicky převzaté zboží podle dokladu.</p>
    ${rows.length?rows.map((o,i)=>`<section class="offerGroup">
      <div class="between"><b>${esc(shops[o.shop].title)} · ${esc(o.reference)}</b><span class="pill ${o.status==='open'?'amber':'green'}">${status[o.status]}</span></div>
      <p class="small muted">${esc(when(o.at))} · účet ${esc(o.actor)}</p>
      ${o.lines.map(l=>`<p class="small"><b>${esc(l.name)}</b> · ${num(l.received)} z ${num(l.packages)} balení · ${num(l.units)} ${esc(l.unit)} / balení${o.status==='open'&&l.received<l.packages?' · zbývá '+num((l.packages-l.received)*l.units)+' '+esc(l.unit):''}</p>`).join('')}
      ${o.events.length?`<details><summary>Doklady a historie (${o.events.length})</summary>${o.events.map(e=>`<p class="small">${esc(when(e.at))} · účet ${esc(e.actor)} · ${e.action==='receive'?'Příjem':'Uzavření zbytku'} · ${esc(e.reference)}${e.lines?' · '+esc(Object.entries(e.lines).map(([ean,n])=>n+' bal. / EAN '+ean).join(', ')):''}</p>`).join('')}</details>`:''}
      ${o.status==='open'?`<div class="row"><button class="btn sm primary" data-receive-order="${i}">Přijmout dodávku</button>
       <button class="btn sm" data-close-order="${i}">Uzavřít zbytek</button></div>`:''}
      </section>`).join(''):'<p class="muted">Žádná evidovaná dodavatelská objednávka.</p>'}
    </div>`)
  for(const b of $('dialog').querySelectorAll('[data-receive-order]'))b.onclick=()=>receiveSupplier(rows[b.dataset.receiveOrder])
  for(const b of $('dialog').querySelectorAll('[data-close-order]'))b.onclick=()=>closeSupplier(rows[b.dataset.closeOrder])
}
function receiveSupplier(order){
  const lines=order.lines.filter(l=>l.received<l.packages)
  form('Přijmout dodávku',`<div class="stack stockPanel">
    <p><b>${esc(shops[order.shop].title)} · ${esc(order.reference)}</b></p>
    <p class="small">Zapište pouze doručená celá balení. Nepřevzaté množství zůstane objednané. Stejný dodací doklad nelze přičíst dvakrát.</p>
    ${referenceField('Číslo dodacího listu nebo jedinečná značka dodávky')}
    ${lines.map((l,i)=>`<article class="offerLine"><b>${esc(l.name)}</b>
      <p class="small">Zbývá ${num(l.packages-l.received)} balení · 1 balení = ${num(l.units)} ${esc(l.unit)}</p>
      <label>Převzatá balení<input data-goods="${i}" type="number" required step="1" min="0" max="${l.packages-l.received}" value="0" inputmode="numeric"></label>
      <p class="small" data-result="${i}">Na sklad přibude 0 ${esc(l.unit)}</p></article>`).join('')}
    ${supplierStatus}</div>`,v=>{
      const picked={}
      for(const field of $('modalForm').querySelectorAll('[data-goods]')){
        if(field.valueAsNumber>0)picked[lines[field.dataset.goods].ean]=field.valueAsNumber
      }
      if(!Object.keys(picked).length){$('supplierStatus').textContent='Zadejte alespoň jedno skutečně dodané balení.';return}
      commitSupplier({action:'receive',order:order.id,reference:v.reference,lines:picked},()=>showSupplierOrders())
    },'Potvrdit příjem na sklad')
  for(const f of $('modalForm').querySelectorAll('[data-goods]'))f.oninput=()=>{
    const l=lines[f.dataset.goods]
    $('modalForm').querySelector('[data-result="'+f.dataset.goods+'"]').textContent=
      f.validity.valid?'Na sklad přibude '+num(f.valueAsNumber*l.units)+' '+l.unit:'Zkontrolujte počet balení.'
  }
}
function closeSupplier(order){
  form('Uzavřít nedodaný zbytek',`<div class="stack">
    <p>Potvrďte jen pokud už zbytek nepřijde. Změní se pouze evidence portálu, nikoli množství skladem nebo objednávka u dodavatele.</p>
    ${referenceField('Číslo potvrzení nebo jedinečná značka uzavření')}${supplierStatus}</div>`,v=>{
      commitSupplier({action:'close',order:order.id,reference:v.reference},()=>showSupplierOrders())
    },'Potvrdit uzavření')
}
