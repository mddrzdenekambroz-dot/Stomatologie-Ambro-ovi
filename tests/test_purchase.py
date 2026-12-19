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
from urllib.parse import parse_qs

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
        acct = dict(username='spravce', email='test@example.test', name='Test', phone='777123456',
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

    def request(self, token, data=None, path='/api/price'):
        con = HTTPConnection('127.0.0.1', self.app.server_port, timeout=4)
        headers = {'Cookie':'ambroz_sid='+token, 'Origin':self.app.origin, 'Content-Type':'application/json'}
        if data is not None:
            con.request('POST',path, json.dumps(data),headers)
        else:
            con.request('GET','/api/view/stock',headers=headers)
        res = con.getresponse()
        payload = res.read()
        con.close()
        return res.status, payload

    @patch.object(prices, 'quote', return_value=OFFER)
    @patch.object(portal.catalog, 'search')
    def test_admin_catalog_search_quote_and_attach(self, search, quote):
        for token, status in (('', 401), (self.staff, 403)):
            self.assertEqual(self.request(token, {}, '/api/catalog')[0], status)
        search.assert_not_called()
        item = dict(shop=OFFER['shop'], name=OFFER['name'], ident='', url=OFFER['url'])
        result = dict(items=[item], count=1, page=1, pageSize=30, updated='2026-12-17',
                      totals=dict(medplus=1, top=0, dv=0))
        search.side_effect = [dict(result, items=[], count=0), result]
        p = self.page
        stock = p.evaluate('db.ops.stock')
        p.click('#openCatalog')
        expect(p.locator('#catalogCount')).to_contain_text('Nalezeno')
        p.fill('#catalogTerm', 'kartáčky')
        with p.expect_response('**/api/catalog') as response:
            p.press('#catalogTerm', 'Enter')
        self.assertEqual(response.value.status, 200)
        self.assertEqual(parse_qs(search.call_args.args[0]), {'q':['kartáčky'], 'page':['1']})
        expect(p.locator('[data-detail]')).to_contain_text(item['name'])
        p.click('[data-detail]')
        quote.assert_not_called()
        p.click('[data-price]')
        expect(p.locator('[data-quote]')).to_contain_text(CODE)
        quote.assert_called_once_with(item['shop'], item['url'], '')
        self.assertTrue(p.locator('#dialog').evaluate('el=>el.scrollWidth<=el.clientWidth'))
        p.click('.catalogDetail summary')
        p.select_option('.catalogDetail select', '0')
        p.click('[data-attach]')
        expect(p.locator('#shopCode')).to_have_value(item['shop'])
        expect(p.locator('#offerUrl')).to_have_value(item['url'])
        p.click('#pullPrice')
        expect(p.locator('#quoted')).to_contain_text('229,00')
        self.assertEqual(p.evaluate('db.ops.stock'), stock)
        p.uncheck('#modalForm [name=auto]')
        p.check('#modalForm [name=pack]')
        with p.expect_response('**/api/persist') as saved:
            p.click('#modalForm [type=submit]')
        self.assertEqual(saved.value.status, 200)
        self.assertEqual(p.evaluate('db.ops.stock[0].offers[0].url'), item['url'])

    @patch.object(prices, 'quote', return_value=OFFER)
    @patch.object(portal.catalog, 'search')
    def test_different_pack_cannot_replace_scanned_code(self, search, quote):
        item = dict(shop=OFFER['shop'], name=OFFER['name'], ident='', url=OFFER['url'])
        search.return_value = dict(items=[item], count=1, page=1, pageSize=30, updated='2026-12-17',
                                   totals=dict(medplus=1, top=0, dv=0))
        self.lookup.return_value = {'offers': []}
        self.scan('96385074')
        p = self.page
        p.click('#searchByName')
        p.click('[data-detail]')
        p.click('[data-price]')
        expect(p.locator('[data-quote]')).to_contain_text('EAN se liší')
        expect(p.locator('[data-quote] button')).to_have_count(0)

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

    def test_supplier_order_receives_partial_and_full_exactly_once(self):
        p = self.page
        with p.expect_response('**/api/persist'):
            p.evaluate("""code=>{db.ops.stock[0].ean=code;db.ops.stock[0].unit='ks';save()}""", CODE)
        stock_before = p.evaluate('db.ops.stock[0].qty')
        self.scan()
        p.fill('#scanQty','3')
        with p.expect_response('**/api/persist'):
            p.click('[data-cart-add]')
        p.click('[data-record-shop=medplus]')
        p.fill('#modalForm [name=reference]', 'PO-TEST-1')
        p.fill('#modalForm [data-units]', '8')
        with p.expect_response('**/api/supplier-orders') as response:
            p.click('#modalForm [type=submit]')
        self.assertEqual(response.value.status, 200)
        expect(p.locator('#dialog')).to_contain_text('zbývá 24 ks')
        self.assertEqual(p.evaluate('db.ops.stock[0].qty'), stock_before)
        self.assertEqual(p.evaluate('db.purchaseCart'), [])
        owner = self.app.auth.owner_id()
        order = response.value.json()['orders'][0]
        record = dict(action='record',shop='medplus',reference='PO-TEST-1',
                      lines=[dict(ean=CODE,packages=3,units=8)])
        def call(token, change, revision=0):
            return self.request(token, dict(uid=owner, revision=revision, change=change),
                                '/api/supplier-orders')
        self.assertEqual(call(self.staff, record)[0],403)
        self.assertEqual(call('', record)[0],401)
        self.assertTrue(json.loads(call(self.admin, record)[1])['duplicate'])
        status, body = self.request(self.staff)
        self.assertEqual(status,200)
        info = next(x for x in json.loads(body)['data']['items'] if x.get('ean')==CODE)
        self.assertEqual(info['order'],24)
        self.assertTrue(info['supplierPending'])
        for word in (b'PO-TEST-1',b'supplierOrders',b'medplus'):
            self.assertNotIn(word,body)

        p.click('[data-receive-order]')
        p.fill('#modalForm [name=reference]', 'DL-001')
        p.fill('#modalForm [data-goods]', '1')
        expect(p.locator('[data-result]')).to_contain_text('8 ks')
        with p.expect_response('**/api/supplier-orders') as response:
            p.click('#modalForm [type=submit]')
        self.assertEqual(response.value.status,200)
        expect(p.locator('#dialog')).to_contain_text('zbývá 16 ks')
        self.assertEqual(p.evaluate('db.ops.stock[0].qty'),stock_before+8)
        move = p.evaluate('db.ops.stock[0].movements[0]')
        self.assertEqual((move['delta'],move['reference']), (8,'DL-001'))
        receive = dict(action='receive',order=order['id'],reference='DL-001',lines={CODE:1})
        retry = json.loads(call(self.admin,receive)[1])
        self.assertTrue(retry['duplicate'])
        self.assertEqual(retry['stock'][0]['qty'],stock_before+8)
        self.assertEqual(call(self.admin,dict(receive,lines={CODE:2}))[0],400)
        self.assertEqual(call(self.admin,dict(receive,reference='DL-002'))[0],409)
        self.assertEqual(call(self.admin,dict(receive,reference='DL-BAD',lines={CODE:3}),
                              response.value.json()['revision'])[0],400)

        p.reload()
        p.click('#supplierOrders')
        p.click('[data-receive-order]')
        p.fill('#modalForm [name=reference]','DL-002')
        p.fill('#modalForm [data-goods]','2')
        with p.expect_response('**/api/supplier-orders') as response:
            p.click('#modalForm [type=submit]')
        self.assertEqual(response.value.status,200)
        expect(p.locator('#dialog')).to_contain_text('Dodáno')
        expect(p.locator('#dialog')).to_contain_text('Doklady a historie (2)')
        self.assertEqual(p.evaluate('db.ops.stock[0].qty'),stock_before+24)
        self.assertEqual(len(response.value.json()['orders']),1)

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
