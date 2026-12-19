// Only the small public projection from shared_ops.read reaches this view.
const sharedOps=(()=>{
  const number=new Intl.NumberFormat('cs-CZ')
  const count=n=>n==null?'—':number.format(n)
  function date(s){
    if(!s)return 'Bez termínu'
    const [y,m,d]=s.split('-')
    return Number(d)+'. '+Number(m)+'. '+y
  }
  const low=r=>r.qty!=null&&r.min!=null&&r.qty<=r.min
  const pill=(text,color)=>`<span class="pill ${color}" style="white-space:normal">${esc(text)}</span>`
  function status(mod,r,today){
    if(mod==='stock'){
      if(r.order)return pill('Objednáno '+count(r.order)+' '+r.unit,'blue')
      if(r.qty==null||r.min==null||r.order==null)return pill('Zkontrolovat','amber')
      return low(r)?pill('Doplnit','amber'):pill('Dostatek','green')
    }
    if(r.done)return pill('Hotovo','green')
    const due=mod==='devices'?r.next:r.due
    if(!due)return pill('Bez data','blue')
    if(due<today)return pill('Po termínu','red')
    if(due===today)return pill('Dnes','amber')
    if(mod==='devices')return Date.parse(due)-Date.parse(today)<=30*86400000?
      pill('Do 30 dnů','amber'):pill('Plánováno','green')
    return pill('K vyřízení','blue')
  }
  function summary(mod,items){
    const n=items.length,finished=items.filter(r=>r.done).length
    if(mod==='stock')return 'K objednání '+items.filter(r=>low(r)&&!r.order).length+
      ' · již objednáno '+items.filter(r=>r.order).length+' · celkem položek '+n
    if(mod==='devices')return 'Přístroje podle nejbližšího termínu kontroly · celkem '+n
    if(mod==='project')return 'Rozšíření na šest křesel od 1. 6. 2028 · hotovo '+finished+' z '+n
    return 'K vyřízení '+(n-finished)+(finished?' · hotovo '+finished:'')
  }
  function detail(mod,r){
    if(mod==='stock')return 'Skladem '+count(r.qty)+' '+r.unit+' · minimum '+count(r.min)+' '+r.unit+(r.ean?' · EAN '+r.ean:'')
    if(mod==='devices')return r.room+' · '+date(r.next)
    return r.role+' · '+date(r.due)
  }
  const numberField=(name,title,value,max=999999)=>
    `<label>${esc(title)}<input type="number" inputmode="numeric" name="${name}" required min="0" max="${max}" step="1" value="${esc(value??'')}"></label>`
  const dateField=(name,title,value)=>
    `<label>${title}<input type="date" name="${name}" required min="${name==='next'?1900:2020}-01-01" max="${name==='next'?2199:2099}-12-31" value="${esc(value)}"></label>`
  function scanned(code,items,refs,edit,save){
    if($('dlg').open||!stockScan.valid(code))return
    const index=items.findIndex(r=>r.ean===code)
    const row=items[index]
    const heading=row?`<div><h3 style="overflow-wrap:anywhere">${esc(row.name)}</h3>
      <p class="small">${esc(detail('stock',row))} · ${esc(refs[index])}</p></div>${status('stock',row)}`:
      `<p>EAN <b>${esc(code)}</b> zatím ve skladu není.</p>`
    if(!edit){
      modal(row?'Stav zásoby':'Neznámý kód',`<div class="stack">${heading}
        <p class="small">${row?'Máte oprávnění k prohlížení skladu.':'Požádejte správce skladu o přiřazení kódu.'}</p></div>`)
      return
    }
    if(!row){
      const options=items.map((r,i)=>r.ean?'':`<option value="${esc(r.id)}">${esc(r.name)} · ${esc(r.unit)} · ${esc(refs[i])}</option>`).join('')
      const hint='<p class="small">Novou položku může založit správce v části Vedení kliniky → Sklad.</p>'
      if(!options){
        modal('Neznámý kód',`<div class="stack">${heading}<p>Není k dispozici žádná položka bez kódu.</p>${hint}</div>`)
        return
      }
      modal('Přiřadit kód EAN',`<form id="act" class="stack">${heading}
        <label>Položka bez kódu<select name="item" required><option value="">Vyberte položku</option>${options}</select></label>
        <p class="note">Přiřazením kódu se množství nezmění. Pro příjem nebo výdej načtěte kód znovu.</p>${hint}
        <div class="error" id="err" role="alert"></div>
        <button type="submit" class="primary">Přiřadit kód</button></form>`)
      processForm(v=>save({id:v.item,ean:code}))
      return
    }
    if(row.qty==null||row.order==null){
      modal('Zkontrolovat stav',`<div class="stack">${heading}<p>Nejprve v přehledu upravte množství skladem a počet objednaných jednotek.</p></div>`)
      return
    }
    modal('Pohyb ve skladu',`<form id="act" class="stack">${heading}
      <div class="grid" role="group" aria-label="Směr pohybu">
        <button type="button" data-movement="in" aria-pressed="false" ${row.qty>=999999||row.supplierPending?'disabled':''}>${ic('plus')} Příjem</button>
        <button type="button" data-movement="out" aria-pressed="false" ${!row.qty?'disabled':''}>${ic('minus')} Výdej</button>
      </div>
      <label>Množství (${esc(row.unit)})<input name="amount" type="number" inputmode="numeric" min="1" max="999999" step="1" required value="1"></label>
      <p id="afterMove" class="note" role="status">${row.supplierPending?'Dodávku přijímá správce v evidenci objednávek. Zde můžete zapsat výdej.':'Zvolte příjem nebo výdej.'}</p>
      <div class="error" id="err" role="alert"></div>
      <button type="submit" class="primary" disabled>Potvrdit pohyb</button></form>`)
    const f=$('act'),amount=f.elements.amount,confirm=f.querySelector('button[type=submit]')
    const directions=f.querySelectorAll('[data-movement]')
    let movement=''
    function preview(){
      if(!movement)return
      const n=amount.valueAsNumber,receipt=movement==='in'
      amount.max=receipt?999999-row.qty:row.qty
      const valid=amount.validity.valid
      confirm.disabled=!valid
      confirm.textContent=receipt?'Potvrdit příjem':'Potvrdit výdej'
      $('afterMove').textContent=valid?
        'Nový stav skladu '+count(row.qty+(receipt?n:-n))+' '+row.unit+
          (receipt&&row.order?' · zbývá dodat '+count(Math.max(0,row.order-n))+' '+row.unit:''):
        'Zadejte celý počet od 1 do '+count(Number(amount.max))+'.'
    }
    for(const button of directions)button.onclick=()=>{
      movement=button.dataset.movement
      for(const b of directions){
        b.classList.toggle('dark',b===button)
        b.setAttribute('aria-pressed',String(b===button))
      }
      preview()
    }
    amount.oninput=preview
    processForm(async v=>{
      if(!movement||!amount.validity.valid)return
      const selected=movement
      amount.disabled=true
      directions.forEach(b=>b.disabled=true)
      try{await save({id:row.id,movement:selected,amount:Number(v.amount)})}
      finally{
        amount.disabled=false
        directions.forEach(b=>b.disabled=b.dataset.movement==='in'?(row.qty>=999999||row.supplierPending):!row.qty)
      }
    })
  }
  function editor(mod,data,row,ref,save){
    const stock=mod==='stock',device=mod==='devices',project=mod==='project'
    const prefix=stock?'Upravit zásobu':device?'Termín kontroly':project?'Upravit milník':'Upravit úkol'
    let fields=''
    if(!row){
      fields=`<label>${project?'Milník':'Úkol'}<select name="title" required>
        <option value="">Vyberte z nabídky</option>
        ${data.templates.map(t=>`<option value="${esc(t)}">${esc(t)}</option>`).join('')}
        </select></label>${dateField('due','Termín',project?'':data.today)}
        <p class="small">Odpovědnou osobu může doplnit správce v přehledu vedení.</p>`
    }else if(stock){
      fields=`<div class="fields">
        ${numberField('qty','Skladem ('+row.unit+')',row.qty)}
        ${numberField('min','Minimální zásoba ('+row.unit+')',row.min,499999)}
        ${row.supplierPending?'<p class="small">Nedodané zboží sleduje správce v dodavatelských objednávkách.</p>':numberField('order','Objednáno, dosud nedodáno ('+row.unit+')',row.order)}
        ${row.order&&!row.supplierPending?'<button type="button" id="opsReceive" style="align-self:end">Přičíst celou dodávku</button>':''}
        <label class="full">Čárový kód EAN<input name="ean" type="text" inputmode="numeric" autocomplete="off" placeholder="8 nebo 13 číslic" value="${esc(row.ean||'')}">
        <small>Pro odpojení kódu nechte pole prázdné.</small></label>
        </div><p class="small">Změna slouží pouze k evidenci. Dodavateli se nic neodesílá. Při částečném příjmu zvyšte stav skladu a snižte nedodané množství.</p>`
    }else if(device){
      fields=dateField('next','Další kontrola či revize',row.next)+
        '<p class="small">Záznam o provedeném servisu doplňuje správce.</p>'
    }else{
      fields=dateField('due','Termín',row.due)+
        `<label class="row"><input type="checkbox" name="done" ${row.done?'checked':''}>Splněno</label>`
    }
    modal(row?prefix:project?'Nový milník':'Nový úkol',
      `<form id="act" class="stack">${row?`<div><b>${esc(row.name||row.title)}</b>
       <p class="small">${esc(detail(mod,row))} · ${esc(ref)}</p></div>`:''}
       ${fields}<div id="err" role="alert" class="error"></div>
       <div class="row end"><button type="button" id="opsCancel">Zrušit</button>
       <button class="primary" type="submit">${row?'Uložit změny':project?'Přidat milník':'Přidat úkol'}</button></div></form>`)
    $('opsCancel').onclick=()=>$('dlg').close()
    const receive=$('opsReceive')
    if(receive)receive.onclick=()=>{
      const f=$('act').elements
      if(!f.qty.reportValidity()||!f.order.reportValidity())return
      const sum=f.qty.valueAsNumber+f.order.valueAsNumber
      if(sum>999999){$('err').textContent='Po příjmu by zásoba přesáhla 999 999 jednotek.';return}
      f.qty.value=sum;f.order.value=0;$('err').textContent=''
    }
    processForm(async (v,form)=>{
      if(stock){
        v.ean=v.ean.trim()
        if(v.ean&&!stockScan.valid(v.ean))throw Error('Zkontrolujte kód EAN včetně kontrolní číslice.')
        if(v.ean&&data.items.some(r=>r.id!==row.id&&r.ean===v.ean))throw Error('Kód je přiřazen jiné položce.')
      }
      const action=!row?{create:true,title:v.title,due:v.due}:
        stock?{id:row.id,qty:Number(v.qty),min:Number(v.min),...(row.supplierPending?{}:{order:Number(v.order)}),ean:v.ean}:
        device?{id:row.id,next:v.next}:{id:row.id,due:v.due,done:v.done==='on'}
      if(await save(action)&&$('act')===form)$('dlg').close()
    })
  }
  function draw(mod,data,edit,root,save){
    const {items,today,templates}=data
    const task=mod==='tasks'||mod==='project'
    const add=edit&&task&&templates?.length
    const empty={stock:'Ve skladu zatím nejsou žádné položky.',devices:'Zatím nejsou evidovány žádné přístroje.',
      tasks:'Žádné úkoly k zobrazení.',project:'Zatím nejsou naplánovány žádné milníky.'}
    // Short, stable references let staff tell two redacted tasks with the same due date apart.
    let width=6
    while(width<32&&new Set(items.map(r=>r.id.slice(0,width))).size<items.length)width+=2
    const refs=items.map(r=>'#'+r.id.slice(0,width).toUpperCase())
    root.innerHTML=`<div class="stack">
      <div class="between"><div><b>${esc(summary(mod,items))}</b><p class="small">Stav k ${esc(date(today))}</p></div>
        ${add?`<button type="button" class="primary" data-op="create">${ic('plus')}${mod==='project'?'Nový milník':'Nový úkol'}</button>`:''}</div>
      ${mod==='stock'?'<div data-stock-scan></div>':''}
      ${items.some(r=>r.custom)?'<p class="note">U vlastních úkolů a milníků je vidět jen oblast. Pokud si nejste jistí, ověřte si zadání u vedoucího.</p>':''}
      ${items.length>8?'<input type="search" data-filter aria-label="Hledat v přehledu" placeholder="Hledat v přehledu">':''}
      <div>${items.map((r,i)=>{
        const title=r.name||r.title
        return `<div class="line" data-index="${i}"><div style="flex:1 1 270px">
          <b>${esc(title)}</b> <span class="small muted">${esc(refs[i])}</span>
          <p class="small">${esc(detail(mod,r))}</p></div>
          <div class="row">${status(mod,r,today)}
            ${edit?`<button type="button" data-op="edit" aria-label="Upravit · ${esc(title)} ${esc(refs[i])}">${ic('pencil')}Upravit</button>`:''}
          </div></div>`
      }).join('')||`<div class="empty">${empty[mod]}</div>`}
      <p class="empty" hidden data-none>Žádná položka neodpovídá hledání.</p></div></div>`
    if(mod==='stock')stockScan.mount(root.querySelector('[data-stock-scan]'),code=>scanned(code,items,refs,edit,save))
    if(edit){
      const create=root.querySelector('[data-op=create]')
      if(create)create.onclick=()=>editor(mod,data,null,'',save)
      for(const button of root.querySelectorAll('[data-op=edit]')){
        const i=button.closest('[data-index]').dataset.index
        button.onclick=()=>editor(mod,data,items[i],refs[i],save)
      }
    }
    const search=root.querySelector('[data-filter]')
    if(search){
      const norm=s=>s.toLocaleLowerCase('cs').normalize('NFD').replace(/\p{M}/gu,'')
      const lines=[...root.querySelectorAll('[data-index]')]
      const texts=lines.map(line=>norm(line.innerText))
      search.oninput=()=>{
        const term=norm(search.value.trim())
        lines.forEach((line,i)=>{line.hidden=!texts[i].includes(term)})
        root.querySelector('[data-none]').hidden=lines.some(line=>!line.hidden)
      }
    }
  }
  return {draw}
})()
