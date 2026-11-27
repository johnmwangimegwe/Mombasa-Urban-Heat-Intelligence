"""Same-scene urban-rural contrast on reviewed reference polygons. Research only."""
import json, math, statistics
from pathlib import Path
from . import earth
from .quality import STRICT,finite
from .config import ROOT

def calculate(ee,city,region,start,end):
    path=ROOT/'data'/'boundaries'/'rural-reference.geojson'
    if not path.is_file():return {'status':'reference_required','reason':'Provide reviewed rural polygons and documented elevation/coastal comparability; no automatic reference selection.'}
    d=json.loads(path.read_text());refs=[f for f in d['features'] if f['properties'].get('city')==city and f['properties'].get('approved_for_research') is True and f['properties'].get('source') and f['properties'].get('selection_rationale') and f['properties'].get('reviewer')]
    if not refs:return {'status':'reference_required','reason':'No reviewed rural reference for this city.'}
    from shapely.geometry import shape
    for f in refs:
        g=shape(f['geometry'])
        if not g.is_valid or g.is_empty or g.geom_type not in ('Polygon','MultiPolygon'):raise ValueError('Invalid rural geometry')
    rural=ee.FeatureCollection([ee.Feature(ee.Geometry(f['geometry'])) for f in refs]).geometry();rural=rural.difference(region,10)
    if rural.area(10).getInfo()<=0:return {'status':'reference_required','reason':'Rural reference overlaps city entirely.'}
    if rural.difference(region.buffer(50000,100),100).area(100).getInfo()>10000:return {'status':'reference_required','reason':'Rural reference must lie within 50 km of county.'}
    wc=ee.ImageCollection(earth.SOURCES[3]).first().select('Map');proj=ee.Projection(earth.CRS).atScale(100);land=earth.land_mask(ee).reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(proj).gte(.8)
    def frac(img):return img.reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(proj)
    urban_mask=frac(wc.eq(50)).gte(.8).And(land);rural_mask=frac(wc.eq(50)).lte(.1).And(frac(wc.eq(10).Or(wc.eq(20)).Or(wc.eq(30)).Or(wc.eq(40))).gte(.8)).And(land)
    elev=ee.Image('USGS/SRTMGL1_003').select('elevation'); elev_u=elev.updateMask(urban_mask).reduceRegion(ee.Reducer.mean(),region,scale=100,crs=proj,maxPixels=10000000).getInfo().get('elevation');elev_r=elev.updateMask(rural_mask).reduceRegion(ee.Reducer.mean(),rural,scale=100,crs=proj,maxPixels=10000000).getInfo().get('elevation')
    if not finite(elev_u) or not finite(elev_r) or abs(elev_u-elev_r)>50:return {'status':'reference_rejected','reason':'Urban-rural mean elevation difference exceeds 50 m or missing elevation','urban_elevation_m':elev_u,'rural_elevation_m':elev_r}
    col=ee.ImageCollection(earth.SOURCES[0]).merge(ee.ImageCollection(earth.SOURCES[1])).filterBounds(region).filterDate(start,end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'));ids=col.reduceColumns(ee.Reducer.toList(2),['system:index','system:time_start']).get('list').getInfo() or []
    rows=[]
    def summarize(t,g,m):
        a=ee.Image.pixelArea().updateMask(m);v=t.updateMask(m);s=a.rename('eligible').addBands(a.updateMask(v.mask()).rename('valid')).addBands(v.multiply(a).rename('weighted')).reduceRegion(ee.Reducer.sum(),g,crs=proj,scale=100,maxPixels=10000000,tileScale=4).getInfo();e=s.get('eligible') or 0;v=s.get('valid') or 0;return (s['weighted']/v if v and finite(s.get('weighted')) else None,v/e if e else 0)
    for ix,ts in ids:
        im=ee.Image(earth.aggregate_scene(ee,ee.Image(col.filter(ee.Filter.eq('system:index',ix)).first()),STRICT)).select('lst');u,uc=summarize(im,region,urban_mask);r,rc=summarize(im,rural,rural_mask);rows.append({'product':ix,'time_ms':ts,'urban_c':u,'rural_c':r,'urban_coverage':uc,'rural_coverage':rc,'contrast_c':u-r if finite(u) and finite(r) and min(uc,rc)>=.6 else None})
    from datetime import datetime,timezone
    by_date={}
    for row in rows:
        if finite(row['contrast_c']):by_date.setdefault(datetime.fromtimestamp(row['time_ms']/1000,timezone.utc).date().isoformat(),[]).append(row['contrast_c'])
    # No unpaired annual subtraction; equal date weighting, then equal month weighting.
    by_month={}
    for d,v in by_date.items():by_month.setdefault(d[:7],[]).append(statistics.mean(v))
    from .quality import month_windows
    enough=len(by_date)>=3 and len(by_month)>=math.ceil(.75*len(month_windows(start,end)))
    return {'status':'research_only' if enough else 'insufficient_matched_support','suhi_c':statistics.mean(statistics.mean(v) for v in by_month.values()) if enough else None,'matched_dates':len(by_date),'matched_months':len(by_month),'rows':rows,'urban_elevation_m':elev_u,'rural_elevation_m':elev_r,'reference_sources':[f['properties']['source'] for f in refs],'limitations':'Same Landsat scene, strict QA, >=60% class-specific coverage, reviewed reference, elevation check only; coastal/meteorological equivalence requires reviewer evidence. Not policy approval.'}
