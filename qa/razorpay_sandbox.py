"""Opt-in cloud integration test using a dedicated Milk Drop test account and Test Mode only."""
import json
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

user = json.loads(Path(os.environ['MILKDROP_TEST_ACCOUNT']).read_text())
supplier = user['accountType'] == 'driver'
amount = 100 if supplier else 49
if not user['email'].endswith('@example.invalid') or not user['name'].startswith('MilkDropTest'):
    raise ValueError('Use a dedicated test account')

with sync_playwright() as pw:
    browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH', '/usr/bin/chromium'),
                                 args=['--disable-dev-shm-usage'])
    page = browser.new_page(viewport={'width':390,'height':844}, is_mobile=True)
    page.set_default_timeout(30000)
    def response_for(action):
        return page.expect_response(lambda r: r.url == 'http://127.0.0.1:5050/api'
                                    and r.request.post_data_json.get('op') == action)
    def login():
        page.fill('#user', user['name'])
        page.fill('#pw', user['password'])
        with response_for('login') as response:
            page.locator('#authForm button.primary').click()
        state = response.value.json()
        assert state.get('supplierTestMode') is True
        assert state.get('demo') is False or state.get('instantCustomerTest') or state.get('instantSupplierTest')
        return state
    def activated(state):
        if supplier:
            return (state.get('society') or {}).get('tier') == 'society'
        return (state.get('plan') or {}).get('tier') == 'daily'
    try:
        page.goto('http://127.0.0.1:5050/')
        state = login()
        if not supplier and state.get('instantCustomerTest'):
            assert not state['staff']
            external=[]
            page.on('request',lambda r: external.append(r.url) if 'razorpay' in r.url else None)
            page.route('**/*razorpay*/**',lambda r:r.abort())
            initial=state['plan']['tier']
            for tier in ['free','daily','family','plus','free',initial]:
                if tier==state['plan']['tier']:continue
                page.get_by_text('View plans',exact=True).click()
                with response_for('order') as reply:
                    page.locator('button[data-plan="'+tier+'"]').click()
                result=reply.value.json()
                assert result.get('testActivated') and result['plan']['tier']==tier
                assert not result.get('oid') and result['bill']==state['bill']
                assert result['plan']['history']==state['plan']['history']
                state=result
                page.wait_for_selector('dialog[open]',state='hidden')
            assert not external and not page.locator('script[src*="razorpay"]').count()
            with response_for('logout'):
                page.get_by_text('Sign out',exact=True).click()
            assert login()['plan']['tier']==initial
            with response_for('logout'):
                page.get_by_text('Sign out',exact=True).click()
            print('PASS: four one-tap plans, no gateway, unchanged milk bill, relogin')
            raise SystemExit(0)
        elif activated(state):
            print('Already active. No further test payment created.')
        else:
            if supplier and state.get('instantSupplierTest'):
                with response_for('order') as response:
                    page.locator('#supplierPay').click()
                result = response.value.json()
                assert activated(result) and result.get('testActivated')
                assert not page.locator('iframe.razorpay-checkout-frame').count()
                assert not page.locator('script[src*="razorpay"]').count()
                page.get_by_text('Sign out',exact=True).click()
                after = login()
                assert activated(after)
                history = after['society']['history']
                assert history[-1]['simulatedTest'] and history[-1]['paid']==0
                assert page.request.post('http://127.0.0.1:5050/api',data={'op':'invite'}).json().get('qr')
                print('PASS: instant test plan, ₹0 collected, no Razorpay, relogin and QR')
                with response_for('logout'):
                    page.get_by_text('Sign out',exact=True).click()
                raise SystemExit(0)
            if supplier:
                assert state['locked'] and state['supplierReady']
                button = page.get_by_text('Test ₹100 checkout',exact=True)
            else:
                page.get_by_text('View plans',exact=True).click()
                page.locator('.planCard button').nth(1).click()
                button = page.get_by_text('Pay ₹49',exact=True)
            with response_for('order') as response:
                button.click()
            order = response.value.json()
            if not order.get('key','').startswith('rzp_test_') or order.get('amount') != amount:
                raise ValueError('Expected Razorpay test order unavailable')
            print('Razorpay Test Mode order',amount,'INR',flush=True)
            frame = page.frame_locator('iframe.razorpay-checkout-frame')
            frame.locator('input[placeholder="Mobile number"]').fill('9123456780')
            proceed = frame.locator('button').filter(has_text='Continue').last
            proceed.click()
            frame.get_by_text('Cards',exact=True).click()
            frame.locator('input[name="card.number"]').fill('4718609108204366')
            frame.locator('input[name="card.expiry"]').fill('1230')
            frame.locator('input[name="card.cvv"]').fill('123')
            with response_for('confirm') as confirmation:
                proceed.click()
                later = frame.get_by_text('Maybe later',exact=True)
                otp = frame.locator('input[name=otp]')
                declined = False
                for _ in range(45):
                    if not page.locator('iframe.razorpay-checkout-frame').is_visible():
                        break
                    if not declined and later.is_visible():
                        later.click()
                        declined = True
                    if otp.is_visible():
                        otp.fill('1234')
                        proceed.click()
                        break
                    page.wait_for_timeout(300)
            result = confirmation.value.json()
            if not activated(result) and page.locator('#checkReceipt').is_visible():
                with response_for('confirm') as verification:
                    page.locator('#checkReceipt').click()
                result = verification.value.json()
            assert activated(result),result.get('error','Inactive plan')
        page.get_by_text('Sign out',exact=True).click()
        after = login()
        assert activated(after)
        if supplier:
            assert after['society']['history'][-1].get('verifiedTest') or after['society']['history'][-1].get('simulatedTest')
            assert not after['society']['history'][-1].get('verifiedLive')
            reply = page.request.post('http://127.0.0.1:5050/api',data={'op':'invite'}).json()
            assert reply.get('qr','').startswith('iVBOR')
        print('PASS: verified test plan, persisted after login, access checked')
        with response_for('logout'):
            page.get_by_text('Sign out',exact=True).click()
    finally:
        browser.close()
