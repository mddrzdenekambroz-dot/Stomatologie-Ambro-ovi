// Only send a small JPEG rendered by the browser. The original stays on the device.
const opPhoto=(()=>{
 const prefix='data:image/jpeg;base64,'
 const previewLimit=prefix.length+4*Math.floor(40*1024/3)
 async function read(file){
  if(!(file instanceof File)||!/^image\/(jpeg|png|webp|heic|heif|avif)$/i.test(file.type))
   throw Error('Vyberte fotografii, například ve formátu JPEG nebo PNG.')
  if(file.size>15*1024*1024)throw Error('Vyberte fotografii o velikosti do 15 MB.')
  const image=new Image(),url=URL.createObjectURL(file)
  try{
   image.src=url
   try{await image.decode()}catch{throw Error('Tento snímek nelze otevřít. Zkuste JPEG nebo PNG.')}
   const w=image.naturalWidth,h=image.naturalHeight
   if(!w||!h||w*h>50000000)throw Error('Vyberte snímek s menším rozlišením.')
   const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d')
   if(!ctx)throw Error('V tomto zařízení se nepodařilo připravit fotku.')
   for(const [side,quality] of [[960,.81],[800,.72],[640,.66],[512,.58],[384,.46],[256,.4]]){
    const scale=Math.min(1,side/Math.max(w,h))
    canvas.width=Math.max(1,Math.round(w*scale))
    canvas.height=Math.max(1,Math.round(h*scale))
    ctx.fillStyle='#fff'
    ctx.fillRect(0,0,canvas.width,canvas.height)
    ctx.drawImage(image,0,0,canvas.width,canvas.height)
    const data=canvas.toDataURL('image/jpeg',quality)
    if(data.startsWith(prefix)&&data.length<=previewLimit)return data
   }
   throw Error('Snímek se nepodařilo zmenšit. Vyberte jinou fotku.')
  }finally{URL.revokeObjectURL(url)}
 }
 function show(id){
  if(!Number.isSafeInteger(id)||id<1)return
  modal('Fotografie k záznamu','<p class="small" role="status">Načítám fotografii…</p>')
  const line=$('dlg').querySelector('[role=status]'),image=new Image()
  image.alt='Fotografie připojená k záznamu'
  image.style.cssText='display:block;width:100%;max-height:70vh;object-fit:contain;margin-top:12px;border-radius:10px'
  image.onload=()=>line.replaceWith(image)
  image.onerror=()=>{line.textContent='Fotku se nepodařilo načíst. Obnovte seznam a ověřte, že je stále dostupná.'}
  image.src='/api/work-photo?id='+id
 }
 return {read,show}
})()
