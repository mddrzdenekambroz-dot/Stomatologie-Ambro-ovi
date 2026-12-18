"""Virtual time, in-memory responses and a blank browser. No portal or network."""
from pathlib import Path
import shutil
import unittest

from playwright.sync_api import sync_playwright


UI = Path(__file__).resolve().parents[1] / 'api' / '_clinic' / 'ui'


class RefreshTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        page = self.page = self.browser.new_page()
        self.addCleanup(page.close)
        page.clock.install(time='2026-03-01T10:00:00Z')
        page.clock.pause_at('2026-03-01T10:00:01Z')
        page.set_content('<button id="noticeSettings"></button><aside id="personalReminders"></aside><main id="site"></main>')
        page.add_script_tag(content="""
            const user={id:1}, $=id=>document.getElementById(id), ic=()=>'', esc=String
            const reads=[], pulses=[], settings=[]
            const response=data=>({ok:true,json:async()=>data})
            let feed={events:[],due:[]}
            window.fetch=async (path,opts)=>{
                if(path==='/api/presence'){
                    pulses.push(JSON.parse(opts.body))
                    return response({available:true,online:[1,2],typing:{},notices:feed})
                }
                settings.push(path)
                return response({events:[],prefs:{},devices:[]})
            }
            async function call(path){
                reads.push(path)
                return {me:1,rooms:[],tasks:[],people:[]}
            }
            function hide(hidden){
                Object.defineProperty(document,'hidden',{value:hidden,configurable:true})
                document.dispatchEvent(new Event('visibilitychange'))
            }
            function network(online){
                Object.defineProperty(navigator,'onLine',{value:online,configurable:true})
                window.dispatchEvent(new Event(online?'online':'offline'))
            }
            function incoming(id,kind){
                teamNotices.receive({events:[{id,kind,target:4}],chat:true,tasks:true,
                    prefs:{inAppTask:true,inAppChat:true}})
            }
        """)
        for script in ('notices', 'presence', 'assignments', 'messenger'):
            page.add_script_tag(path=UI / (script + '.js'))

    def test_idle_hidden_and_resume(self):
        p = self.page
        p.evaluate('teamPresence.start(1)')
        p.clock.run_for(300_000)
        # 14 initial polls, then one per 15 s instead of every 4.5 s.
        self.assertEqual(p.evaluate('[pulses.length,settings.length]'), [30, 0])
        p.evaluate("document.dispatchEvent(new Event('keydown'))")
        p.clock.run_for(100)
        self.assertEqual(p.evaluate('pulses.length'), 31)
        p.evaluate("hide(true); window.dispatchEvent(new Event('pagehide'))")
        p.clock.run_for(300_000)
        self.assertEqual(p.evaluate('[pulses.length,pulses.at(-1).visible]'), [32, False])

    def test_chat_typing_and_wakeup(self):
        p = self.page
        p.evaluate("""teamPresence.start(1)
            teamPresence.watch('chat',()=>{})
            teamPresence.room(8)""")
        p.clock.run_for(65_000)
        p.evaluate('teamPresence.input(8,true)')
        p.clock.run_for(3300)
        self.assertEqual(p.evaluate('pulses.filter(p=>p.typing&&p.room===8).length'), 3)
        p.clock.run_for(600)
        self.assertEqual(p.evaluate('[pulses.at(-1).typing,pulses.at(-1).room]'), [False, 0])
        self.assertIn('is-online', p.evaluate('teamPresence.marker(2)'))
        p.evaluate('hide(true)')
        self.assertNotIn('is-online', p.evaluate('teamPresence.marker(2)'))
        p.evaluate('hide(false)')
        p.clock.run_for(100)
        self.assertIn('is-online', p.evaluate('teamPresence.marker(2)'))

    def test_only_refresh_the_affected_view(self):
        p = self.page
        p.evaluate("hide(true); teamPresence.start(1); messenger.open($('site'),ic)")
        p.clock.run_for(60_000)
        self.assertEqual(p.evaluate('[reads.length,pulses.length,settings.length]'), [0, 0, 0])
        p.evaluate('hide(false)')
        p.clock.run_for(7500)
        p.evaluate("incoming(1,'task')")
        self.assertEqual(p.evaluate('reads'), ['chat?user=1'])
        p.evaluate("incoming(2,'chat')")
        p.clock.run_for(1000)
        self.assertEqual(p.evaluate('reads'), ['chat?user=1'] * 2)
        p.evaluate("messenger.stop(); assignments.open($('site'),ic)")
        p.evaluate("incoming(3,'chat'); incoming(4,'task'); incoming(4,'task')")
        self.assertEqual(p.evaluate('reads.slice(2)'), ['assignments?user=1'] * 2)
        p.evaluate('network(false)')
        p.clock.run_for(120_000)
        self.assertEqual(p.evaluate('reads.length'), 4)
        p.evaluate('network(true)')
        self.assertEqual(p.evaluate('reads.length'), 5)
        p.evaluate("assignments.stop(); incoming(5,'task')")
        p.clock.run_for(60_000)
        self.assertEqual(p.evaluate('reads.length'), 5)

    def test_notices_during_a_slow_read_request_only_one_followup(self):
        p = self.page
        p.evaluate("""teamPresence.start(1)
            const normal=call
            call=async path=>{
                const data=await normal(path)
                if(reads.length===1)await new Promise(resolve=>window.finish=resolve)
                return data
            }
            void messenger.open($('site'),ic)""")
        p.clock.run_for(100)
        p.evaluate("incoming(1,'chat'); incoming(2,'chat'); incoming(3,'chat')")
        self.assertEqual(p.evaluate('reads.length'), 1)
        p.evaluate('finish()')
        self.assertEqual(p.evaluate('reads.length'), 2)

    def test_late_unauthorized_response_cannot_stop_next_account(self):
        p = self.page
        p.set_viewport_size({'width': 360, 'height': 780})
        p.evaluate("""Object.defineProperty(window,'Notification',{value:{permission:'default'}})
            const original=fetch
            window.fetch=(url,opts)=>url.endsWith('user=1')?
                new Promise(resolve=>window.finish=resolve):original(url,opts)
            teamNotices.start(1)
            teamNotices.start(2)
            finish({status:401})""")
        p.evaluate("teamNotices.receive({due:[{kind:'lunch',day:'2026-03-02'}]},1)")
        self.assertEqual(p.locator('#personalReminders a').count(), 0)
        p.evaluate("teamNotices.receive({due:[{kind:'attendance',day:'2026-03-02'}]},2)")
        self.assertEqual(p.locator('#personalReminders [data-kind=attendance]').count(), 1)
