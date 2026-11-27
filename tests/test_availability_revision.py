"""Regression tests for source-aware presentation, not live satellite validation."""
import json, subprocess, sys
from fastapi.testclient import TestClient
from app import analysis
from app.agent import rule_plan
from app.main import app
from tests.fixtures import snapshot


def withheld_snapshot(c,s,e,g=True,context=True):
    data=snapshot(c,s,e,g,context)
    for r in [data['county'],*data['zones'],*data['cells']]:
        r.update(lst=None,quality_status='withheld',quality_reasons=['insufficient_support'],coverage=0,observations=None,months=None,uncertainty_k=None,exploratory_lst_c=42.,exploratory_status='research_only',exploratory_coverage=.49,exploratory_dates=3.,exploratory_months=2.,exploratory_uncertainty_k=3.4,ndvi_independent=.4,ndbi_independent=.08,built_independent=.6)
    data['context']={'air_temperature_c':28.,'air_days':90,'modis_lst_c':None,'matched_reason':'insufficient_matching_dates_or_coverage','modis_products':[
        {'sensor':'terra','phase':'day','source':'MODIS/061/MOD11A1','status':'processed','profiles':[{'max_reported_error_k':1,'lst_c':None,'coverage':0,'status':'withheld','reason':'insufficient_monthly_support'},{'max_reported_error_k':2,'lst_c':None,'coverage':0,'status':'withheld','reason':'insufficient_monthly_support'}],'research_profile':{'max_reported_error_k':2,'lst_c':None,'observed_subset_lst_c':36.,'coverage':.4,'status':'research_only','supported_days_mean':4.,'supported_months_mean':2.,'reason':'insufficient_spatial_coverage'}},
        {'sensor':'terra','phase':'night','source':'MODIS/061/MOD11A1','status':'processed','profiles':[{'max_reported_error_k':1,'lst_c':25.,'coverage':.9,'status':'context_qualified'},{'max_reported_error_k':2,'lst_c':25.,'coverage':.9,'status':'context_qualified'}]},
        {'sensor':'aqua','phase':'day','source':'MODIS/061/MYD11A1','status':'processed','profiles':[{'max_reported_error_k':1,'lst_c':None,'coverage':0,'status':'withheld','reason':'insufficient_monthly_support'}]}
    ]}
    return data


def test_available_metrics_and_full_audit(monkeypatch):
    monkeypatch.setattr(analysis,'get_snapshot',lambda c,s,e,m,g=True,context=True:(withheld_snapshot(c,s,e,g,context),False))
    d=analysis.run(rule_plan('Which parts of Mombasa are hottest?'),'live')
    assert d['metrics'] and all(x['value'] is not None for x in d['metrics'])
    assert d['metadata']['availability_summary']['strict_county_qualified']==0
    assert any(x['value'] is None and x['reason'] for x in d['metadata']['metric_availability'])
    assert len([x for x in d['metrics'] if 'Terra night' in x['label']])==1
    day=[x for x in d['metrics'] if 'Terra day' in x['label']]
    assert len(day)==1 and day[0]['status']=='research_only' and day[0]['value']==36.
    assert not any('Aqua day' in x['label'] for x in d['metrics'])
    assert not d['ranking'] and not d['map']['cells']['features'] and not d['map']['research_default'] and d['map']['coverage_default']
    assert any(x.get('record_type')=='modis_county_context' and x.get('observed_subset_lst_c')==36. and x['lst_c'] is None for x in d['export_rows'])
    threshold=analysis.run(rule_plan('Show only areas above 32°C'),'live')
    assert not threshold['map']['research_default'] and not threshold['map']['cells']['features']
    compare=analysis.run(rule_plan('Compare Nyali and Likoni'),'live')
    assert all(x['lst'] is None and x['exploratory_lst_c']==42. for x in compare['comparison'])
    assert not any('minus' in x for x in compare['insights'])


def test_invalid_dates_friendly():
    client=TestClient(app)
    bad={'intent':'overview','cities':['Mombasa'],'locations':[],'start':'2026-01-01','end':'2025-11-26'}
    r=client.post('/api/ask',json={'agent':'rules','question':'Show heat','previous':bad})
    assert r.status_code==422 and isinstance(r.json()['detail'],str)
    assert 'date interval' in r.json()['detail'] and 'input' not in r.json()['detail']


def test_field_validation_empty_or_missing(tmp_path):
    missing=tmp_path/'missing.csv';output=tmp_path/'result.json'
    for file in (missing, tmp_path/'empty.csv'):
        if file!=missing:file.write_text('site_id,observed_at_utc,longitude,latitude,surface_temp_c,measurement_type,instrument\n')
        res=subprocess.run([sys.executable,'-m','app.validate_field',str(file),'--out',str(output)],capture_output=True,text=True)
        assert res.returncode==2 and 'Field validation not run:' in res.stderr and 'Traceback' not in res.stderr
        assert not output.exists()
