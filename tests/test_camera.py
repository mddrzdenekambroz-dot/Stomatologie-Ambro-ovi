"""Run with python -m unittest discover -s tests -p test_camera.py (Playwright, Chromium)."""
import shutil
import unittest
from pathlib import Path

from playwright.sync_api import sync_playwright

UI = Path(__file__).resolve().parents[1] / 'api' / '_clinic' / 'ui'
CAMERA = '[data-scan-camera]'
DEVICE = '[data-scan-device]'
TORCH = '[data-scan-torch]'

# The canvas supplies live video frames. Replace device discovery, capabilities
# and recognition to exercise camera lifecycle independently of image quality.
MOCK = """
const requests=[], tracks=[], constraints=[], scans=[]
const lenses={'front':'Přední kamera','wide':'Back Ultra Wide','main':'Back Camera'}
const canvas=document.createElement('canvas'), ctx=canvas.getContext('2d')
setInterval(()=>ctx.fillRect(0,0,10,10),40)
navigator.mediaDevices.enumerateDevices=async()=>Object.entries(lenses).map(
  ([deviceId,label])=>({kind:'videoinput',deviceId,label}))
navigator.mediaDevices.getUserMedia=async({video,audio})=>{
  requests.push(video)
  if(audio || tracks.some(track=>track.readyState==='live'))throw Error('Resources busy')
  const id=video.deviceId?.exact||'wide'
  if(!(id in lenses))throw new DOMException('Gone','NotFoundError')
  const stream=canvas.captureStream(20)
  const track=stream.getVideoTracks()[0]
  Object.defineProperty(track,'label',{value:lenses[id]})
  track.getSettings=()=>({deviceId:id})
  track.getCapabilities=()=>({focusMode:['continuous'],torch:true})
  track.applyConstraints=async opts=>constraints.push(opts.advanced[0])
  tracks.push(track)
  return stream
}
window.BarcodeDetector=undefined
window.clinicReadEAN=async()=>[]
stockScan.mount(document.querySelector('main'),code=>scans.push(code))
"""


