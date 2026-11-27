"""Browser end-to-end test using Playwright routed to actual FastAPI TestClient (no network)."""
import os,json
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright
from app.main import app
from app.config import ROOT
from app import analysis
from tests.fixtures import snapshot
os.environ["GEE_PROJECT"]="test-not-real"
os.environ["AGENT_MODE"]="rules"
os.environ["DATA_MODE"]="live"
os.environ.pop("APP_TOKEN",None)
analysis.get_snapshot=lambda c,s,e,m,g=True,context=True:(snapshot(c,s,e,g,context),False)
client=TestClient(app)
def main():
    with sync_playwright() as pw:
        opts={'headless':True,'args':['--no-sandbox']}
        if os.environ.get('CHROMIUM_PATH'):opts['executable_path']=os.environ['CHROMIUM_PATH']
        browser=pw.chromium.launch(**opts);page=browser.new_page(viewport={'width':1440,'height':1000});errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        def fetch_local(path,options):
            response=client.request(options.get('method','GET'),path,content=options.get('body'),headers=options.get('headers',{}))
            return {'status':response.status_code,'body':response.json()}
        page.expose_function('localFetch',fetch_local)
        page.set_content((ROOT/'static/index.html').read_text().replace('<link rel="stylesheet" href="/static/style.css?asset=thermal-evidence">','').replace('<script src="/static/app.js?asset=thermal-evidence" defer></script>',''))
        page.add_style_tag(content=(ROOT/'static/style.css').read_text())
        page.evaluate("() => {window.fetch=async (path,opts={})=>{const r=await window.localFetch(path,opts);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>r.body};};}")
        page.add_script_tag(content=(ROOT/'static/app.js').read_text());page.select_option('#agent','rules');page.fill('#question','Which parts of Mombasa are hottest?');page.click('#ask button');page.wait_for_selector('.map');assert 'sample' not in page.locator('#mode').inner_text().lower();page.select_option('[aria-label="Map evidence layer"]','candidate_coverage');assert 'Diagnostic layer:' in page.locator('.panel').filter(has_text='Spatial heat map').inner_text();page.select_option('[aria-label="Map evidence layer"]','strict')
        scenarios=[('Show only areas above 32°C','.ranking-row'),('Show only areas above 35°C','.map'),('Compare Nyali and Likoni','.comparison'),('Compare Mombasa and Nairobi','.comparison'),('How does vegetation relate to surface temperature?','.chart'),('Show Mombasa temperature trends since 2020','.chart'),('Show persistent heat hotspots in Mombasa','.map'),('Show season-matched temperature change in Mombasa','.map')]
        for q,selector in scenarios:
            page.click('#reset');page.fill('#question',q);page.click('#ask button');page.wait_for_function("document.querySelector('#status').className !== 'busy'");assert 'error' not in page.locator('#status').get_attribute('class'),page.locator('#status').inner_text();page.wait_for_selector(selector);print(q,'OK')
        page.click('#reset');page.fill('#question','Show areas above 32°C');page.click('#ask button');page.wait_for_function("document.querySelector('#status').className !== 'busy'");page.fill('#question','Show only areas above 35°C');page.click('#ask button');page.wait_for_function("document.querySelector('#status').className !== 'busy'");assert len(json.loads(page.locator('#payload').text_content()))==1
        with page.expect_download() as download:page.click('#download')
        assert download.value.suggested_filename=='mombasa-heat-results.csv'
        with page.expect_download() as audit:page.click('#report')
        assert audit.value.suggested_filename=='mombasa-heat-audit.json';assert not errors,errors
        from tests.test_availability_revision import withheld_snapshot
        analysis.get_snapshot=lambda c,s,e,m,g=True,context=True:(withheld_snapshot(c,s,e,g,context),False)
        page.click('#reset');page.fill('#question','Which parts of Mombasa are hottest?');page.click('#ask button');page.wait_for_function("document.querySelector('#status').className !== 'busy'")
        assert page.locator('.metric strong').count()>0
        assert not any(x in ('No data','Withheld') for x in page.locator('.metric strong').all_text_contents())
        assert page.locator('[aria-label="Map evidence layer"]').input_value()=='exploratory_coverage'
        page.select_option('[aria-label="Map evidence layer"]','exploratory_lst_c')
        assert page.locator('.availability-note').first.is_visible()
        assert page.locator('.metric').filter(has_text='Terra night').count()==1
        assert page.locator('.metric').filter(has_text='Terra day').count()==1
        page.click('#reset');page.fill('#question','Compare Nyali and Likoni');page.click('#ask button');page.wait_for_function("document.querySelector('#status').className !== 'busy'")
        assert page.locator('.research-comparison strong').count()==2
        page.locator('summary').filter(has_text='View original research-only temperature').first.click()
        assert 'Observed land coverage: 49.0%' in page.locator('.research-comparison').first.inner_text()
        page.fill('#start','2026-01-01');page.fill('#end','2025-11-26');page.click('#ask button');assert 'end date must be after' in page.locator('#status').inner_text()
        assert not errors,errors
        page.click('#reset');page.click('#science-open');page.wait_for_selector('#science .availability-note');assert 'No matching scientific audit' in page.locator('#science').inner_text();assert not errors,errors
        browser.close();print('Browser scenarios, unavailable-data display, research separation, date validation and exports passed')
if __name__=='__main__':main()
