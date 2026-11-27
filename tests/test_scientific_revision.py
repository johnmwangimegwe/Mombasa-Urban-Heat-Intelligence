"""Local behavior tests, not satellite-data validation."""
from app import analysis, diagnostics
from app.quality import qualify, requirements, VERSION
from app.agent import rule_plan
from tests.fixtures import snapshot


def test_independent_values_survive_strict_withholding():
    row={'land_km2':10,'coverage':0,'candidate_km2':2,'lst':None}
    props={'ndvi_independent_mean':.32,'ndbi_independent_mean':.18,'built_independent_mean':.55,'exploratory_lst_mean':38.,'exploratory_uncertainty_mean':4.2,'exploratory_dates_mean':3.,'exploratory_months_mean':2.}
    support={'ndvi_independent_area':.9,'ndbi_independent_area':.8,'built_independent_area':.75,'exploratory_area':.12,'month_2025_01_area':.5,'month_2025_02_area':.2}
    out=diagnostics.observation_fields(row,props,lambda _:0,lambda x:support.get(x,0),'2025-01-01','2025-04-01')
    out=qualify(out,requirements('2025-01-01','2025-04-01'))
    assert not analysis.valid(out) and out['lst'] is None
    assert out['ndvi_independent']==.32 and out['built_independent']==.55
    assert out['exploratory_status']=='research_only' and out['exploratory_lst_c']==38.
    assert out['exploratory_coverage']==.12 and len(out['monthly_availability'])==3
    assert out['monthly_availability'][2]['coverage']==0


def test_insufficient_independent_coverage_is_withheld():
    out=diagnostics.observation_fields({}, {'ndvi_independent_mean':.7,'built_independent_mean':.9,'exploratory_lst_mean':50.},lambda _:0,lambda _:0,'2025-01-01','2025-02-01')
    assert out['ndvi_independent'] is None and out['built_independent'] is None
    assert out['exploratory_lst_c'] is None and out['exploratory_status']=='withheld'


def test_exploratory_values_never_enter_strict_map_ranking_or_correlation(monkeypatch):
    def fetch(c,s,e,mode,g=True,context=True):
        snap=snapshot(c,s,e,g,context)
        for r in [snap['county'],*snap['zones'],*snap['cells']]:
            r.update(lst=None,quality_status='withheld',quality_reasons=['insufficient_support'],coverage=0,exploratory_lst_c=49.,exploratory_status='research_only',exploratory_coverage=.45,ndvi_independent=.45,built_independent=.6)
        snap['context']={'modis_products':[{'sensor':'terra','phase':'day','source':diagnostics.MODIS_PRODUCTS['terra'],'status':'processed','profiles':[{'max_reported_error_k':2,'lst_c':33.,'coverage':.7,'status':'context_qualified'}]}],'air_temperature_c':28.}
        return snap,False
    monkeypatch.setattr(analysis,'get_snapshot',fetch)
    for q in ('Which parts of Mombasa are hottest?','Show only areas above 32°C','How does vegetation relate to surface temperature?'):
        d=analysis.run(rule_plan(q),'live')
        assert not d['ranking'] and not d['map']['cells']['features'] and not d['scatter']['points']
        assert d['map']['diagnostic_cells']['features'][0]['properties']['exploratory_lst_c']==49.
        assert any(x['label'].endswith('research only)') and x['value']==49. for x in d['metrics'])
        assert any(x.get('record_type')=='modis_county_context' and x['lst_c']==33. for x in d['export_rows'])
        assert all(x.get('lst') is None for x in d['export_rows'] if x.get('record_type')=='area_quality')


def test_modis_and_method_version():
    assert diagnostics.MODIS_PRODUCTS=={'terra':'MODIS/061/MOD11A1','aqua':'MODIS/061/MYD11A1'}
    assert len(VERSION)==20 and all(c in '0123456789abcdef' for c in VERSION)