class TestCamera(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        page = self.page = self.browser.new_page(viewport={'width': 340, 'height': 650})
        self.addCleanup(page.close)
        page.set_default_timeout(4000)
        page.route('https://clinic.test/', lambda r: r.fulfill(
            content_type='text/html', body='<main></main>'))
        page.goto('https://clinic.test/')
        for css in ['portal.css', 'scanner.css']:
            page.add_style_tag(path=UI / css)
        page.add_script_tag(path=UI / 'scan.js')
        page.add_script_tag(content=MOCK)

    def test_select_switch_remember_stop(self):
        p = self.page
        p.click(CAMERA)
        p.wait_for_function('document.querySelector("video").readyState>=2')
        self.assertEqual(p.evaluate('requests[0].facingMode.exact'), 'environment')
        self.assertEqual(p.input_value(DEVICE), 'main')
        self.assertEqual(p.evaluate('requests[1].deviceId.exact'), 'main')
        self.assertEqual(p.evaluate('constraints[0].focusMode'), 'continuous')
        self.assertTrue(p.evaluate('document.documentElement.scrollWidth <= innerWidth'))
        p.click(TORCH)
        self.assertTrue(p.evaluate('constraints.at(-1).torch'))
        p.select_option(DEVICE, 'wide')
        p.wait_for_function("localStorage.getItem('clinic.ean.camera')==='wide'")
        p.click(CAMERA)
        self.assertTrue(p.evaluate("tracks.every(t=>t.readyState==='ended')"))
        p.click(CAMERA)
        p.wait_for_selector('video:visible')
        self.assertEqual(p.evaluate('requests.at(-1).deviceId.exact'), 'wide')
        p.evaluate("document.querySelector('main').remove()")
        p.wait_for_function("tracks.every(t=>t.readyState==='ended')")

    def test_stale_selection_and_silent_native_detector(self):
        p = self.page
        p.evaluate("""() => {
            localStorage.setItem('clinic.ean.camera','missing')
            window.BarcodeDetector=class { async detect(){ return [] } }
            window.clinicReadEAN=async()=>['4006381333932','4006381333931']
        }""")
        p.click(CAMERA)
        p.wait_for_function('scans.length')
        self.assertEqual(p.evaluate('scans'), ['4006381333931'])
        self.assertIsNone(p.evaluate("localStorage.getItem('clinic.ean.camera')"))
        self.assertTrue(p.evaluate("tracks.every(t=>t.readyState==='ended')"))

    def test_ambiguous_then_single(self):
        p = self.page
        p.evaluate("window.clinicReadEAN=async()=>['96385074','4006381333931']")
        p.click(CAMERA)
        p.get_by_text('V záběru je více kódů.', exact=False).wait_for()
        self.assertEqual(p.evaluate('scans'), [])
        p.evaluate("window.clinicReadEAN=async()=>['96385074']")
        p.wait_for_function('scans.length')
        self.assertEqual(p.evaluate('scans'), ['96385074'])

    def test_stopped_before_permission(self):
        p = self.page
        p.evaluate("""() => {
          const open=navigator.mediaDevices.getUserMedia
          navigator.mediaDevices.getUserMedia=opts=>new Promise(resolve=>{
            window.grant=()=>resolve(open(opts))
          })
        }""")
        p.click(CAMERA)
        p.click(CAMERA)
        p.evaluate('grant()')
        p.wait_for_function("tracks.length && tracks[0].readyState==='ended'")
        self.assertFalse(p.is_visible('video'))

    def test_denial_then_manual(self):
        p = self.page
        p.evaluate("""() => { navigator.mediaDevices.getUserMedia=async()=>{
          throw new DOMException('Denied','NotAllowedError')
        }}""")
        p.click(CAMERA)
        p.get_by_text('Povolte kameru', exact=False).wait_for()
        field = p.locator('[data-scan-input]')
        field.fill('96385075')
        field.press('Enter')
        self.assertEqual(p.evaluate('scans'), [])
        field.fill('96385074')
        field.press('Enter')
        self.assertEqual(p.evaluate('scans'), ['96385074'])

    def test_real_ean13_live_and_still_without_barcode_detector(self):
        p = self.page
        p.add_script_tag(path=UI / 'ean-reader.js')
        # 4006381333931, EAN-13, including start, middle and end guards.
        p.evaluate("""() => {
          canvas.width=1280
          canvas.height=720
          const bars='101'+'0001101'+'0100111'+'0101111'+'0111101'+'0001001'+'0110011'
            +'01010'+'1000010'+'1000010'+'1000010'+'1110100'+'1000010'+'1100110'+'101'
          ctx.fillStyle='white'
          ctx.fillRect(0,0,canvas.width,canvas.height)
          ctx.translate(640,360)
          ctx.rotate(0.10)
          ctx.fillStyle='black'
          for(let i=0;i<bars.length;i++){
            if(bars[i]==='1')ctx.fillRect(-380+8*i,-125,8,250)
          }
          ctx.resetTransform()
        }""")
        p.click(CAMERA)
        p.wait_for_function('scans.length===1')
        self.assertTrue(p.evaluate("tracks.every(t=>t.readyState==='ended')"))
        p.evaluate("""async() => {
          const jpeg=await new Promise(r=>canvas.toBlob(r,'image/jpeg',0.75))
          const files=new DataTransfer()
          files.items.add(new File([jpeg],'ean.jpg',{type:jpeg.type}))
          const input=document.querySelector('[data-scan-file]')
          input.files=files.files
          input.dispatchEvent(new Event('change'))
        }""")
        p.wait_for_function('scans.length===2')
        self.assertEqual(p.evaluate('scans'), ['4006381333931'] * 2)
