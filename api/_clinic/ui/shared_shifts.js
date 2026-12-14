// Only the public projections from shared_shifts.py are used in this view.
const sharedShifts=(()=>{
  const days=['Pondělí','Úterý','Středa','Čtvrtek','Pátek']
  const css=`<style>
    .ss-view{font-variant-numeric:tabular-nums;container:shift / inline-size}
    .ss-view .ss-head{display:flex;align-items:end;flex-wrap:wrap;gap:12px}
    .ss-view select{max-width:100%;font-size:15px}
    .ss-head label{flex:1;min-width:min(100%,240px)}
    .ss-head button{min-height:44px}
    .ss-table td span{display:block;white-space:nowrap;line-height:1.55}
    .ss-table tbody th{color:inherit;background:none;font-weight:600;min-width:100px}
    .ss-table tbody tr:last-child>*{border-bottom:0}
    .ss-table .ss-cut>*{border-top:2px solid #d5c7b1;background:#fdfbf8}
    .ss-view .ss-holiday>*{background:#fcf4e3;color:#7e551b}
    .ss-view .ss-alert{border-left:3px solid #e1aa46;padding:3px 12px;color:#764b16}
    .ss-view .ss-stats{display:flex;gap:18px 34px;flex-wrap:wrap}
    .ss-stats b{font-size:21px;display:block;font-weight:690;letter-spacing:-.03em}
    .ss-stats span{color:var(--muted);font-size:12px}
    .ss-table .ss-label{display:none}
    .ss-view .tablewrap{border:1px solid var(--line);border-radius:11px}
    @container shift (max-width:865px){
      .ss-view .ss-table,.ss-table tbody,.ss-table tr,.ss-table th{display:block;width:100%}
      .ss-table thead{display:none}
      .ss-table tr+tr{border-top:1px solid var(--line)}
      .ss-table tbody th{background:#f8f5ef;font-size:13px;border:0}
      .ss-table tr td{display:flex;align-items:center;justify-content:space-between;gap:8px;
        padding:6px 9px;border:0;text-align:right;font-size:12px}
      .ss-table td .ss-label{display:block;white-space:normal;color:var(--muted);text-align:left}
      .ss-table tr td+td{border-top:1px solid #efece6}
      .ss-table tr.ss-holiday td{background:#fffaf0;text-align:left}
      .ss-table tr.ss-cut td{background:none}
      .ss-view .ss-stats{gap:9px 16px}
      .ss-view .ss-stats b{font-size:18px}
      .ss-view .ss-stats span{font-size:11px}
      .ss-view .ss-stats>div{flex:1 1 80px}
      .ss-table tr.ss-cut>*{border-top:0}
    }
    @container shift (max-width:430px){
      .ss-head button{width:100%}
      .ss-head select{font-size:16px}
    }
  </style>`
  const pad=n=>String(n).padStart(2,'0')
  const clock=m=>pad(Math.floor(m/60))+':'+pad(m%60)
  const hours=m=>(m/60).toLocaleString('cs-CZ',{maximumFractionDigits:2})+' h'
  const fmt=d=>Number(d.slice(8))+'. '+Number(d.slice(5,7))+'. '+d.slice(0,4)
  const spans=(slots,empty)=>slots.length?slots.map(slot=>{
    const time=clock(slot.at(-2))+'–'+clock(slot.at(-1))
    return `<span>${slot.length===3?'<b>'+esc(slot[0])+'</b> ':''}${time}</span>`
  }).join(''):`<span class="muted">${empty}</span>`
  const cell=(title,html)=>`<td><span class="ss-label">${esc(title)}</span><div>${html}</div></td>`
  const table=(title,cols,body)=>`<div class="tablewrap"><table class="ss-table" aria-label="${esc(title)}">
    <thead><tr>${cols.map(c=>`<th scope="col">${esc(c)}</th>`).join('')}</tr></thead>
    <tbody>${body}</tbody></table></div>`

  function agenda(data){
    const six=data.mode===6
    const title=six?'Plán pro šest křesel':'Ordinační doba'
    const body=data.days.map(d=>{
      const label=days[d.weekday].slice(0,2)+' '+fmt(d.date)
      const content=d.holiday?`<td colspan="${data.columns.length}">Zavřeno · ${esc(d.holiday)}</td>`:
        d.slots.map((slots,i)=>cell(data.columns[i],spans(slots,'Zavřeno'))).join('')
      return `<tr class="${d.holiday?'ss-holiday':''}"><th scope="row">${label}</th>${content}</tr>`
    }).join('')
    return `<div class="between"><h2>${title}</h2><b>${fmt(data.start)} – ${fmt(data.end)}</b></div>
      <p class="small">${six?'Obě ortodontická křesla obsluhuje jedna lékařka s asistentkami.':'Stomatologie má ordinaci 1. Ortodoncie a hygiena se střídají v ordinaci 2.'}
      Obědová pauza je od 12:00 do 13:00. O víkendech a svátcích je zavřeno.</p>
      ${table(title,['Den',...data.columns],body)}`
  }

  function preview(plan,current){
    const rows=plan.rows.map((r,i)=>`<tr class="${i===5||i===7?'ss-cut':''}">
      <th scope="row">${esc(r.label)}</th>${r.days.map((slots,j)=>cell(days[j],spans(slots,'Volno'))).join('')}
      ${cell('Týden','<b>'+hours(r.minutes)+'</b>')}</tr>`).join('')
    const status=current?'Platný plán':'Náhled změny'
    return `<div class="between"><h2>${esc(plan.name)}</h2><span class="pill ${current?'green':'amber'}">${status}</span></div>
      <div class="ss-stats">
        <div><b>${hours(plan.open)}</b><span>Otevřeno týdně</span></div>
        <div><b>${hours(plan.care)}</b><span>Péče pěti odborníků</span></div>
        <div><b>${hours(plan.gap)}</b><span>Souběh se 4 asistentkami</span></div>
      </div>
      ${plan.gap?`<p class="ss-alert">Po dobu ${hours(plan.gap)} týdně je u křesel potřeba čtvrtá asistentka.</p>`:''}
      <p class="small">Běžný týden bez svátků. Oběd od 12:00 do 13:00 se nezapočítává. Jedna ortodontistka pracuje u obou křesel.</p>
      ${table('Týdenní rozpis směn',['Pracoviště',...days,'Týden'],rows)}
      <p class="small">${plan.id==='lean'?'S1 a S2 jsou stomatologická křesla, O1 a O2 ortodontická. Při střídání asistence je třeba vyhradit čas na přípravu a předání.':'Tato varianta nemá podrobný rozpis služeb jednotlivých asistentek.'}</p>`
  }

  function draw(mod,data,edit,root,save){
    if(mod==='agenda'){
      root.innerHTML=css+'<div class="ss-view stack">'+agenda(data)+'</div>'
      return
    }
    if(mod!=='shifts')return
    const current=data.plans.find(p=>p.id===data.choice)
    const chooser=edit?`<div class="ss-head">
        <label>Prohlédnout variantu<select data-shift-choice>
          ${data.plans.map(p=>`<option value="${esc(p.id)}" ${p===current?'selected':''}>${esc(p.name)}${p===current?' · aktuální':''}</option>`).join('')}
        </select></label>
        <button data-shift-apply type="button" class="primary" disabled>${ic('check')} Použít rozvrh</button>
      </div>`:''
    root.innerHTML=css+`<div class="ss-view stack">
       <div class="between"><b>Plán od 1. 6. 2028 · šest křesel</b>
         ${edit?`<span class="small muted">Uložená varianta · ${esc(current.name)}</span>`:''}</div>
       ${chooser}
       <div class="stack" data-shift-preview>${preview(current,true)}</div>
    </div>`
    if(!edit)return
    const picker=root.querySelector('[data-shift-choice]')
    const apply=root.querySelector('[data-shift-apply]')
    let selected=current
    picker.onchange=()=>{
      selected=data.plans.find(p=>p.id===picker.value)||current
      apply.disabled=selected===current
      root.querySelector('[data-shift-preview]').innerHTML=preview(selected,selected===current)
    }
    apply.onclick=()=>{
      if(selected===current)return
      const next=selected
      modal('Změnit plán směn?',`<form id="act" class="stack">
        <p>Dosavadní plán <b>${esc(current.name)}</b> nahradí varianta <b>${esc(next.name)}</b>.
        Změna se projeví v rozvrhu a výpočtech pro šest křesel. Docházka a sjednané návštěvy zůstanou beze změny.</p>
        ${next.gap?`<div class="note">Po dobu ${hours(next.gap)} týdně bude potřeba čtvrtá asistentka.</div>`:''}
        <div class="error" role="alert" id="err"></div>
        <div class="between"><button type="button" data-shift-back>Zpět</button>
        <button type="submit" class="primary">Uložit rozvrh</button></div>
      </form>`)
      $('act').querySelector('[data-shift-back]').onclick=()=>$('dlg').close()
      processForm(async (_,form)=>{
        if(await save({choice:next.id})&&form===$('act'))$('dlg').close()
      })
    }
  }
  return {draw}
})()
