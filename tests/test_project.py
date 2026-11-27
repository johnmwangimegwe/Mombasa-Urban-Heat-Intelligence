import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.agent import rule_plan,guided_flow
from app.models import QueryPlan
from app.earth import celsius
from app.ui import messages,validator,validate_layout,catalog
from app.analysis import corr,periods,seasonal_periods,valid
from app.quality import requirements,qualify,VERSION
from app.evidence import retrieve
from tests.fixtures import snapshot
from app import analysis
from datetime import date
from app.cache import Cache
from jsonschema import Draft202012Validator
import json
from app.config import ROOT
C=TestClient(app)
@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv('GEE_PROJECT','test-not-real')
    monkeypatch.delenv('APP_TOKEN',raising=False)
    monkeypatch.setattr(analysis,'get_snapshot',lambda c,s,e,m,g=True,context=True:(snapshot(c,s,e,g,context),False))
@pytest.mark.parametrize('q,intent,component',[
('Which parts of Mombasa are hottest?','hotspots','GeoHeatMap'),('Show only areas above 32°C','threshold','RankingChart'),('Compare Nyali and Likoni','compare','ComparisonPanel'),('Compare Mombasa and Nairobi','compare','ComparisonPanel'),('How does vegetation relate to temperature?','relationship','ScatterChart'),('How does built-up cover relate to heat?','relationship','ScatterChart'),('Show Mombasa temperature trends since 2020','trend','TimeSeriesChart'),('Show persistent heat hotspots in Mombasa','persistence','GeoHeatMap'),('Show season-matched temperature change in Mombasa','change','DataTable'),('Where are Nairobi’s hottest areas?','hotspots','RankingChart')])
def test_api(q,intent,component):
    res=C.post('/api/ask',json={'question':q,'agent':'rules'});assert res.status_code==200,res.text
    j=res.json();assert j['plan']['intent']==intent;assert component in j['layout'];r=j['messages'][-1]['updateDataModel']['value'];assert r['mode']=='live' and r['metadata']['method_version']==VERSION;assert r['map']['cells']['features']
    for m in j['messages']:validator().validate(m)
    if intent=='compare':assert len(r['comparison'])==2
    if intent=='threshold':assert all(x['properties']['lst']>32 for x in r['map']['cells']['features'])
    if intent=='relationship':assert len(r['scatter']['points'])>=3
    if intent=='trend':assert len(r['series'])>=2
    if intent=='persistence':assert all(0<=x['persistence']<=1 for x in r['table'])
    if intent=='change':assert all('change' in x for x in r['table'])

def test_incremental():
    first=C.post('/api/ask',json={'question':'Show areas above 32°C','agent':'rules'}).json();sid=first['messages'][0]['createSurface']['surfaceId']
    second=C.post('/api/ask',json={'agent':'rules','question':'Show only areas above 35°C','previous':first['plan'],'surface_id':sid,'previous_layout':first['layout']}).json();assert len(second['messages'])==1 and second['messages'][0]['updateDataModel']['surfaceId']==sid
    third=C.post('/api/ask',json={'agent':'rules','question':'Compare Mombasa and Nairobi','previous':second['plan'],'surface_id':sid,'previous_layout':second['layout']}).json();assert 'deleteSurface' in third['messages'][0]
def test_followup():
    a=rule_plan('Show Nairobi hottest areas in 2024');b=rule_plan('Show only areas above 32°C',a);assert b.cities==['Nairobi'] and b.start==date(2024,1,1)
def test_temperature():assert celsius(44000)==pytest.approx(26.24288)
def test_correlation():assert corr([{'x':i,'y':-i} for i in range(4)])==pytest.approx(-1);assert corr([{'x':1,'y':2}]*4) is None
def test_dates():
    assert len(periods(date(2025,1,1),date(2025,4,1)))==3
    assert len(seasonal_periods(date(2025,1,1),date(2025,4,1)))==5
    with pytest.raises(ValueError):QueryPlan(start=date(2025,3,1),end=date(2025,2,1))
def test_unknown_location():
    with pytest.raises(ValueError):QueryPlan(locations=['Fake'] )
def test_catalog():Draft202012Validator(json.loads((ROOT/'schemas/catalog_definition.json').read_text())).validate(catalog())
def test_invalid_ui():
    with pytest.raises(ValueError):validate_layout(['Script'],'overview')
