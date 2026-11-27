"""Evidence semantics and EE expression construction, not live satellite validation."""
from app import evidence_first as ef, validation as v, earth
from app.quality import qualify, requirements
import pytest

def candidate(source,value,status,cov,months,family='MODIS Terra',phase='day'):
    return ef.candidate('Mombasa',source,family,family,phase,1000,value,status,cov,10,months,3,'test only')

def test_evidence_selection_is_not_temperature_selection_or_fusion():
    xs=[candidate('low',30,'research_only',.35,2),candidate('high',47,'research_only',.96,3),candidate('night',24,'context_qualified',.9,3,phase='night'),candidate('other',38,'research_only',.95,3,'VIIRS'),candidate('failed',1,'request_failed',1,3)]
    result=ef.rank_context(xs)
    assert {x['source'] for x in result}=={'high','night','other'}
    assert all(x in xs for x in result)

def test_whole_missing_month_prevents_headline():
    row=dict(name='Likoni',city='Mombasa',land_km2=1,candidate_km2=1,coverage=.9,lst=46,observations=8,months=3,uncertainty_k=2,monthly_strict_availability=[{'month':'2025-02','coverage':0}],exploratory_lst_c=48,exploratory_coverage=.8)
    a=qualify(row,requirements('2025-01-01','2025-04-01'))
    assert a['lst'] is None and 'whole_month_without_accepted_land' in a['quality_reasons']
    e=ef.area_assessment(a,'2025-01-01','2025-04-01');assert e['headline_lst_c'] is None and e['research_lst_c']==48

def test_scene_selection_descriptive_only():
    rows=[dict(area='A',kind='native_scene',date='2025-01-02',clear_c=30,research_c=None),dict(area='A',kind='native_scene',date='2025-03-02',clear_c=40,research_c=41,sampling_minus_aggregation_c=.02)]
    x=ef.scene_selection(rows)[0];assert x['date_selection_shift_c']==5 and x['within_scene_shift_c']==1 and x['max_abs_grid_shift_c']==.02
    assert 'not an adjustment' in x['limitation']

def test_cached_mode_never_starts_independent_fetch(monkeypatch):
    monkeypatch.setattr(earth,'initialize',lambda:pytest.fail('no remote in cached mode'))
    rows,states,errors=ef.automatic_products('Mombasa','2025-01-01','2025-04-01','cached',{'snapshot_id':'test'})
    assert not rows and not errors and all(s['status']=='not_computed' for s in states)

def test_new_graphs_serialize():
    ee=pytest.importorskip('ee');from ee import apitestcase
    test=apitestcase.ApiTestCase();test.setUp()
    try:
        start,end='2025-01-01','2025-04-01';dates=['2025-01-02','2025-03-23'];land=earth.land_mask(ee);dst=ee.Projection(earth.CRS).atScale(100);region=ee.Geometry.Rectangle([39.5,-4.2,39.8,-3.9]);areas=ee.FeatureCollection([ee.Feature(region,{'name':'Mombasa'})]);a=ee.Image('LANDSAT/LC08/C02/T1_L2/LC08_166063_20250323');b=ee.Image('MODIS/061/MOD11A1/2025_03_23');eco=ee.Image('NASA/ECOSTRESS/L2T_LSTE/V2/test');daily=earth.day_images(ee,ee.ImageCollection(earth.SOURCES[0]),dates,earth.STRICT,land)
        for g in (earth.aggregate_scene(ee,a,earth.STRICT,land),earth.daily_area_graph(ee,daily,daily,dates,v.land_at(ee,land,dst),areas),v.eco_aggregate(ee,eco,land,dst,5),v.modis_time_graph(ee,a,b,land,region,1742715078000,'research_pair'),v.class_grid(ee,land,dst)):
            assert len(g.serialize())>100
    finally:test.tearDown()

def test_local_match_statistics_require_enough_cells():
    from shapely.geometry import box
    a=[dict(a=40,b=38,coordinate=(.1,.1)) for _ in range(9)]
    out=v.area_metrics(a,{'zone':box(0,0,1,1)})[0]
    assert out['status']=='insufficient_common_cells' and out['metrics']=={'count':9}
    a.append(dict(a=40,b=38,coordinate=(.2,.2)))
    out=v.area_metrics(a,{'zone':box(0,0,1,1)})[0]
    assert out['status']=='descriptive' and out['metrics']['bias_c']==2
