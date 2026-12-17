// EAN values are identifiers. Never coerce the whole code to a number.
const stockScan=(()=>{
  function valid(code){
    if(typeof code!=='string'||! /^(?:[0-9]{8}|[0-9]{13})$/.test(code)||/^(.)\1+$/.test(code))return false
    let total=0
    for(let i=code.length-1, weight=1;i>=0;i--,weight=4-weight)total+=Number(code[i])*weight
    return total%10===0
  }
  const preference='clinic.ean.camera'
  const fallback='Zkuste načíst fotku nebo zadejte číslo ručně.'
  const aim='Zaměřte celý kód. Pokud je rozmazaný, oddalte telefon nebo změňte kameru.'
  const many='V záběru je více kódů. Zaměřte jen jeden.'
  function savedCamera(){
    try{return localStorage.getItem(preference)}catch{return null}
  }
  // Labels are only available after permission. Do not guess from lens order or device IDs.
  function betterCamera(track,devices){
    const rear=/back|rear|environment|zadní|rück/i
    const otherLens=/ultra|0[.,]5|tele|macro|makro|depth|hloubk/i
    const front=/front|user|přední|selfie/i
    const label=track.label||''
    if(!otherLens.test(label)&&!front.test(label)&&track.getSettings?.().facingMode!=='user')return
    const options=devices.filter(d=>rear.test(d.label)&&!front.test(d.label)&&!otherLens.test(d.label))
    return (options.find(d=>/\b(main|1x|hlavní)\b/i.test(d.label))||options[0])?.deviceId
  }
  async function detector(){
    try{
      const api=window.BarcodeDetector
      if(!api)return null
      let formats=['ean_13','ean_8']
      if(api.getSupportedFormats){
        const supported=await api.getSupportedFormats()
        formats=formats.filter(f=>supported.includes(f))
      }
      return formats.length?new api({formats}):null
    }catch{return null}
  }
  async function read(active,source){
    if(active.detector){
      try{
        const results=await active.detector.detect(source)
        const codes=results.map(x=>x.rawValue).filter(valid)
        if(codes.length||active.skips++%3!==0)return new Set(codes)
      }catch{active.detector=null}
    }
    // Some mobile browsers expose BarcodeDetector but silently return no EAN results.
    if(active.events.signal.aborted)return new Set()
    const codes=await window.clinicReadEAN(source)
    return new Set(codes.filter(valid))
  }
  function mount(container,onValid){
    const root=document.createElement('div')
    root.className='eanScan'
    root.innerHTML=`
      <div class="eanScanBar">
        <label><span>Čárový kód EAN</span>
          <input data-scan-input type="text" inputmode="numeric" enterkeyhint="search" autocomplete="off" spellcheck="false" placeholder="Zadejte EAN">
        </label>
        <div class="eanScanActions">
          <button type="button" data-scan-submit>
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>Vyhledat
          </button>
          <button type="button" data-scan-camera aria-pressed="false">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h2l2-3h6l2 3h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/></svg>
            <span>Kamerou</span>
          </button>
          <button type="button" data-scan-photo>
            <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="9" cy="9" r="2"/><path d="m4 19 6-6 3 3 4-5 4 5"/></svg>Z fotky
          </button>
          <input data-scan-file type="file" accept="image/*" hidden>
        </div>
      </div>
      <p class="eanScanHint" role="status" aria-live="polite" aria-atomic="true"></p>
      <div class="eanTools" hidden>
        <label>Kamera<select data-scan-device></select></label>
        <button type="button" data-scan-torch aria-pressed="false" hidden>Přisvítit</button>
      </div>
      <div class="eanScanFrame" hidden><video muted playsinline aria-label="Náhled čárového kódu"></video></div>`
    container.replaceChildren(root)
    const input=root.querySelector('[data-scan-input]')
    const find=root.querySelector('[data-scan-submit]')
    const camera=root.querySelector('[data-scan-camera]')
    const label=camera.querySelector('span')
    const file=root.querySelector('[data-scan-file]')
    const tools=root.querySelector('.eanTools')
    const select=root.querySelector('[data-scan-device]')
    const torch=root.querySelector('[data-scan-torch]')
    const frame=root.querySelector('.eanScanFrame')
    const video=root.querySelector('video')
    const hint=root.querySelector('.eanScanHint')
    const intro='EAN-8 nebo EAN-13. Snímky zůstávají v zařízení.'
    let session=null
    function say(text,error=false){
      hint.textContent=text
      hint.classList.toggle('eanScanError',error)
    }
    say(intro)
    function release(stream){
      if(stream)for(const track of stream.getTracks())track.stop()
    }
    function stop(text=intro,error=false){
      const current=session
      if(!current)return
      session=null
      clearTimeout(current.deadline)
      clearTimeout(current.next)
      current.watch.disconnect()
      current.events.abort()
      release(current.stream)
      video.pause()
      video.srcObject=null
      frame.hidden=tools.hidden=torch.hidden=true
      torch.setAttribute('aria-pressed','false')
      camera.setAttribute('aria-pressed','false')
      label.textContent='Kamerou'
      say(text,error)
    }
    function visible(){
      return root.isConnected&&!document.hidden&&!root.closest('[hidden],dialog:not([open])')&&
        (!document.querySelector('dialog[open]')||root.closest('dialog[open]'))
    }
    function current(active){
      if(session!==active)return false
      if(!visible()||!root.getClientRects().length){stop();return false}
      return true
    }
    function begin(){
      stop()
      const active=session={skips:0,events:new AbortController(),watch:new MutationObserver(()=>{
        if(session===active&&!visible())stop()
      })}
      active.watch.observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','open']})
      const options={signal:active.events.signal}
      window.addEventListener('pagehide',()=>stop(),options)
      document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()},options)
      document.addEventListener('keydown',e=>{if(e.key==='Escape')stop('Čtení bylo zastaveno.')},options)
      active.deadline=setTimeout(()=>stop('Čas pro načtení vypršel. Zkuste to znovu.'),90000)
      input.removeAttribute('aria-invalid')
      input.value=''
      return active
    }
    function submit(){
      stop()
      if(!root.isConnected)return
      const value=input.value.trim()
      if(!valid(value)){
        input.setAttribute('aria-invalid','true')
        say(!value?'Nejprve načtěte nebo zadejte kód.':
          /^(?:[0-9]{8}|[0-9]{13})$/.test(value)?'Neplatný EAN. Zkontrolujte číslice na obalu.':
          'EAN musí obsahovat 8 nebo 13 číslic.',true)
        input.focus()
        input.select()
        return
      }
      input.removeAttribute('aria-invalid')
      input.value=value
      if(document.activeElement===input)input.select()
      say('Načten kód '+value+'.')
      onValid(value)
    }
    function accept(codes){
      if(codes.size===1){
        input.value=codes.values().next().value
        submit()
        return true
      }
      if(codes.size>1)say(many,true)
      return false
    }
    async function photo(){
      const imageFile=file.files[0]
      file.value=''
      if(!imageFile||!root.isConnected)return
      const active=begin()
      say('Čtu čárový kód z fotky…')
      const url=URL.createObjectURL(imageFile)
      let codes
      try{
        const image=new Image()
        image.src=url
        await image.decode()
        active.detector=await detector()
        if(!current(active))return
        codes=await read(active,image)
      }catch{
        if(current(active))stop('Fotku se nepodařilo přečíst. Zkuste ostrý snímek ve formátu JPEG nebo PNG.',true)
        return
      }finally{URL.revokeObjectURL(url)}
      if(!current(active))return
      if(!accept(codes))stop(codes.size?many:'EAN na fotce nerozpoznán. Vyfoťte zblízka celý kód i s bílými okraji.',true)
    }
    async function scan(active){
      if(!current(active))return
      if(video.readyState>=2){
        let codes
        try{codes=await read(active,video)}
        catch{
          if(current(active))stop('Čtečku se nepodařilo spustit. '+fallback,true)
          return
        }
        if(!current(active)||accept(codes))return
      }
      active.next=setTimeout(()=>scan(active),200)
    }
    async function start(id=savedCamera(),manual=false){
      if(!visible())return
      if(!window.isSecureContext){say('Kamera vyžaduje zabezpečené připojení HTTPS. '+fallback,true);return}
      const media=navigator.mediaDevices
      if(!media?.getUserMedia){say('Živá kamera není v tomto prohlížeči dostupná. '+fallback,true);return}
      const active=begin()
      camera.setAttribute('aria-pressed','true')
      label.textContent='Zastavit'
      say('Spouštím kameru…')
      try{
        // Release the previous track before switching. iOS permits only one active lens.
        const attempts=[{facingMode:{exact:'environment'}},{facingMode:{ideal:'environment'}}]
        if(id)attempts.unshift({deviceId:{exact:id}})
        let preferred=false
        for(const request of attempts){
          let stream
          try{
            stream=await media.getUserMedia({video:{...request,width:{ideal:1920},height:{ideal:1080}},audio:false})
          }catch(e){
            if(!current(active))return
            if(['NotAllowedError','SecurityError'].includes(e.name)||request===attempts[attempts.length-1])throw e
            if(request.deviceId)try{localStorage.removeItem(preference)}catch{}
            continue
          }
          if(!current(active)){release(stream);return}
          active.stream=stream
          preferred=!!request.deviceId
          break
        }
        const track=active.stream.getVideoTracks()[0]
        const selected=track.getSettings?.().deviceId
        track.addEventListener('ended',()=>stop('Kamera se odpojila. '+fallback,true),{signal:active.events.signal})
        let devices=[]
        try{devices=(await media.enumerateDevices()).filter(d=>d.kind==='videoinput'&&d.deviceId)}catch{}
        if(!current(active))return
        const better=!preferred&&!manual&&betterCamera(track,devices)
        if(better&&better!==selected&&better!==id)return start(better)
        select.replaceChildren()
        devices.forEach((d,i)=>select.add(new Option(d.label||'Kamera '+(i+1),d.deviceId)))
        const live=selected||(preferred?id:'')||devices.find(d=>d.label&&d.label===track.label)?.deviceId||''
        select.value=live
        if(select.selectedIndex<0)select.add(new Option(track.label||'Aktuální kamera','',true,true),0)
        select.disabled=select.options.length<2
        let capabilities={}
        try{capabilities=track.getCapabilities()||{}}catch{}
        if(capabilities.focusMode?.includes('continuous')){
          try{await track.applyConstraints({advanced:[{focusMode:'continuous'}]})}catch{}
          if(!current(active))return
        }
        torch.hidden=Array.isArray(capabilities.torch)?!capabilities.torch.includes(true):!capabilities.torch
        torch.disabled=false
        tools.hidden=select.disabled&&torch.hidden
        video.muted=true
        video.srcObject=active.stream
        frame.hidden=false
        await video.play()
        if(!current(active))return
        if(manual&&preferred&&live===id)try{localStorage.setItem(preference,id)}catch{}
        say((manual&&!preferred?'Vybraná kamera není dostupná. ':'')+aim)
        if(frame.getBoundingClientRect().bottom>window.innerHeight)root.scrollIntoView({block:'center'})
        active.detector=await detector()
      }catch(e){
        if(!current(active))return
        const message=e.name==='NotAllowedError'?'Povolte kameru v nastavení webu a telefonu. ':
          e.name==='NotReadableError'?'Kamera je obsazená. Zavřete ostatní aplikace, které ji používají. ':
          'Kameru se nepodařilo spustit. '
        stop(message+fallback,true)
        return
      }
      scan(active)
    }
    select.addEventListener('change',()=>start(select.value,true))
    torch.addEventListener('click',async()=>{
      const active=session
      if(!active?.stream)return
      const on=torch.getAttribute('aria-pressed')!=='true'
      torch.disabled=true
      try{
        await active.stream.getVideoTracks()[0].applyConstraints({advanced:[{torch:on}]})
        if(current(active))torch.setAttribute('aria-pressed',String(on))
      }catch{if(current(active))say('Přisvícení se nepodařilo změnit. Zkuste více okolního světla.',true)}
      finally{if(session===active)torch.disabled=false}
    })
    root.querySelector('[data-scan-photo]').addEventListener('click',()=>{stop();file.click()})
    file.addEventListener('change',photo)
    input.addEventListener('input',()=>{
      input.removeAttribute('aria-invalid')
      if(session)stop()
      say(intro)
    })
    input.addEventListener('focus',()=>{if(valid(input.value))input.select()})
    input.addEventListener('keydown',e=>{
      if(e.key==='Enter'&&!e.isComposing){
        e.preventDefault()
        if(!e.repeat)submit()
      }
    })
    find.addEventListener('click',submit)
    camera.addEventListener('click',()=>session?stop('Čtení bylo zastaveno.'):start())
    return ()=>{stop();root.remove()}
  }
  return {valid,mount}
})()
