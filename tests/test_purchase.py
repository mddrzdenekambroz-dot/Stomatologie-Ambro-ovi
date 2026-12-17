"""Use an isolated clinic, synthetic accounts and a local stand-in for public shops."""
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1] / 'api' / '_clinic'
sys.path.insert(0, str(ROOT))
import portal
import prices
import purchase

CODE = '7612412427493'
OFFER = dict(shop='medplus', ean=CODE, name='Kartáčky, 8 ks', price=229, currency='CZK',
             url='https://www.medplus.cz/kartacky/', checked='2026-12-01T10:00:00Z')


class PurchaseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=shutil.which('chromium'))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        server = self.app = portal.serve(ROOT, {'bind':'127.0.0.1','port':0}, folder=Path(temp.name))
        thread = threading.Thread(target=ThreadingHTTPServer.serve_forever, args=(server, 0.03), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        acct = dict(username='spravce', email='test@example.test', name='Test',
                    password=secrets.token_urlsafe(24), role='Správce')
        self.admin, me = server.auth.register(acct, bootstrap=True, start_session=True)
        acct.update(username='employee', role='Sklad')
        employee = server.auth.register(acct)
        server.auth.update(me['id'], dict(id=employee['id'], status='active', permissions=['stock','edit_stock']))
        self.staff, _ = server.auth.login(acct)
        self.ctx = self.browser.new_context(viewport={'width': 360, 'height': 780}, is_mobile=True, has_touch=True)
        self.addCleanup(self.ctx.close)
        self.ctx.add_cookies([dict(name='ambroz_sid', value=self.admin, url=server.origin)])
        p = self.page = self.ctx.new_page()
        p.set_default_timeout(5000)
        fake = patch.object(prices, 'lookup', return_value={'offers':[OFFER]})
        self.lookup = fake.start()
        self.addCleanup(fake.stop)
        with p.expect_response('**/api/persist'):
            p.goto(server.origin+'/vedeni#sklad')
        p.locator('[data-scan-camera]').wait_for()

    def scan(self, code=CODE):
        field = self.page.locator('[data-scan-input]')
        field.fill(code)
        field.press('Enter')

    def request(self, token, data=None):
        con = HTTPConnection('127.0.0.1', self.app.server_port, timeout=4)
        headers = {'Cookie':'ambroz_sid='+token, 'Origin':self.app.origin, 'Content-Type':'application/json'}
        if data is not None:
            con.request('POST','/api/price', json.dumps(data),headers)
        else:
            con.request('GET','/api/view/stock',headers=headers)
        res = con.getresponse()
        payload = res.read()
        con.close()
        return res.status, payload

    def test_public_offer_and_cart_survive_reload_without_stock_changes(self):
        p = self.page
        stock = p.evaluate('db.ops.stock')
        self.scan()
        expect(p.locator('#eanName')).to_have_text(OFFER['name'])
        self.lookup.assert_called_once_with(CODE)
        self.assertTrue(p.locator('#dialog').evaluate('el=>el.scrollWidth<=el.clientWidth'))
        p.fill('#scanQty','2')
        with p.expect_response('**/api/persist') as saved:
            p.click('[data-cart-add]')
        self.assertEqual(saved.value.status, 200)
        expect(p.locator('#cartEstimate')).to_contain_text('458,00')
        self.assertEqual(p.locator('.basketLine a').get_attribute('href'), OFFER['url'])
        p.reload()
        p.click('#stockCart')
        expect(p.locator('[data-basket-qty]')).to_have_value('2')
        p.fill('[data-basket-qty]', '0')
        expect(p.locator('#cartSave')).to_be_disabled()
        p.fill('[data-basket-qty]', '3')
        with p.expect_response('**/api/persist'):
            p.click('#cartSave')
        expect(p.locator('#cartEstimate')).to_contain_text('687,00')
        p.click('#moreScans')
        self.scan()
        with p.expect_response('**/api/persist'):
            p.click('[data-cart-add]')
        self.assertEqual(p.locator('.basketLine').count(), 1)
        self.assertEqual(p.evaluate('db.purchaseCart[0].qty'), 1)
        self.assertEqual(p.evaluate('db.ops.stock'), stock)
        self.assertEqual(self.request(self.staff,{'ean':CODE})[0],403)
        self.assertEqual(self.request('',{'ean':CODE})[0],401)
        self.assertEqual(self.lookup.call_count, 2)
        status, body = self.request(self.staff)
        self.assertEqual(status,200)
        for word in (b'medplus',b'purchaseCart',b'price',b'offers'):
            self.assertNotIn(word, body)
        with p.expect_response('**/api/persist'):
            p.click('[data-remove]')
        self.assertEqual(p.evaluate('db.purchaseCart'), [])

    def test_unavailable_unknown_and_stale_offers(self):
        p = self.page
        self.lookup.return_value = {'offers':[]}
        self.scan('96385074')
        expect(p.locator('#scanStatus')).to_contain_text('nepodařilo')
        self.assertEqual(p.locator('.scanShops a').count(), 4)
        self.assertEqual(p.locator('[data-cart-add]').count(), 0)
        p.click('#assignScanned')
        p.select_option('#chooseStock','0')
        p.click('#bindStock')
        p.locator('#scanShop').wait_for()
        p.select_option('#scanShop','dv')
        with p.expect_response('**/api/persist'):
            p.click('#cartUnpriced')
        expect(p.locator('#cartEstimate')).to_contain_text('Bez ceny')
        self.assertIn('96385074',p.locator('.basketLine a').get_attribute('href'))
        p.click('#moreScans')
        p.evaluate("""offer=>{db.ops.stock[0].offers=[offer,{...offer,ean:'',error:'Chyba'},
                   {...offer,shop:'top',url:'',ean:'',source:'manual'}]}""", OFFER)
        p.route('**/api/price', lambda r:r.abort())
        self.scan('96385074')
        expect(p.locator('#scanStatus')).to_contain_text('nezdařila')
        self.assertEqual(p.locator('[data-cart-add]').count(), 1)
        p.click('[data-cart-add]')
        self.assertEqual(p.evaluate('db.purchaseCart.length'), 1)
        p.check('#scanOffers [type=checkbox]')
        with p.expect_response('**/api/persist') as saved:
            p.click('[data-cart-add]')
        self.assertEqual(saved.value.status,200)
        self.assertEqual(p.evaluate('db.purchaseCart.length'), 2)
        p.click('#moreScans')
        self.scan('96385074')
        p.click('#moveScanned')
        expect(p.locator('#modalTitle')).to_have_text('Příjem nebo výdej')

    def test_employee_scan_stays_in_inventory(self):
        p = self.page
        self.ctx.add_cookies([dict(name='ambroz_sid', value=self.staff, url=self.app.origin)])
        p.goto(self.app.origin+'/#stock')
        self.scan()
        expect(p.locator('#dlg')).to_contain_text(CODE)
        self.lookup.assert_not_called()
        self.assertEqual(p.locator('#stockCart').count(), 0)


class CartDataTest(unittest.TestCase):
    def test_cart_limits_and_isolation(self):
        row = dict(OFFER,qty=2)
        purchase.validate_cart([row])
        for change in (dict(ean='123'), dict(qty=True), dict(qty=0), dict(qty=2.3), dict(qty=1000000),
                       dict(shop='other'), dict(price=-4), dict(currency='USD'),dict(token='secret'),
                       dict(url='https://www.medplus.cz@attacker.test/x'),dict(url='javascript:alert(1)')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                purchase.validate_cart([{**row, **change}])
        with self.assertRaises(ValueError):
            purchase.validate_cart([row,row])
