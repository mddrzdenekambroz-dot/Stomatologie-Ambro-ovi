const icons={"user-round-plus": "<path d=\"M2 21a8 8 0 0 1 13.292-6\" />\n  <circle cx=\"10\" cy=\"8\" r=\"5\" />\n  <path d=\"M19 16v6\" />\n  <path d=\"M22 19h-6\" />", "smartphone": "<rect x=\"6\" y=\"2\" width=\"12\" height=\"20\" rx=\"2\" ry=\"2\" />\n  <path d=\"M12 18h.01\" />", "code": "<path d=\"m16 18 6-6-6-6\" />\n  <path d=\"m8 6-6 6 6 6\" />", "settings": "<path d=\"M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915\" />\n  <circle cx=\"12\" cy=\"12\" r=\"3\" />", "chevron-up": "<path d=\"m18 15-6-6-6 6\" />", "circle-check": "<circle cx=\"12\" cy=\"12\" r=\"10\" />\n  <path d=\"m16 9-5.5 5.5L8 12\" />", "clipboard-list": "<rect width=\"8\" height=\"4\" x=\"8\" y=\"2\" rx=\"1\" ry=\"1\" />\n  <path d=\"M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2\" />\n  <path d=\"M12 11h4\" />\n  <path d=\"M12 16h4\" />\n  <path d=\"M8 11h.01\" />\n  <path d=\"M8 16h.01\" />", "stethoscope": "<path d=\"M11 2v2\" />\n  <path d=\"M5 2v2\" />\n  <path d=\"M5 3H4a2 2 0 0 0-2 2v4a6 6 0 0 0 12 0V5a2 2 0 0 0-2-2h-1\" />\n  <path d=\"M8 15a6 6 0 0 0 12 0v-3\" />\n  <circle cx=\"20\" cy=\"10\" r=\"2\" />", "eye": "<path d=\"M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0\" />\n  <circle cx=\"12\" cy=\"12\" r=\"3\" />", "package": "<path d=\"M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z\" />\n  <path d=\"M12 22V12\" />\n  <polyline points=\"3.29 7 12 12 20.71 7\" />\n  <path d=\"m7.5 4.27 9 5.15\" />", "external-link": "<path d=\"M15 3h6v6\" />\n  <path d=\"M10 14 21 3\" />\n  <path d=\"M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6\" />", "book-open": "<path d=\"M12 5v16\" />\n  <path d=\"M20.001 19A2 2 0 0 0 22 17V5a2 2 0 0 0-1.999-2L16 3.002A5 5 0 0 0 12 5a5 5 0 0 0-4-2H4a2 2 0 0 0-2 2v12a2 2 0 0 0 1.999 2H8a5 5 0 0 1 4 2 5 5 0 0 1 4-2z\" />", "mail": "<path d=\"m22 7-8.991 5.727a2 2 0 0 1-2.009 0L2 7\" />\n  <rect x=\"2\" y=\"4\" width=\"20\" height=\"16\" rx=\"2\" />", "chevron-left": "<path d=\"m15 18-6-6 6-6\" />", "building-2": "<path d=\"M10 12h4\" />\n  <path d=\"M10 8h4\" />\n  <path d=\"M14 21v-3a2 2 0 0 0-4 0v3\" />\n  <path d=\"M6 10H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-2\" />\n  <path d=\"M6 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16\" />", "calendar-off": "<path d=\"M16 2v3\" />\n  <path d=\"m2 2 20 20\" />\n  <path d=\"M21 9h-5.5\" />\n  <path d=\"M3 9h6\" />\n  <path d=\"M3.586 3.586A2 2 0 0 0 3 5v14a2 2 0 0 0 2 2h14a2 2 0 0 0 1.414-.586\" />\n  <path d=\"M8.656 3H19a2 2 0 0 1 2 2v10.344\" />", "history": "<path d=\"M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8\" />\n  <path d=\"M3 3v5h5\" />\n  <path d=\"M12 7v5l4 2\" />", "radio": "<path d=\"M16.247 7.761a6 6 0 0 1 0 8.478\" />\n  <path d=\"M19.075 4.933a10 10 0 0 1 0 14.134\" />\n  <path d=\"M4.925 19.067a10 10 0 0 1 0-14.134\" />\n  <path d=\"M7.753 16.239a6 6 0 0 1 0-8.478\" />\n  <circle cx=\"12\" cy=\"12\" r=\"2\" />", "bell-plus": "<path d=\"M10.268 21a2 2 0 0 0 3.464 0\" />\n  <path d=\"M15 8h6\" />\n  <path d=\"M18 5v6\" />\n  <path d=\"M20.002 14.464a9 9 0 0 0 .738.863A1 1 0 0 1 20 17H4a1 1 0 0 1-.74-1.673C4.59 13.956 6 12.499 6 8a6 6 0 0 1 8.75-5.332\" />", "arrow-right": "<path d=\"M5 12h14\" />\n  <path d=\"m12 5 7 7-7 7\" />", "chevron-right": "<path d=\"m9 18 6-6-6-6\" />", "list": "<path d=\"M3 5h.01\" />\n  <path d=\"M3 12h.01\" />\n  <path d=\"M3 19h.01\" />\n  <path d=\"M8 5h13\" />\n  <path d=\"M8 12h13\" />\n  <path d=\"M8 19h13\" />", "plus": "<path d=\"M5 12h14\" />\n  <path d=\"M12 5v14\" />", "calendar-clock": "<path d=\"M16 2v3\" />\n  <path d=\"M17 15.5v1.7l1 .625\" />\n  <path d=\"M21 8.936V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h3.935\" />\n  <path d=\"M3 9h9.873\" />\n  <path d=\"M8 2v3\" />\n  <circle cx=\"17\" cy=\"17\" r=\"5\" />", "inbox": "<polyline points=\"22 12 16 12 14 15 10 15 8 12 2 12\" />\n  <path d=\"M5.45 5.11 2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11\" />", "video": "<path d=\"m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5\" />\n  <rect x=\"2\" y=\"6\" width=\"14\" height=\"12\" rx=\"2\" />", "square-pen": "<path d=\"M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7\" />\n  <path d=\"M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853.505l-2.873.84a.5.5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z\" />", "grid": "<rect width=\"18\" height=\"18\" x=\"3\" y=\"3\" rx=\"2\" />\n  <path d=\"M3 9h18\" />\n  <path d=\"M3 15h18\" />\n  <path d=\"M9 3v18\" />\n  <path d=\"M15 3v18\" />", "arrow-up-right": "<path d=\"M7 7h10v10\" />\n  <path d=\"M7 17 17 7\" />", "user-round-cog": "<path d=\"m14.305 19.53.923-.382\" />\n  <path d=\"m15.228 16.852-.923-.383\" />\n  <path d=\"m16.852 15.228-.383-.923\" />\n  <path d=\"m16.852 20.772-.383.924\" />\n  <path d=\"m19.148 15.228.383-.923\" />\n  <path d=\"m19.53 21.696-.382-.924\" />\n  <path d=\"M2 21a8 8 0 0 1 10.434-7.62\" />\n  <path d=\"m20.772 16.852.924-.383\" />\n  <path d=\"m20.772 19.148.924.383\" />\n  <circle cx=\"10\" cy=\"8\" r=\"5\" />\n  <circle cx=\"18\" cy=\"18\" r=\"3\" />", "messages-square": "<path d=\"M16 10a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 14.286V4a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z\" />\n  <path d=\"M20 9a2 2 0 0 1 2 2v10.286a.71.71 0 0 1-1.212.502l-2.202-2.202A2 2 0 0 0 17.172 19H10a2 2 0 0 1-2-2v-1\" />", "form": "<path d=\"M4 14h6\" />\n  <path d=\"M4 2h10\" />\n  <rect x=\"4\" y=\"18\" width=\"16\" height=\"4\" rx=\"1\" />\n  <rect x=\"4\" y=\"6\" width=\"16\" height=\"4\" rx=\"1\" />", "pin": "<path d=\"M12 17v5\" />\n  <path d=\"M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V7a1 1 0 0 1 1-1 2 2 0 0 0 0-4H8a2 2 0 0 0 0 4 1 1 0 0 1 1 1z\" />", "bell": "<path d=\"M10.268 21a2 2 0 0 0 3.464 0\" />\n  <path d=\"M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326\" />", "calendar-days": "<path d=\"M8 2v3\" />\n  <path d=\"M16 2v3\" />\n  <rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\" />\n  <path d=\"M3 9h18\" />\n  <path d=\"M8 13h.01\" />\n  <path d=\"M12 13h.01\" />\n  <path d=\"M16 13h.01\" />\n  <path d=\"M8 17h.01\" />\n  <path d=\"M12 17h.01\" />\n  <path d=\"M16 17h.01\" />", "log-out": "<path d=\"m16 17 5-5-5-5\" />\n  <path d=\"M21 12H9\" />\n  <path d=\"M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4\" />", "focus": "<circle cx=\"12\" cy=\"12\" r=\"3\" />\n  <path d=\"M3 7V5a2 2 0 0 1 2-2h2\" />\n  <path d=\"M17 3h2a2 2 0 0 1 2 2v2\" />\n  <path d=\"M21 17v2a2 2 0 0 1-2 2h-2\" />\n  <path d=\"M7 21H5a2 2 0 0 1-2-2v-2\" />", "text": "<path d=\"M21 5H3\" />\n  <path d=\"M15 12H3\" />\n  <path d=\"M17 19H3\" />", "minus": "<path d=\"M5 12h14\" />", "group": "<path d=\"M3 7V5c0-1.1.9-2 2-2h2\" />\n  <path d=\"M17 3h2c1.1 0 2 .9 2 2v2\" />\n  <path d=\"M21 17v2c0 1.1-.9 2-2 2h-2\" />\n  <path d=\"M7 21H5c-1.1 0-2-.9-2-2v-2\" />\n  <rect width=\"7\" height=\"5\" x=\"7\" y=\"7\" rx=\"1\" />\n  <rect width=\"7\" height=\"5\" x=\"10\" y=\"12\" rx=\"1\" />", "log-in": "<path d=\"m10 17 5-5-5-5\" />\n  <path d=\"M15 12H3\" />\n  <path d=\"M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4\" />", "pill": "<path d=\"m10.5 20.5 10-10a4.95 4.95 0 1 0-7-7l-10 10a4.95 4.95 0 1 0 7 7\" />\n  <path d=\"m8.5 8.5 7 7\" />", "copy": "<rect width=\"14\" height=\"14\" x=\"8\" y=\"8\" rx=\"2\" ry=\"2\" />\n  <path d=\"M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2\" />", "calendar-range": "<rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\" />\n  <path d=\"M16 2v3\" />\n  <path d=\"M3 9h18\" />\n  <path d=\"M8 2v3\" />\n  <path d=\"M17 13h-6\" />\n  <path d=\"M13 17H7\" />\n  <path d=\"M7 13h.01\" />\n  <path d=\"M17 17h.01\" />", "users": "<path d=\"M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2\" />\n  <path d=\"M16 3.128a4 4 0 0 1 0 7.744\" />\n  <path d=\"M22 21v-2a4 4 0 0 0-3-3.87\" />\n  <circle cx=\"9\" cy=\"7\" r=\"4\" />", "scan-barcode": "<path d=\"M3 7V5a2 2 0 0 1 2-2h2\" />\n  <path d=\"M17 3h2a2 2 0 0 1 2 2v2\" />\n  <path d=\"M21 17v2a2 2 0 0 1-2 2h-2\" />\n  <path d=\"M7 21H5a2 2 0 0 1-2-2v-2\" />\n  <path d=\"M8 7v10\" />\n  <path d=\"M12 7v10\" />\n  <path d=\"M17 7v10\" />", "user": "<path d=\"M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2\" />\n  <circle cx=\"12\" cy=\"7\" r=\"4\" />", "x": "<path d=\"M18 6 6 18\" />\n  <path d=\"m6 6 12 12\" />", "search": "<path d=\"m21 21-4.34-4.34\" />\n  <circle cx=\"11\" cy=\"11\" r=\"8\" />", "key-round": "<path d=\"M2.586 17.414A2 2 0 0 0 2 18.828V21a1 1 0 0 0 1 1h3a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h1a1 1 0 0 0 1-1v-1a1 1 0 0 1 1-1h.172a2 2 0 0 0 1.414-.586l.814-.814a6.5 6.5 0 1 0-4-4z\" />\n  <circle cx=\"16.5\" cy=\"7.5\" r=\".5\" fill=\"currentColor\" />", "utensils": "<path d=\"M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2\" />\n  <path d=\"M7 2v20\" />\n  <path d=\"M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2zm0 0v7\" />", "arrow-left": "<path d=\"m12 19-7-7 7-7\" />\n  <path d=\"M19 12H5\" />", "download": "<path d=\"M12 15V3\" />\n  <path d=\"M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4\" />\n  <path d=\"m7 10 5 5 5-5\" />", "eye-off": "<path d=\"M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.8 10.8 0 0 1-1.444 2.49\" />\n  <path d=\"M14.084 14.158a3 3 0 0 1-4.242-4.242\" />\n  <path d=\"M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143\" />\n  <path d=\"m2 2 20 20\" />", "send": "<path d=\"M10.03 15.76a3 3 0 0 0-1.8-1.8l-5.71-2.08a1 1 0 0 1 .1-1.8l17-7a1 1 0 0 1 1.3 1.3l-7 17a1 1 0 0 1-1.86-.04z\" />\n  <path d=\"M20.7 3.3 9.34 14.66\" />", "circle": "<circle cx=\"12\" cy=\"12\" r=\"10\" />", "edit": "<path d=\"M12 3H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7\" />\n  <path d=\"M18.375 2.625a1 1 0 0 1 3 3l-9.013 9.014a2 2 0 0 1-.853.505l-2.873.84a.5.5 0 0 1-.62-.62l.84-2.873a2 2 0 0 1 .506-.852z\" />", "list-checks": "<path d=\"M13 5h8\" />\n  <path d=\"M13 12h8\" />\n  <path d=\"M13 19h8\" />\n  <path d=\"m3 17 2 2 4-4\" />\n  <path d=\"m3 7 2 2 4-4\" />", "calendar-check": "<path d=\"M8 2v3\" />\n  <path d=\"M16 2v3\" />\n  <rect x=\"3\" y=\"3\" width=\"18\" height=\"18\" rx=\"2\" />\n  <path d=\"M3 9h18\" />\n  <path d=\"m9 15 2 2 4-4\" />", "refresh-cw": "<path d=\"M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8\" />\n  <path d=\"M21 3v5h-5\" />\n  <path d=\"M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16\" />\n  <path d=\"M8 16H3v5\" />", "check": "<path d=\"M20 6 9 17l-5-5\" />", "pencil": "<path d=\"M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z\" />\n  <path d=\"m15 5 4 4\" />", "layout-dashboard": "<rect width=\"7\" height=\"9\" x=\"3\" y=\"3\" rx=\"1\" />\n  <rect width=\"7\" height=\"5\" x=\"14\" y=\"3\" rx=\"1\" />\n  <rect width=\"7\" height=\"9\" x=\"14\" y=\"12\" rx=\"1\" />\n  <rect width=\"7\" height=\"5\" x=\"3\" y=\"16\" rx=\"1\" />", "arrow-down": "<path d=\"M12 5v14\" />\n  <path d=\"m19 12-7 7-7-7\" />", "repeat": "<path d=\"m17 2 4 4-4 4\" />\n  <path d=\"M3 11v-1a4 4 0 0 1 4-4h14\" />\n  <path d=\"m7 22-4-4 4-4\" />\n  <path d=\"M21 13v1a4 4 0 0 1-4 4H3\" />", "shield-check": "<path d=\"M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z\" />\n  <path d=\"m9 12 2 2 4-4\" />"};
// EAN values are identifiers. Never coerce the whole code to a number.
const stockScan=(()=>{
  function valid(code){
    if(typeof code!=='string'||! /^(?:[0-9]{8}|[0-9]{13})$/.test(code)||/^(.)\1+$/.test(code))return false
    let total=0
    for(let i=code.length-1, weight=1;i>=0;i--,weight=4-weight)total+=Number(code[i])*weight
    return total%10===0
  }
  const fallback='Použijte čtečku nebo zadejte číslo ručně.'
  function mount(container,onValid){
    const root=document.createElement('div')
    root.className='eanScan'
    root.innerHTML=`
      <div class="eanScanBar">
        <label><span>Čárový kód EAN</span>
          <input data-scan-input type="text" inputmode="numeric" enterkeyhint="search" autocomplete="off" spellcheck="false" placeholder="Načíst čtečkou nebo zadat číslo">
        </label>
        <div class="eanScanActions">
          <button type="button" data-scan-submit>
            <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/></svg>Vyhledat
          </button>
          <button type="button" data-scan-camera aria-pressed="false">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 7h2l2-3h6l2 3h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/></svg>
            <span>Kamerou</span>
          </button>
        </div>
      </div>
      <p class="eanScanHint" role="status" aria-live="polite" aria-atomic="true"></p>
      <div class="eanScanFrame" hidden><video muted playsinline aria-label="Náhled čárového kódu"></video></div>`
    container.replaceChildren(root)
    const input=root.querySelector('[data-scan-input]')
    const find=root.querySelector('[data-scan-submit]')
    const camera=root.querySelector('[data-scan-camera]')
    const label=camera.querySelector('span')
    const frame=root.querySelector('.eanScanFrame')
    const video=root.querySelector('video')
    const hint=root.querySelector('.eanScanHint')
    const intro='EAN-8 nebo EAN-13. Při použití čtečky klikněte do pole a načtěte kód.'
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
      frame.hidden=true
      camera.setAttribute('aria-pressed','false')
      label.textContent='Kamerou'
      say(text,error)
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
    function visible(){
      return root.isConnected&&!document.hidden&&!root.closest('[hidden],dialog:not([open])')
    }
    async function start(){
      if(session){stop('Kamera je vypnutá.');return}
      if(!visible())return
      if(!window.isSecureContext){say('Kamera vyžaduje zabezpečené připojení HTTPS. '+fallback,true);return}
      const Detector=window.BarcodeDetector
      if(!navigator.mediaDevices?.getUserMedia||!Detector){
        say('Tento prohlížeč nepodporuje skenování kamerou. '+fallback,true)
        return
      }
      const active=session={events:new AbortController(),watch:new MutationObserver(()=>{
        if(session===active&&!visible())stop()
      })}
      active.watch.observe(document.documentElement,{childList:true,subtree:true,attributes:true,attributeFilter:['hidden','open']})
      const options={signal:active.events.signal}
      window.addEventListener('pagehide',()=>stop(),options)
      document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()},options)
      document.addEventListener('keydown',e=>{if(e.key==='Escape')stop('Kamera je vypnutá.')},options)
      active.deadline=setTimeout(()=>stop('Čas pro načtení vypršel. Kameru můžete znovu zapnout.'),60000)
      camera.setAttribute('aria-pressed','true')
      label.textContent='Zastavit'
      say('Spouštím kameru…')
      let detector,formats=['ean_13','ean_8']
      try{
        if(typeof Detector.getSupportedFormats==='function'){
          const supported=await Detector.getSupportedFormats()
          if(session!==active)return
          formats=formats.filter(f=>supported.includes(f))
        }
        if(!formats.length)throw Error()
        detector=new Detector({formats})
      }catch{
        if(session===active)stop('Prohlížeč neumí rozpoznat kódy EAN. '+fallback,true)
        return
      }
      try{
        const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'},width:{ideal:1280}},audio:false})
        if(session!==active||!visible()){release(stream);if(session===active)stop();return}
        active.stream=stream
        for(const track of stream.getTracks()){
          track.addEventListener('ended',()=>stop('Kamera se odpojila. '+fallback,true),options)
        }
        video.muted=true
        video.srcObject=stream
        frame.hidden=false
        await video.play()
      }catch(e){
        if(session===active)stop((e.name==='NotAllowedError'?'Přístup ke kameře je zakázán. ':'Kameru se nepodařilo spustit. ')+fallback,true)
        return
      }
      if(session!==active)return
      const support=formats.length===2?'':formats[0]==='ean_13'?'Kamera podporuje jen EAN-13. ':'Kamera podporuje jen EAN-8. '
      say(support+'Zaměřte kód na obalu. Snímky zůstávají v zařízení.')
      async function scan(){
        if(session!==active)return
        if(!visible()||!root.getClientRects().length){stop();return}
        if(video.readyState>=2){
          let found
          try{found=await detector.detect(video)}
          catch{if(session===active)stop('Kód se nepodařilo přečíst. '+fallback,true);return}
          if(session!==active)return
          if(!visible()){stop();return}
          const matches=new Set(found.filter(x=>valid(x.rawValue)).map(x=>x.rawValue))
          if(matches.size===1){
            input.value=matches.values().next().value
            submit()
            return
          }
          if(matches.size>1)say('Přibližte kameru tak, aby byl v záběru jediný kód.')
        }
        active.next=setTimeout(scan,200)
      }
      scan()
    }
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
    camera.addEventListener('click',start)
    return ()=>{stop();root.remove()}
  }
  return {valid,mount}
})()
