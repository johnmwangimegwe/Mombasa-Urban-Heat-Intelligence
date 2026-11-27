"""Independent environmental context. Coarse models are not thermal ground truth."""
from . import earth
from .quality import finite
from .validation import utc

def hourly_context(ee,region,start,end,acquisitions):
    # UTC hour rounded down; report actual matched hours. Coarse model context only.
    from datetime import datetime,timezone
    stamps=sorted({int(datetime.fromisoformat(x['time_utc']).timestamp()//3600*3600000) for x in acquisitions if x.get('status')=='processed'})
    if not stamps:return {'status':'withheld','reason':'No audited Landsat scene timestamps.'}
    col=ee.ImageCollection('ECMWF/ERA5_LAND/HOURLY').filterBounds(region).filterDate(start,end).filter(ee.Filter.inList('system:time_start',stamps));n=col.size().getInfo()
    if not n:return {'status':'withheld','reason':'No reanalysis hours available.'}
    names=['temperature_2m','dewpoint_temperature_2m','skin_temperature','u_component_of_wind_10m','v_component_of_wind_10m','volumetric_soil_water_layer_1']
    def calculate(i):
        t=i.select('temperature_2m').subtract(273.15);d=i.select('dewpoint_temperature_2m').subtract(273.15);rh=d.multiply(17.625).divide(d.add(243.04)).subtract(t.multiply(17.625).divide(t.add(243.04))).exp().multiply(100).clamp(0,100);wind=i.select('u_component_of_wind_10m').pow(2).add(i.select('v_component_of_wind_10m').pow(2)).sqrt()
        return t.rename('air_c').addBands(d.rename('dewpoint_c')).addBands(i.select('skin_temperature').subtract(273.15).rename('model_skin_c')).addBands(rh.rename('relative_humidity_pct')).addBands(wind.rename('wind_m_s')).addBands(i.select('volumetric_soil_water_layer_1').rename('soil_water_fraction'))
    proj=ee.Image(col.first()).select('temperature_2m').projection();mean=col.map(calculate).mean().reduceRegion(ee.Reducer.mean(),region,crs=proj,scale=proj.nominalScale(),maxPixels=1000000).getInfo()
    return {'status':'model_context','source':'ECMWF/ERA5_LAND/HOURLY','requested_hours':len(stamps),'available_hours':n,'means':mean,'limitations':'Coarse model context for Landsat acquisition hours; not QA-pixel matched and not LST validation.'}

def optical_context(ee,region,start,end):
    # Independent Sentinel-2 optical indices; clear observations only.
    col=ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterBounds(region).filterDate(start,end);n=col.size().getInfo()
    if not n:return {'status':'withheld','reason':'No Sentinel-2 product dates.'}
    def prep(i):
        scl=i.select('SCL');mask=scl.eq(4).Or(scl.eq(5));red=i.select('B4').multiply(.0001);nir=i.select('B8').multiply(.0001);green=i.select('B3').multiply(.0001);blue=i.select('B2').multiply(.0001);swir=i.select('B11').multiply(.0001)
        def ix(a,b,name):return a.subtract(b).divide(a.add(b)).updateMask(a.add(b).gt(.001)).rename(name)
        den=nir.add(red.multiply(6)).subtract(blue.multiply(7.5)).add(1);evi=nir.subtract(red).multiply(2.5).divide(den).updateMask(den.gt(.01)).rename('evi');return ix(nir,red,'ndvi').addBands(ix(swir,nir,'ndbi')).addBands(ix(green,nir,'ndwi')).addBands(evi).updateMask(mask)
    names=['ndvi','ndbi','ndwi','evi'];c=earth.uniform_float(col.map(prep),names);proj=ee.Projection(earth.CRS).atScale(100);land=earth.land_mask(ee).reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(proj).gte(.8);value=c.median().updateMask(c.count().gte(2)).updateMask(land);a=ee.Image.pixelArea().updateMask(land);support=a.updateMask(value.select('ndvi').mask()).rename('observed');stats=value.addBands(a.rename('land')).addBands(support).reduceRegion(ee.Reducer.mean().combine(ee.Reducer.sum(),sharedInputs=True),region,crs=proj,scale=100,maxPixels=10000000,tileScale=4).getInfo();den=stats.get('land_sum') or 0;cov=(stats.get('observed_sum') or 0)/den if den else 0
    return {'status':'research_context' if cov else 'withheld','source':'COPERNICUS/S2_SR_HARMONIZED','scene_count':n,'ndvi_coverage':cov,'indices':{k:stats.get(k+'_mean') for k in names} if cov else {},'limitations':'Independent clear optical scene median, not temporal quality-qualified thermal support. Scene counts may include overlapping tiles.'}


def geographic_context(ee,region,start,end):
    """Independent terrain and rainfall context. Coarse rainfall is not a thermal measurement."""
    outputs={}
    dem=ee.Image('USGS/SRTMGL1_003').select('elevation');terrain=dem.addBands(ee.Terrain.slope(dem).rename('slope'))
    outputs['terrain']={'source':'USGS/SRTMGL1_003','statistics':terrain.reduceRegion(ee.Reducer.mean().combine(ee.Reducer.minMax(),sharedInputs=True),region,scale=90,crs=earth.CRS,maxPixels=10000000).getInfo(),'limitation':'Static terrain context, not a causal estimate.'}
    c=ee.ImageCollection('UCSB-CHG/CHIRPS/DAILY').filterBounds(region).filterDate(start,end);n=c.size().getInfo()
    from datetime import date
    days=(date.fromisoformat(end)-date.fromisoformat(start)).days
    outputs['rainfall']={'source':'UCSB-CHG/CHIRPS/DAILY','product_days':n,'requested_days':days,'period_rainfall_mm':None,'status':'withheld'}
    if n==days:
        v=c.select('precipitation').sum().reduceRegion(ee.Reducer.mean(),region,scale=5566,maxPixels=1000000).getInfo().get('precipitation')
        if finite(v):outputs['rainfall'].update(period_rainfall_mm=v,status='coarse_context')
    return outputs
