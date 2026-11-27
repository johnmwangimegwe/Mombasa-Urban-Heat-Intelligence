"""Earth Engine client-side expression serialization only; no credentials or network."""
import pytest
from app import earth, diagnostics
from app.quality import STRICT


def test_graphs_and_modis_profiles():
    ee=pytest.importorskip('ee')
    from ee import apitestcase
    test=apitestcase.ApiTestCase();test.setUp()
    try:
        start,end='2025-01-01','2025-04-01'
        raw=ee.ImageCollection(earth.SOURCES[0]).filterDate(start,end)
        land=earth.land_mask(ee); fine=land.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(earth.CRS,None,earth.SCALE).gte(.8)
        dates=['2025-01-03','2025-02-02'];daily=earth.day_images(ee,raw,dates,STRICT)
        for img in [earth.composite(ee,daily,start,end,STRICT,fine),diagnostics.exploratory(ee,daily,fine,start,end,earth.CRS,earth.SCALE,earth.uniform_float,earth.empty),diagnostics.optical(ee,raw,land,fine,start,end,earth.CRS,earth.SCALE,earth.uniform_float,earth.empty,dates)]:
            assert len(img.serialize())>100
        def compute(obj):
            encoded=obj.serialize()
            if 'Image.reduceRegion' in encoded:
                return {'reference_area':1000,'eligible_area':800,'supported_1':400,'weighted_1':12000,'days_1':8000,'months_1':2400,'candidate_1':600,'supported_2':600,'weighted_2':19200,'days_2':16000,'months_2':2400,'candidate_2':700,'supported_research':720,'weighted_research':24480,'days_research':20000,'months_research':2400,'candidate_research':760,'supported_days_research':14400,'supported_months_research':1440,'produced_days':30000,'produced_area':800}
            return 90
        ee.data.computeValue=compute
        products=diagnostics.modis_context(ee,ee.Geometry.Rectangle([39.5,-4.2,39.8,-3.9]),start,end,land,earth.uniform_float,earth.empty)
        assert len(products)==4
        for p in products:
            assert p['status']=='processed'
            strict,sensitivity=p['profiles']
            assert strict['lst_c'] is None and strict['observed_subset_lst_c']==30.
            assert sensitivity['lst_c']==32. and sensitivity['status']=='context_qualified'
            research=p['research_profile'];assert research['lst_c'] is None and research['observed_subset_lst_c']==34. and research['status']=='research_only'
            assert research['supported_days_mean']==20 and research['supported_months_mean']==2 and p['produced_coverage']==1
    finally:test.tearDown()