def test_cache(tmp_path,monkeypatch):
    monkeypatch.delenv('DATABASE_URL',raising=False);c=Cache();c.path=tmp_path/'test.sqlite';k=c.key({'x':1});assert c.get(k) is None;c.put(k,{'a':2});assert c.get(k)=={'a':2}
def test_no_silent_live_fallback(monkeypatch):
    monkeypatch.delenv('GEE_PROJECT',raising=False);r=C.post('/api/ask',json={'question':'Show Mombasa heat','mode':'live','agent':'rules'});assert r.status_code==400

def test_missing_gemini(monkeypatch):
    for k in ['GOOGLE_API_KEY','GOOGLE_GENAI_USE_VERTEXAI','GOOGLE_GENAI_USE_ENTERPRISE']:monkeypatch.delenv(k,raising=False)
    assert C.post('/api/ask',json={'question':'Show Mombasa heat','agent':'gemini'}).status_code==400


def test_reject_sample_mode():
    assert C.post('/api/ask',json={'question':'Show heat','agent':'rules','mode':'sample'}).status_code==422

def test_temporal_requirements():
    r=requirements('2022-01-01','2023-01-01');assert r['min_days']==18 and r['min_months']==9
    q=requirements('2025-01-01','2025-04-01');assert q['min_days']==5 and q['min_months']==3

def test_withhold_single_date_and_missing_thermal():
    req=requirements('2022-01-01','2023-01-01')
    r=qualify({'lst':50.2,'observations':1,'months':1,'coverage':.9,'land_km2':2,'candidate_km2':1.8,'uncertainty_k':1},req)
    assert not valid(r) and r['lst'] is None and 'insufficient_unique_dates' in r['quality_reasons']
    m=qualify({'lst':None,'coverage':0,'land_km2':2,'candidate_km2':0},req);assert 'no_quality_screened_thermal_pixels' in m['quality_reasons']

def test_retrieval_uncertainty_and_high_flag():
    req=requirements('2025-01-01','2025-04-01');base={'lst':49.5,'observations':8,'months':3,'coverage':.9,'land_km2':2,'candidate_km2':1.8,'uncertainty_k':2}
    r=qualify(base,req);assert valid(r) and r['lst']==49.5 and r['review_flags']
    assert not valid(qualify({**base,'uncertainty_k':4},req))

def test_evidence_grounding():
    r=retrieve('missing Landsat thermal ASTER emissivity');assert r and r[0]['id']=='USGS-GAPS';assert all(x['url'].startswith('https://') for x in r)

def test_trend_export_and_partial_period():
    j=C.post('/api/ask',json={'question':'Show Mombasa temperature trends since 2020','agent':'rules'}).json();d=j['messages'][-1]['updateDataModel']['value'];assert d['export_rows'] and 'audits' in d['metadata'];assert all(r.get('quality_status') in ('withheld','qualified') for r in d['series']);assert all(r['value'] is None for r in d['series'] if r['quality_status']=='withheld')

def test_security_token(monkeypatch):
    monkeypatch.setenv('APP_TOKEN','test-secret');assert C.post('/api/ask',json={'question':'Show heat','agent':'rules'}).status_code==401

def test_no_runtime_sample():
    assert not (ROOT/'app/sample.py').exists();assert 'value="sample"' not in (ROOT/'static/index.html').read_text()

def test_field_validation_metrics():
    from app.validate_field import metrics
    rows=[{'landsat_c':32.,'surface_temp_c':30.,'site_id':'A','observed_at_utc':'2025-01-01T07:00:00Z'},{'landsat_c':31.,'surface_temp_c':32.,'site_id':'B','observed_at_utc':'2025-01-02T07:00:00Z'},{'landsat_c':None,'surface_temp_c':30.,'site_id':'C','observed_at_utc':'2025-01-03T07:00:00Z'}]
    m=metrics(rows);assert m['matched_count']==2 and m['site_count']==2 and m['bias_c']==.5 and m['mae_c']==1.5 and m['rmse_c']==pytest.approx(2.5**.5)

def test_headers():
    r=C.get('/api/health');assert r.headers['X-Content-Type-Options']=='nosniff' and r.headers['Cache-Control']=='no-store'
