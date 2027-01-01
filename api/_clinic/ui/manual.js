// Only the authenticated response contains the clinic's handbook.
const staffManual=(()=>{
 const normalize=s=>s.toLocaleLowerCase('cs').normalize('NFD').replace(/\p{M}/gu,'')
 function block(b){
  if(b.type==='image'&&/^[a-zA-Z0-9+/]+={0,2}$/.test(b.jpeg)){
   return `<button type="button" class="mn-picture" aria-pressed="false">
     <span>${ic('search')} Zvětšit obrázek</span>
     <span class="mn-frame"><img src="data:image/jpeg;base64,${b.jpeg}" alt="${esc(b.text)}"></span>
    </button>`
  }
  if(b.type==='heading')return `<h3>${esc(b.text)}</h3>`
  if(b.type==='note')return `<div class="note">${esc(b.text)}</div>`
  if(b.type==='ul'||b.type==='ol'){
   const tag=b.type
   return `<${tag}>${b.items.map(t=>`<li>${esc(t)}</li>`).join('')}</${tag}>`
  }
  return `<p>${esc(b.text)}</p>`
 }
 async function open(site,head){
  const me=user.id
  site.innerHTML=head('Pracovní manuál','Postupy a pravidla pro tým ordinace.')+
   '<div id="manualReader"><p role="status">Načítám manuál…</p></div>'
  const root=$('manualReader')
  try{
   const {chapters}=await call('manual?user='+me)
   if(!root.isConnected||user?.id!==me)return
   if(!chapters?.length)throw Error('Pracovní manuál zatím není k dispozici.')
   const index=chapters.map(c=>normalize([c.group,c.title,...c.blocks.map(b=>b.items?.join(' ')||b.text)].join(' ')))
   root.innerHTML=`<aside class="card mn-index">
     <div class="between"><h2>${ic('book-open')} Obsah</h2><span id="manualCount" role="status"></span></div>
     <label class="mn-search">${ic('search')}<input id="manualSearch" type="search" aria-label="Hledat v manuálu" placeholder="Hledat v manuálu" autocomplete="off"></label>
     <nav id="manualChapters" aria-label="Kapitoly manuálu"></nav>
     <a class="btn mn-pdf" href="/manual.pdf" target="_blank" rel="noopener noreferrer">${ic('book-open')} Otevřít původní PDF</a>
    </aside>
    <article id="manualArticle" class="card" tabindex="-1" aria-labelledby="manualTitle"></article>`
   const article=$('manualArticle'),nav=$('manualChapters'),search=$('manualSearch')
   let current=0
   function show(i,focus){
    current=i
    for(const button of nav.querySelectorAll('button')){
     if(+button.dataset.chapter===i)button.setAttribute('aria-current','true')
     else button.removeAttribute('aria-current')
    }
    const c=chapters[i]
    if(!c){
     article.innerHTML='<h2 id="manualTitle">Nic jsme nenašli</h2><p>Zkuste jiné slovo nebo kratší výraz.</p>'
     return
    }
    article.innerHTML=`<div class="between mn-top"><span class="kicker">Kapitola ${i+1} z ${chapters.length}</span>
      <button class="plain" id="manualContents" type="button">${ic('list')} Obsah</button></div>
     <h2 id="manualTitle">${esc(c.title)}</h2>
     ${c.page?`<a class="mn-source" href="/manual.pdf#page=${Number(c.page)}" target="_blank" rel="noopener noreferrer">Strana ${Number(c.page)} v PDF ${ic('external-link')}</a>`:''}
     <div class="mn-text">${c.blocks.map(block).join('')}</div>
     ${chapters.length>1?`<div class="mn-pages between">
       <button type="button" data-step="-1" ${i===0?'disabled':''}>${ic('chevron-left')} Předchozí</button>
       <button type="button" data-step="1" ${i===chapters.length-1?'disabled':''}>Další ${ic('chevron-right')}</button>
      </div>`:''}`
    $('manualContents').onclick=()=>{search.focus({preventScroll:true});root.scrollIntoView()}
    if(focus){
     article.focus({preventScroll:true})
     article.scrollIntoView({block:'start'})
    }
   }
   function filter(){
    const words=normalize(search.value.trim()).split(/\s+/)
    const found=chapters.map((_,i)=>i).filter(i=>words.every(w=>index[i].includes(w)))
    $('manualCount').textContent=found.length+' / '+chapters.length
    nav.innerHTML=found.map((i,pos)=>{
     const group=chapters[i].group
     const label=group&&group!==chapters[found[pos-1]]?.group?`<h3>${esc(group)}</h3>`:''
     return label+`<button type="button" data-chapter="${i}"><span>${String(i+1).padStart(2,'0')}</span>${esc(chapters[i].title)}</button>`
    }).join('')
    show(found.includes(current)?current:found[0],false)
   }
   nav.onclick=e=>{
    const button=e.target.closest('button[data-chapter]')
    if(button)show(+button.dataset.chapter,true)
   }
   article.onclick=e=>{
    const picture=e.target.closest('.mn-picture')
    if(picture){
     const enlarged=picture.getAttribute('aria-pressed')!=='true'
     picture.setAttribute('aria-pressed',String(enlarged))
     picture.firstElementChild.innerHTML=ic('search')+(enlarged?' Zmenšit obrázek':' Zvětšit obrázek')
     return
    }
    const button=e.target.closest('button[data-step]')
    if(!button||button.disabled)return
    const next=current+Number(button.dataset.step)
    if(search.value){search.value='';filter()}
    show(next,true)
    nav.querySelector('[aria-current]')?.scrollIntoView({block:'nearest'})
    article.scrollIntoView({block:'start'})
   }
   search.oninput=filter
   filter()
  }catch(error){
   if(!root.isConnected)return
   root.innerHTML=`<div class="card stack"><p role="alert">${esc(error.message)}</p><button type="button">Načíst znovu</button></div>`
   root.querySelector('button').onclick=()=>open(site,head)
  }
 }
 return {open}
})()
