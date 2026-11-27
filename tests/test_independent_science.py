import json
import numpy as np
import pytest
from app import validation as v,offline_observations as off, earth
from app.quality import STRICT

def test_agreement():
    r=v.agreement([30,35,40,None],[29,36,38,1]);assert r['count']==3 and r['bias_c']==pytest.approx(2/3) and r['mae_c']==pytest.approx(4/3) and r['rmse_c']==pytest.approx(6**.5/3**.5)
    assert v.agreement([],[])['rmse_c'] is None

def meta(sensor,time='2025-01-03T07:00:00Z'):
    return dict(sensor=sensor,instrument_family=sensor,product_id=sensor+'-test',source_url='https://example.org/fixture',time_utc=time,time_precision_minutes=1,phase='day',effective_resolution_m=100,unit='C',qa_protocol='test only',reviewer='test',kind='satellite_observation',city='Mombasa')

def test_time_gates():
    a=meta('a');b=meta('b','2025-01-03T07:29:00Z');assert not off.compatible(a,b)
    b['time_utc']='2025-01-03T07:27:00Z';assert off.compatible(a,b)
    assert not off.compatible(a,{**b,'kind':'model_context'}) and not off.compatible(a,{**b,'phase':'night'}) and not off.compatible(a,{**b,'instrument_family':'a'})
    with pytest.raises(ValueError):off.check_meta({**a,'time_utc':'2025-01-03T07:00:00'})

def test_offline_import_compare(tmp_path,monkeypatch):
    rasterio=pytest.importorskip('rasterio');from rasterio.transform import from_origin
    monkeypatch.setattr(off,'STORE',tmp_path/'store');rows=[]
    for sensor,t in [('a',34),('b',32)]:
        p=tmp_path/(sensor+'.tif');m=tmp_path/(sensor+'.json');m.write_text(json.dumps(meta(sensor)))
        with rasterio.open(p,'w',driver='GTiff',width=40,height=40,count=3,dtype='float32',crs='EPSG:32737',transform=from_origin(600000,9560000,30,30),nodata=-9999) as f:
            f.write(np.stack([np.full((40,40),t,dtype='float32'),np.ones((40,40),'float32'),np.ones((40,40),'float32')]))
        rows.append(off.import_raster(m,p))
    assert len(off.inventory('Mombasa','2025-01-01','2025-04-01'))==2
    r=off.compare(*rows);assert r['status']=='matched_research' and r['metrics']['bias_c']==pytest.approx(2)

def test_new_ee_graphs():
    ee=pytest.importorskip('ee');from ee import apitestcase
    t=apitestcase.ApiTestCase();t.setUp()
    try:
        region=ee.Geometry.Rectangle([39.5,-4.2,39.8,-3.9]);land=earth.land_mask(ee);proj=ee.Projection(earth.CRS).atScale(100);a=ee.Image('LANDSAT/LC08/C02/T1_L2/example');b=ee.Image('NASA/ECOSTRESS/L2T_LSTE/V2/example')
        x=v.eco_prep(ee,b);y=v.tes_prep(ee,ee.Image('MODIS/061/MOD21A1D/example'))
        assert 'LST_err' in x.serialize() and 'rightShift' in y.serialize()
        for obj in [v.landsat_diagnostic_graph(ee,a,v.land_at(ee,land,proj)),v.context_graph(ee,ee.ImageCollection(v.PRODUCTS[0]['asset']).map(lambda i:v.eco_prep(ee,i).select('lst')),region,land,'2025-01-01','2025-04-01',proj),v.match_graph(ee,earth.prep(ee,a),x,land,region),v.land_cover_graph(ee,region,land,'2025-01-01','2025-04-01')]:assert len(obj.serialize())>100
    finally:t.tearDown()

def test_scientific_report_exact_window(tmp_path,monkeypatch):
    monkeypatch.setattr(v,'ROOT',tmp_path);p=v.report_path('Mombasa','2025-01-01','2025-04-01');v.save(p,{'method_fingerprint':v.VERSION,'boundary_fingerprint':v.boundary_fingerprint(),'city':'Mombasa','start':'2025-01-01','end':'2025-04-01'})
    assert v.load_report('Mombasa','2025-01-01','2025-04-01') is not None
    assert v.load_report('Mombasa','2025-01-01','2025-05-01') is None

def test_screening_shift_is_not_validation():
    rows=[{'status':'processed','name':'Likoni','product':'LANDSAT/LC08/C02/T1_L2/a','time_utc':'2025-01-03T07:00:00Z','clear_lst_p50':40.,'research_lst_p50':46.,'emissivity_p50':.92}]
    r=v.acquisition_review(rows)[0]
    assert r['median_screening_shift_c']==6 and r['hot_scene_dates']==['2025-01-03T07:00:00Z'] and r['scene_median_emissivity_correlation'] is None

def test_external_resolution_numeric_and_required_provenance():
    assert off.check_meta({**meta('a'),'effective_resolution_m':'100'})['effective_resolution_m']==100
    with pytest.raises(ValueError):off.check_meta({**meta('a'),'reviewer':''})
