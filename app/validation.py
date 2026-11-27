"""Independent thermal evidence; no sensor fusion or policy approval by default.
Run as python -m app.validation --city Mombasa --start ... --end ... .
The dashboard reads these persisted reports. Each remote step can fail independently.
"""
import argparse, json, math, statistics, hashlib, logging
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from .config import ROOT, setting
from .quality import finite, month_windows, STRICT, VERSION
from . import earth
LOG=logging.getLogger(__name__)
CATALOG='https://developers.google.com/earth-engine/datasets/catalog/'
PRODUCTS=[{'sensor':'ECOSTRESS','asset':'NASA/ECOSTRESS/L2T_LSTE/V2','family':'ECOSTRESS','scale':70,'phase':'variable','kind':'eco'}]
for platform,prefix,base in [('Terra TES','MOD21','MODIS/061/'),('Aqua TES','MYD21','MODIS/061/'),('Suomi NPP VIIRS','VNP21','NASA/VIIRS/002/'),('NOAA-20 VIIRS','VJ121','NASA/VIIRS/002/'),('NOAA-21 VIIRS','VJ221','NASA/VIIRS/002/')]:
    for phase,suffix in [('day','D'),('night','N')]:
        PRODUCTS.append(dict(sensor=platform,asset=base+prefix+'A1'+suffix,family={'MOD21':'MODIS Terra','MYD21':'MODIS Aqua'}.get(prefix,platform),scale=1000,phase=phase,kind='tes'))
EXTERNAL=[('Sentinel-3A/3B SLSTR','https://browser.dataspace.copernicus.eu/'),('Copernicus hourly LST','https://land.copernicus.eu/'),('EUMETSAT LSA SAF','https://lsa-saf.eumetsat.int/en/data/data-access/'),('ESA CCI LST','https://climate.esa.int/en/projects/land-surface-temperature/')]

def utc(t):return datetime.fromtimestamp(t/1000,timezone.utc).isoformat()
def check_window(city,start,end):
    if city not in earth.ZONES or not 1<=(date.fromisoformat(end)-date.fromisoformat(start)).days<=366 or date.fromisoformat(end)>date.today()+timedelta(days=1):raise ValueError('Use a supported city and an increasing date window of at most 366 days.')
def report_path(city,start,end):return ROOT/'data'/'validation'/f'{city.lower()}_{start}_{end}.json'
def save(path,report):
    path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)
def load_report(city,start,end):
    p=report_path(city,start,end)
    if not p.is_file():return None
    try:r=json.loads(p.read_text(encoding='utf-8'))
    except (OSError,ValueError):return None
    if r.get('method_fingerprint')!=VERSION or r.get('boundary_fingerprint')!=boundary_fingerprint() or (r.get('city'),r.get('start'),r.get('end'))!=(city,start,end):return None
    return r

def boundary_fingerprint():
    p=setting('BOUNDARY_FILE');r=ROOT/'data'/'boundaries'/'rural-reference.geojson'; parts=[Path(p).read_bytes() if p else earth.SOURCES[4].encode(),r.read_bytes() if r.is_file() else b'no rural reference'];return hashlib.sha256(b'\0'.join(parts)).hexdigest()

def eco_prep(ee,i,max_error_k=3,allow_degraded_error=False):
    t=i.select('LST').subtract(273.15);u=i.select('LST_err');q=i.select('QC').toInt()
    mask=q.bitwiseAnd(253 if allow_degraded_error else 255).eq(0).And(i.select('cloud').toInt().bitwiseAnd(1).eq(0)).And(i.select('water').toInt().bitwiseAnd(1).eq(0)).And(u.gte(0)).And(u.lte(max_error_k)).And(i.select('view_zenith').abs().lte(40)).And(i.select('EmisWB').gt(0)).And(i.select('EmisWB').lte(1)).And(t.gte(-60)).And(t.lte(90))
    return ee.Image(t.rename('lst').addBands(u.rename('error')).updateMask(mask).toFloat().copyProperties(i,['system:time_start']))

def eco_aggregate(ee,i,native,dst,max_error_k=3):
    i=ee.Image(i);src=i.select('LST').projection();x=eco_prep(ee,i,max_error_k,False).select('lst').updateMask(land_at(ee,native,src)).setDefaultProjection(src)
    fraction=x.mask().unmask(0,False).setDefaultProjection(src).reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(dst)
    return ee.Image(x.reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(dst).updateMask(fraction.gte(.8)).updateMask(land_at(ee,native,dst)).rename('lst').toFloat().copyProperties(i,['system:time_start']))

def tes_prep(ee,i):
    # The catalogue assets already contain physical Kelvin; no extra 0.02 multiplication.
    # TES accuracy bits are reversed relative to MOD11: 3 is best and 0 is poor.
    t=i.select('LST_1KM').subtract(273.15);q=i.select('QC').toInt()
    mask=q.bitwiseAnd(3).eq(0).And(q.rightShift(2).bitwiseAnd(3).eq(0)).And(q.rightShift(4).bitwiseAnd(3).eq(0)).And(q.rightShift(12).bitwiseAnd(3).gte(2)).And(q.rightShift(14).bitwiseAnd(3).gte(1)).And(t.gte(-60)).And(t.lte(90))
    return ee.Image(t.updateMask(mask).rename('lst').toFloat().copyProperties(i,['system:time_start']))

def stats_reducer(ee):return ee.Reducer.mean().combine(ee.Reducer.minMax(),sharedInputs=True).combine(ee.Reducer.percentile([5,25,50,75,95]),sharedInputs=True)
def land_at(ee,native,projection):return native.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=65536).reproject(projection).gte(.8)
def date_collection(ee,col,names,projection):
    days=ee.List(col.aggregate_array('system:time_start')).map(lambda t:ee.Date(t).format('YYYY-MM-dd')).distinct().sort()
    images=days.map(lambda d:col.filterDate(ee.Date(d),ee.Date(d).advance(1,'day')).median().setDefaultProjection(projection).set('system:time_start',ee.Date(d).millis()))
    return earth.uniform_float(ee.ImageCollection.fromImages(images),names)

def context_graph(ee,col,region,native,start,end,projection):
    """Research subset with >=3 distinct dates and >=50% of requested months.
    Daily composites preserve distinct dates. Independent products never replace Landsat.
    """
    land=land_at(ee,native,projection); area=ee.Image.pixelArea().updateMask(land)
    day=date_collection(ee,col,['lst'],projection); placeholder=earth.empty(ee,['lst']).setDefaultProjection(projection)
    day=earth.uniform_float(day.merge(ee.ImageCollection.fromImages([placeholder.set('system:time_start',0)])),['lst'])
    monthly=[]
    for a,b in month_windows(start,end):
        g=earth.uniform_float(day.filterDate(a,b).merge(ee.ImageCollection.fromImages([placeholder])),['lst']);monthly.append(g.median().setDefaultProjection(projection))
    mc=earth.uniform_float(ee.ImageCollection.fromImages(monthly),['lst']); dates=day.count().unmask(0,False); months=mc.count().unmask(0,False)
    support=dates.gte(3).And(months.gte(math.ceil(len(monthly)*.5))).And(land)
    temp=mc.mean().updateMask(support)
    bands=area.rename('eligible').addBands(area.updateMask(support).rename('supported')).addBands(temp.multiply(area).rename('weighted')).addBands(dates.multiply(area).updateMask(support).rename('date_area')).addBands(months.multiply(area).updateMask(support).rename('month_area')).addBands(area.updateMask(dates.gt(0)).rename('candidate'))
    full=support.And(months.eq(len(monthly)))
    bands=bands.addBands(area.updateMask(full).rename('all_months_supported'))
    for im,(a,b) in zip(monthly,month_windows(start,end)):
        bands=bands.addBands(area.updateMask(im.mask()).rename('month_'+a[:7].replace('-','_')))
    return bands.reduceRegion(ee.Reducer.sum(),region,crs=projection,scale=projection.nominalScale(),maxPixels=10000000,tileScale=4)

def contexts(ee,region,native,start,end,checkpoint=lambda:None,output=None,products=None):
    rows=output if output is not None else []
    # Reference denominator is the same fixed 100 m land grid used by Landsat.
    refproj=ee.Projection(earth.CRS).atScale(earth.SCALE)
    try:ref=(ee.Image.pixelArea().updateMask(land_at(ee,native,refproj)).reduceRegion(ee.Reducer.sum(),region,crs=refproj,scale=earth.SCALE,maxPixels=10000000,tileScale=4).getInfo().get('area') or 0)
    except Exception:ref=0;LOG.exception('Reference land denominator unavailable')
    for p in (PRODUCTS if products is None else products):
        expected={'day','night'} if p['kind']=='eco' else {p['phase']}
        existing=[r for r in rows if r.get('asset')==p['asset']]
        if {r['phase'] for r in existing if r.get('status')!='request_failed'}>=expected:continue
        rows[:]=[r for r in rows if r.get('asset')!=p['asset']]
        print('Independent product:',p['asset'],flush=True)
        try:
            raw=ee.ImageCollection(p['asset']).filterBounds(region).filterDate(start,end);n=raw.size().getInfo()
            phases=['day','night'] if p['kind']=='eco' else [p['phase']]
            for phase in phases:
                row={**p,'phase':phase,'scene_count':n,'status':'withheld','source_url':CATALOG+p['asset'].replace('/','_'),'lst_c':None,'coverage':None,'reason':'no product dates'}
                try:
                    if n:
                        if p['kind']=='eco':
                            lon=ee.Number(region.centroid(100).coordinates().get(0));offset=lon.divide(15)
                            def add_hour(i):return i.set('solar_hour',ee.Number(i.get('system:time_start')).divide(3600000).add(offset).mod(24))
                            raw_phase=raw.map(add_hour).filter(ee.Filter.And(ee.Filter.gte('solar_hour',7),ee.Filter.lt('solar_hour',17)) if phase=='day' else ee.Filter.Or(ee.Filter.lt('solar_hour',5),ee.Filter.gte('solar_hour',19)))
                            row['scene_count']=raw_phase.size().getInfo();proj=ee.Projection(earth.CRS).atScale(100);col=raw_phase.map(lambda i:eco_aggregate(ee,i,native,proj,3));row['qa_profile']='ECOSTRESS good QC, maximum reported error 3 K; cloud, water and view angle screened'
                        else:
                            raw_phase=raw;col=raw.map(lambda i:tes_prep(ee,i));proj=ee.Image(raw.first()).select('LST_1KM').projection();row['qa_profile']='TES mandatory good, good radiometric data, cloud-free, emissivity accuracy <=0.015 and LST category <=2 K'
                        if row['scene_count']:
                            def reduce_context(collection):
                                st=context_graph(ee,collection,region,native,start,end,proj).getInfo();eligible=st.get('eligible') or 0;valid=st.get('supported') or 0
                                result=dict(lst_c=None,status='withheld',eligible_km2=eligible/1e6,supported_km2=valid/1e6,coverage=valid/eligible if eligible else 0,candidate_coverage=(st.get('candidate') or 0)/eligible if eligible else 0,mean_dates=(st.get('date_area') or 0)/valid if valid else None,mean_months=(st.get('month_area') or 0)/valid if valid else None,reason='insufficient screened dates or months',reference_land_coverage=min(1,valid/ref) if ref else None,all_months_coverage=min(1,(st.get('all_months_supported') or 0)/ref) if ref else None,requested_months=len(month_windows(start,end)),monthly_availability=[{'month':a[:7],'coverage':min(1,(st.get('month_'+a[:7].replace('-','_')) or 0)/ref) if ref else None} for a,b in month_windows(start,end)])
                                if valid and finite(st.get('weighted')):result.update(status='research_only',lst_c=st['weighted']/valid,reason='Observed subset; phase-specific context, not common-time validation')
                                return result
                            base=reduce_context(col);row.update(base)
                            if p['kind']=='eco':
                                row['strict_error_profile']={**base,'max_error_k':3}
                                # Sensitivity is explicitly separate and never upgrades the strict result.
                                if not finite(base.get('lst_c')):
                                    try:
                                        alt=reduce_context(raw_phase.map(lambda i:eco_aggregate(ee,i,native,proj,5)));row['sensitivity_profile']={**alt,'max_error_k':5}
                                        if finite(alt.get('lst_c')):row.update(alt,qa_profile='ECOSTRESS research sensitivity: 5 K maximum reported error; all original good QC flags retained')
                                    except Exception:
                                        LOG.exception('ECOSTRESS sensitivity failed');row['sensitivity_profile']={'status':'request_failed','reason':'Earth Engine sensitivity reduction failed'}

                    rows.append(row)
                except Exception:
                    LOG.exception('Independent thermal reduction failed: %s %s',p['asset'],phase);rows.append({**row,'status':'request_failed','reason':'Earth Engine reduction failed; see terminal logs'})
                checkpoint()
        except Exception:
            LOG.exception('Independent thermal inventory failed: %s',p['asset']);rows.append({**p,'status':'request_failed','reason':'Product inventory failed; see terminal logs','lst_c':None});checkpoint()
    return rows

def zones(ee,city,region):
    # Same geometry definition as application. Approved custom sources retain provenance.
    fs=[ee.Feature(region,{'name':city,'source':boundary_fingerprint()})]; custom={}
    if setting('BOUNDARY_FILE'):
        for f in json.loads(Path(setting('BOUNDARY_FILE')).read_text(encoding='utf-8'))['features']:
            p=f['properties']
            if p.get('city')==city and p.get('type') in ('ward','subcounty','zone'):custom[p['name']]=f
    for name,(lon,lat) in earth.ZONES[city].items():
        f=custom.get(name);g=ee.Geometry(f['geometry']) if f else ee.Geometry.Point([lon,lat]).buffer(1000,10)
        fs.append(ee.Feature(g.intersection(region,10),{'name':name,'source':f['properties']['source'] if f else '1 km study buffer'}))
    return ee.FeatureCollection(fs)

def landsat_diagnostic_graph(ee,i,land):
    qa=i.select('QA_PIXEL');dn=i.select('ST_B10');temp=dn.multiply(.00341802).add(149).subtract(273.15);u=i.select('ST_QA').multiply(.01);d=i.select('ST_CDIST').multiply(.01);emis=i.select('ST_EMIS').multiply(.0001)
    clear=qa.bitwiseAnd(63).eq(0).And(qa.bitwiseAnd(128).eq(0)).And(qa.rightShift(8).bitwiseAnd(3).lt(2)).And(i.select('QA_RADSAT').eq(0)).And(dn.gt(0)).And(emis.gt(0)).And(temp.gte(-60)).And(temp.lte(90)).And(land)
    research=clear.And(u.lte(5)).And(d.gte(1));strict=clear.And(u.lte(3)).And(d.gte(1));a=ee.Image.pixelArea().updateMask(land)
    b=[temp.updateMask(clear).rename('clear_lst'),temp.updateMask(research).rename('research_lst'),temp.updateMask(strict).rename('strict_lst'),u.rename('st_qa_k'),d.rename('cloud_km'),emis.rename('emissivity')]
    for band,scale,name in [('ST_EMSD',.0001,'emis_sd'),('ST_ATRAN',.0001,'transmittance'),('ST_TRAD',.001,'thermal_radiance'),('ST_URAD',.001,'upwelling'),('ST_DRAD',.001,'downwelling')]:b.append(i.select(band).multiply(scale).rename(name))
    science=ee.Image.cat(b).updateMask(clear)
    support=a.rename('land_m2').addBands(a.multiply(clear.unmask(0,False)).rename('clear_m2')).addBands(a.multiply(research.unmask(0,False)).rename('research_m2')).addBands(a.multiply(strict.unmask(0,False)).rename('strict_m2'))
    return science.addBands(support)

def acquisition_rows(ee,region,areas,native,start,end,output,checkpoint):
    # Native delivered grid (30 m samples, effective thermal resolution ~100 m).
    # Compare native reduction with app 100 m reduction; neither is a ground reference.
    for asset in earth.SOURCES[:2]:
        col=ee.ImageCollection(asset).filterBounds(region).filterDate(start,end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
        inventory=col.reduceColumns(ee.Reducer.toList(2),['system:index','system:time_start']).get('list').getInfo() or []
        for ix,ts in inventory:
            try:
                i=ee.Image(col.filter(ee.Filter.eq('system:index',ix)).first());proj=i.select('ST_B10').projection();land=land_at(ee,native,proj);g=landsat_diagnostic_graph(ee,i,land)
                rd=stats_reducer(ee).combine(ee.Reducer.sum(),sharedInputs=True)
                result=g.reduceRegions(collection=areas,reducer=rd,crs=proj,scale=30,tileScale=4).getInfo()['features']
                native_stats=[f['properties'] for f in result]
                from dataclasses import replace
                gridproj=ee.Projection(earth.CRS).atScale(100);g100=earth.aggregate_scene(ee,i,STRICT,native).select('lst').rename('strict_lst').addBands(earth.aggregate_scene(ee,i,replace(STRICT,max_st_uncertainty_k=5),native).select('lst').rename('research_lst'));cmp=g100.reduceRegions(collection=areas,reducer=ee.Reducer.mean(),crs=gridproj,scale=100,tileScale=4).getInfo()['features'];lookup={f['properties']['name']:f['properties'] for f in cmp}
                for row in native_stats:
                    # Keep area sums and physical-variable distribution statistics, not meaningless sums of temperatures.
                    x={k:v for k,v in row.items() if not k.endswith('_sum') or '_m2_' in k};den=x.get('land_m2_sum') or 0
                    x.update({p+'_coverage':(x.get(p+'_m2_sum') or 0)/den if den else 0 for p in ('clear','research','strict')});x['grid_100m']=lookup.get(row['name']);output.append(dict(product=asset+'/'+ix,time_utc=utc(ts),status='processed',**x))
            except Exception:
                LOG.exception('Acquisition audit failed %s',ix);output.append({'product':asset+'/'+ix,'time_utc':utc(ts),'status':'request_failed'})
            checkpoint();print('Acquisition audited:',asset,ix,flush=True)
    return output

def agreement(a,b):
    pairs=[(float(x),float(y)) for x,y in zip(a,b) if finite(x) and finite(y)]; n=len(pairs)
    if not n:return {'count':0,'bias_c':None,'mae_c':None,'rmse_c':None,'correlation':None}
    xs,ys=zip(*pairs);d=[x-y for x,y in pairs];return dict(count=n,bias_c=statistics.mean(d),mae_c=statistics.mean(map(abs,d)),rmse_c=math.sqrt(statistics.mean(v*v for v in d)),correlation=statistics.correlation(xs,ys) if n>=3 and len(set(xs))>1 and len(set(ys))>1 else None)

def match_graph(ee,a,b,native,region,scale=300):
    """Same fine sampling grid then joint mask, area-aggregate to 300 m support.
    Restrict to >=80% land and >=80% jointly observed fine samples per coarse cell.
    The fine grid is not additional independent thermal resolution.
    """
    proj=ee.Projection(earth.CRS).atScale(30);coarse=ee.Projection(earth.CRS).atScale(scale)
    x=a.select('lst').reproject(proj);y=b.select('lst').reproject(proj);land=land_at(ee,native,proj)
    joint=x.mask().And(y.mask()).And(land).unmask(0,False).setDefaultProjection(proj)
    land_fraction=land.unmask(0,False).reduceResolution(ee.Reducer.mean(),maxPixels=4096).reproject(coarse)
    support=joint.reduceResolution(ee.Reducer.mean(),maxPixels=4096).reproject(coarse)
    valid=land_fraction.gte(.8).And(support.gte(.8))
    x=x.updateMask(joint).reduceResolution(ee.Reducer.mean(),maxPixels=4096).reproject(coarse).updateMask(valid).rename('a');y=y.updateMask(joint).reduceResolution(ee.Reducer.mean(),maxPixels=4096).reproject(coarse).updateMask(valid).rename('b')
    return x.addBands(y).addBands(class_grid(ee,native,coarse)).sample(region=region,projection=coarse,scale=scale,dropNulls=True,geometries=True,tileScale=4)

def match_eco(ee,region,native,start,end,out,checkpoint,area_shapes=None):
    from dataclasses import replace
    eco=ee.ImageCollection(PRODUCTS[0]['asset']).filterBounds(region).filterDate(start,end)
    ei=eco.reduceColumns(ee.Reducer.toList(2),['system:index','system:time_start']).get('list').getInfo() or []
    for asset in earth.SOURCES[:2]:
        ls=ee.ImageCollection(asset).filterBounds(region).filterDate(start,end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'));li=ls.reduceColumns(ee.Reducer.toList(2),['system:index','system:time_start']).get('list').getInfo() or []
        for ix,t in li:
            candidates=[(j,u) for j,u in ei if abs(u-t)<=30*60000 and utc(u)[:10]==utc(t)[:10]]
            base=dict(landsat=asset+'/'+ix,time_utc=utc(t),common_grid_m=300,candidate_count=len(candidates))
            if not candidates:
                out.append({**base,'status':'no_common_time','reason':'No ECOSTRESS scene within 30 minutes on the same UTC date.'});checkpoint();continue
            j,u=min(candidates,key=lambda v:(abs(v[1]-t),v[0]));base.update(reference=PRODUCTS[0]['asset']+'/'+j,reference_time_utc=utc(u),offset_minutes=(u-t)/60000)
            for profile,policy,err,allow in [('strict_pair',STRICT,3,False),('research_pair',replace(STRICT,max_st_uncertainty_k=5),5,False)]:
                row={**base,'profile':profile,'status':'withheld'}
                try:
                    a=earth.prep(ee,ee.Image(ls.filter(ee.Filter.eq('system:index',ix)).first()),policy);b=eco_prep(ee,ee.Image(eco.filter(ee.Filter.eq('system:index',j)).first()),err,allow)
                    fs=match_graph(ee,a,b,native,region).getInfo()['features'];pairs=[dict(a=f['properties']['a'],b=f['properties']['b'],coordinate=f['geometry']['coordinates'],land_class=f['properties'].get('land_class',-1)) for f in fs];m=agreement([v['a'] for v in pairs],[v['b'] for v in pairs]);row.update(metrics=m,pairs=pairs,class_metrics=class_metrics(pairs),area_metrics=area_metrics(pairs,area_shapes),status='matched_research' if m['count']>=10 else 'insufficient_common_cells',reason='Independent consistency only; nominal scene timestamps and footprint sampling do not establish absolute accuracy.')
                except Exception:LOG.exception('ECOSTRESS matchup failed');row.update(status='request_failed',reason='Earth Engine request failed')
                out.append(row);checkpoint()
    return out

def class_grid(ee,native,proj):
    wc=ee.ImageCollection(earth.SOURCES[3]).first().select('Map');land=land_at(ee,native,proj)
    klass=ee.Image.constant(-1).rename('land_class').setDefaultProjection(proj)
    for code in (10,20,30,40,50,60,90,95):
        frac=wc.eq(code).And(native).reduceResolution(ee.Reducer.mean(),maxPixels=65536).reproject(proj)
        klass=klass.where(frac.gte(.8),code)
    return klass.updateMask(land).rename('land_class')

def class_metrics(pairs):
    out=[]
    for k in sorted({p.get('land_class',-1) for p in pairs}):
        ps=[p for p in pairs if p.get('land_class',-1)==k];m=agreement([p['a'] for p in ps],[p['b'] for p in ps])
        out.append({'class_code':k,'status':'descriptive' if len(ps)>=10 else 'insufficient_common_cells','metrics':m if len(ps)>=10 else {'count':len(ps)},'source':'ESA WorldCover 2021; >=80% pure class; -1 is mixed/other'})
    return out

def area_metrics(pairs,area_shapes):
    # Cells selected by centroid; these are local consistency diagnostics, not
    # area-representative estimates. 1 km cells may overlap several study buffers.
    if not area_shapes:return []
    from shapely.geometry import Point
    out=[]
    for name,geometry in area_shapes.items():
        ps=[p for p in pairs if p.get('coordinate') and geometry.covers(Point(p['coordinate']))]
        m=agreement([p['a'] for p in ps],[p['b'] for p in ps])
        out.append({'area':name,'status':'descriptive' if m['count']>=10 else 'insufficient_common_cells','metrics':m if m['count']>=10 else {'count':m['count']},'limitation':'Matched cell centroids inside study geometry; not representative area coverage or absolute accuracy.'})
    return out

def modis_time_graph(ee,landsat,modis,native,region,utc_ms,profile):
    """Time-screened daily MOD11 view-time diagnostic at native coarse footprint.
    The view time is local solar time (UTC + longitude/15), 0.1 hour units.
    Reserve 3 minutes for the stored time quantization. Daily retrieval may
    summarize multiple views, so this is not an instantaneous matchup.
    """
    from dataclasses import replace
    from .diagnostics import modis_qc
    research=profile=='research_pair';policy=replace(STRICT,max_st_uncertainty_k=5) if research else STRICT
    ls=ee.Image(landsat);m=ee.Image(modis);src=ls.select('ST_B10').projection();dst=m.select('LST_Day_1km').projection()
    t=earth.prep(ee,ls,policy).select('lst').updateMask(land_at(ee,native,src)).setDefaultProjection(src)
    coarse=t.reduceResolution(ee.Reducer.mean(),maxPixels=65536).reproject(dst)
    support=t.mask().unmask(0,False).setDefaultProjection(src).reduceResolution(ee.Reducer.mean(),maxPixels=65536).reproject(dst)
    ref=ee.Image(modis_qc(ee,m,'Day',1 if research else 0,research)).rename('b')
    view=m.select('Day_view_time').multiply(.1);angle=m.select('Day_view_angle').subtract(65).abs()
    solar=ee.Image.pixelLonLat().select('longitude').divide(15).add((utc_ms/3600000)%24).mod(24).reproject(dst)
    delta=view.subtract(solar).add(12).mod(24).subtract(12).multiply(60).rename('time_offset_min')
    good=land_at(ee,native,dst).And(support.gte(.8)).And(ref.mask()).And(view.gt(0)).And(view.lt(24)).And(angle.lte(40)).And(delta.abs().lte(27))
    return coarse.rename('a').addBands(ref).addBands(delta).addBands(class_grid(ee,native,dst)).updateMask(good).sample(region=region,projection=dst,dropNulls=True,geometries=True,tileScale=4)

def match_modis(ee,region,native,start,end,out,checkpoint,area_shapes=None):
    collections={a:ee.ImageCollection(a).filterBounds(region).filterDate(start,end) for a in (earth.SOURCES[5],earth.SOURCES[8])}
    dates={a:{utc(t)[:10] for t in c.aggregate_array('system:time_start').getInfo() or []} for a,c in collections.items()}
    for asset in earth.SOURCES[:2]:
        ls=ee.ImageCollection(asset).filterBounds(region).filterDate(start,end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
        li=ls.reduceColumns(ee.Reducer.toList(2),['system:index','system:time_start']).get('list').getInfo() or []
        for ix,t in li:
            d=utc(t)[:10];i=ee.Image(ls.filter(ee.Filter.eq('system:index',ix)).first());graphs=[];bases=[]
            for a,c in collections.items():
                for profile in ('strict_pair','research_pair'):
                    base={'landsat':asset+'/'+ix,'reference':a+'/'+d,'time_utc':utc(t),'profile':profile,'common_grid_m':1000,'comparison_type':'daily_view_time_context','reason':'MOD11 daily retrieval; local-solar mean view time within 27 min, allowing 3 min quantization. Not instantaneous or field validation.'}
                    if d not in dates[a]:out.append({**base,'status':'no_same_day_product'});continue
                    m=ee.Image(c.filterDate(d,ee.Date(d).advance(1,'day')).first());idx=len(bases);bases.append(base)
                    graphs.append(modis_time_graph(ee,i,m,native,region,t,profile).map(lambda f:f.set('pair_index',idx)))
            if graphs:
                try:
                    fs=ee.FeatureCollection(graphs).flatten().getInfo()['features']
                    for j,base in enumerate(bases):
                        pairs=[{**{k:f['properties'][k] for k in ('a','b','time_offset_min','land_class')},'coordinate':f['geometry']['coordinates']} for f in fs if f['properties']['pair_index']==j];m=agreement([v['a'] for v in pairs],[v['b'] for v in pairs]);out.append({**base,'status':'approximate_time_context' if m['count']>=10 else 'insufficient_common_cells','metrics':m,'pairs':pairs,'class_metrics':class_metrics(pairs),'area_metrics':area_metrics(pairs,area_shapes),'offset_minutes':statistics.mean(p['time_offset_min'] for p in pairs) if pairs else None})
                except Exception:
                    LOG.exception('MOD11 view-time diagnostic failed %s',ix);out.extend({**base,'status':'request_failed'} for base in bases)
            checkpoint();print('MOD11 view-time diagnostic:',ix,flush=True)
    return out

def land_cover_graph(ee,region,native,start,end):
    # WorldCover is a fixed 2021 reference, not a historical land-cover claim.
    wc=ee.ImageCollection(earth.SOURCES[3]).first().select('Map');proj=ee.Projection(earth.CRS).atScale(100);land=land_at(ee,native,proj)
    raw=ee.ImageCollection(earth.SOURCES[0]).merge(ee.ImageCollection(earth.SOURCES[1])).filterBounds(region).filterDate(start,end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
    col=earth.uniform_float(raw.map(lambda i:earth.aggregate_scene(ee,i,__import__('dataclasses').replace(STRICT,max_st_uncertainty_k=5),native).select('lst')),['lst']);col=earth.uniform_float(col.merge(ee.ImageCollection.fromImages([earth.empty(ee,['lst']).set('system:time_start',0)])),['lst']);days=date_collection(ee,col,['lst'],proj)
    # use same monthly estimator as research temperature, independent class supports
    monthly=[]
    for a,b in month_windows(start,end):monthly.append(earth.uniform_float(days.filterDate(a,b).merge(ee.ImageCollection.fromImages([earth.empty(ee,['lst'])])),['lst']).median().setDefaultProjection(proj))
    mc=earth.uniform_float(ee.ImageCollection.fromImages(monthly),['lst']);t=mc.mean().updateMask(days.count().gte(2).And(mc.count().gte(math.ceil(.5*len(monthly)))).And(land));area=ee.Image.pixelArea();out=[]
    for code,label in [(10,'tree cover'),(20,'shrubland'),(30,'grassland'),(40,'cropland'),(50,'built-up'),(60,'bare/sparse'),(90,'herbaceous wetland'),(95,'mangrove')]:
        fraction=wc.eq(code).reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(proj);m=fraction.gte(.8).And(land);bands=area.updateMask(m).rename('class_m2').addBands(area.updateMask(m.And(t.mask())).rename('observed_m2')).addBands(t.updateMask(m).multiply(area).rename('weighted'));out.append(ee.Feature(None,{'class_code':code,'class_name':label}).set(bands.reduceRegion(ee.Reducer.sum(),region,scale=100,crs=proj,maxPixels=10000000,tileScale=4)))
    return ee.FeatureCollection(out)

def land_cover(ee,region,native,start,end):
    result=[]
    for f in land_cover_graph(ee,region,native,start,end).getInfo()['features']:
        x=f['properties'];a=x.get('class_m2') or 0;b=x.get('observed_m2') or 0;result.append({**x,'coverage':b/a if a else None,'lst_c':x['weighted']/b if b and finite(x.get('weighted')) else None,'status':'research_only' if b else 'withheld','source':'ESA WorldCover 2021; only cells >=80% class purity'})
    return result

def monthly_scene_distributions(rows):
    buckets={}
    for row in rows:
        if row.get('status')!='processed' or not finite(row.get('research_lst_p50')):continue
        # separate sensors, areas and months; retain same-day scene counts explicitly.
        k=(row['name'],row['product'].split('/')[1],row['time_utc'][:7]);buckets.setdefault(k,[]).append(row['research_lst_p50'])
    result=[]
    for (area,sensor,month),v in sorted(buckets.items()):
        q=statistics.quantiles(v,n=4,method='inclusive') if len(v)>1 else [v[0]]*3
        result.append(dict(area=area,sensor=sensor,month=month,scene_count=len(v),minimum=min(v),q1=q[0],median=q[1],q3=q[2],maximum=max(v)))
    return result

def date_block_summary(rows):
    # Equal date weight; bootstrap dates, not individual correlated pixels. No CI if too few dates.
    import random
    grouped={}
    for r in rows:
        if r.get('status')=='matched_research' and r.get('profile','strict_pair')=='strict_pair':grouped.setdefault(r['time_utc'][:10],[]).append(r['metrics']['bias_c'])
    v=[statistics.mean(x) for x in grouped.values()];n=len(v);out={'matched_dates':n,'mean_date_bias_c':statistics.mean(v) if v else None,'date_bootstrap_95pct_c':None,'limitation':'Dates resampled as blocks; does not eliminate autocorrelation between nearby dates or field error.'}
    if n>=10:
        rng=random.Random(287);b=sorted(statistics.mean(rng.choices(v,k=n)) for _ in range(2000));out['date_bootstrap_95pct_c']=[b[49],b[1949]]
    return out

def acquisition_review(rows):
    """Descriptive scene-level screening shifts, not causal or accuracy estimates."""
    groups={}
    for r in rows:
        if r.get('status')!='processed':continue
        k=(r['name'],r['product'].split('/')[1]);groups.setdefault(k,[]).append(r)
    out=[]
    for (area,sensor),rs in sorted(groups.items()):
        same=[r for r in rs if finite(r.get('clear_lst_p50')) and finite(r.get('research_lst_p50'))]
        diffs=[r['research_lst_p50']-r['clear_lst_p50'] for r in same]
        hot=[r['time_utc'] for r in rs if finite(r.get('research_lst_p50')) and r['research_lst_p50']>=45]
        em=[(r['research_lst_p50'],r['emissivity_p50']) for r in rs if finite(r.get('research_lst_p50')) and finite(r.get('emissivity_p50'))]
        out.append({'area':area,'sensor':sensor,'audited_scenes':len(rs),'paired_scene_medians':len(same),'median_screening_shift_c':statistics.median(diffs) if diffs else None,'hot_scene_dates':hot,'scene_median_emissivity_correlation':agreement([x[0] for x in em],[x[1] for x in em])['correlation'],'limitation':'Clear and screened medians may represent different pixels. Emissivity correlation is descriptive, not evidence of retrieval error or causation.'})
    return out

def run(city,start,end,*,acquisitions=True,products=True,match=True,classes=True,restart=False):
    check_window(city,start,end);path=report_path(city,start,end);ee=earth.initialize();region=earth.county(ee,city);native=earth.land_mask(ee)
    report=load_report(city,start,end) if not restart else None
    if report is None:
        if path.exists():
            import shutil
            tag=hashlib.sha256(path.read_bytes()).hexdigest()[:12];backup=path.parent/'history'/f'{path.stem}_{tag}.json';backup.parent.mkdir(exist_ok=True);shutil.copy2(path,backup)
        report={'city':city,'start':start,'end':end,'created_at':datetime.now(timezone.utc).isoformat(),'method_fingerprint':VERSION,'boundary_fingerprint':boundary_fingerprint(),'complete':False,'policy_status':'independent field validation and institutional review required','acquisitions':[],'products':[],'matchups':[],'modis_view_time':[],'land_cover':[],'external_sources':[{'sensor':n,'url':u,'status':'requires reviewed local import'} for n,u in EXTERNAL],'errors':{},'completed_steps':[]}
    report.setdefault('modis_view_time',[]);report.setdefault('completed_steps',[]);report.setdefault('errors',{});report['complete']=False
    def checkpoint():save(path,report)
    def step(name,fn,list_key=None):
        if name in report['completed_steps']:return
        if list_key and name!='products':report[list_key]=[]
        report['errors'].pop(name,None);checkpoint();print('Scientific step:',name,flush=True)
        try:
            fn()
            if list_key and any(x.get('status')=='request_failed' for x in report[list_key]):report['errors'][name]='one or more requests failed; retry to resume'
            else:report['completed_steps'].append(name)
        except Exception:LOG.exception('%s failed',name);report['errors'][name]='request failed; see logs'
        checkpoint()
    checkpoint()
    if acquisitions:step('acquisitions',lambda:acquisition_rows(ee,region,zones(ee,city,region),native,start,end,report['acquisitions'],checkpoint),'acquisitions')
    if products:step('products',lambda:contexts(ee,region,native,start,end,checkpoint,report['products']),'products')
    if match:
        def matchup_with_areas(fn,key):
            from shapely.geometry import shape
            areas={f['properties']['name']:shape(f['geometry']) for f in zones(ee,city,region).getInfo()['features']}
            return fn(ee,region,native,start,end,report[key],checkpoint,areas)
        step('matchups',lambda:matchup_with_areas(match_eco,'matchups'),'matchups')
        step('modis_view_time',lambda:matchup_with_areas(match_modis,'modis_view_time'),'modis_view_time')
    if classes:
        step('land_cover',lambda:report.update(land_cover=land_cover(ee,region,native,start,end)))
        from .environment import hourly_context,optical_context,geographic_context
        step('hourly_model',lambda:report.update(hourly_context=hourly_context(ee,region,start,end,report['acquisitions'])))
        step('sentinel2',lambda:report.update(sentinel2_context=optical_context(ee,region,start,end)))
        step('geographic_context',lambda:report.update(geographic_context=geographic_context(ee,region,start,end)))
        from .rural_reference import calculate
        step('urban_rural',lambda:report.update(urban_rural=calculate(ee,city,region,start,end)))
    report['acquisition_review']=acquisition_review(report['acquisitions']);report['monthly_scene_distributions']=monthly_scene_distributions(report['acquisitions']);report['matchup_date_summary']={profile:date_block_summary([{**x,'profile':'strict_pair'} for x in report['matchups'] if x.get('profile')==profile]) for profile in ('strict_pair','research_pair')}
    required={'acquisitions','products','matchups','modis_view_time','land_cover','hourly_model','sentinel2','geographic_context','urban_rural'}
    report['complete']=required<=set(report['completed_steps']) and not report['errors'];report['all_steps_requested']=all((acquisitions,products,match,classes));report['requested_steps']={'acquisitions':acquisitions,'products':products,'matchups':match,'land_cover':classes};checkpoint();return report

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--city',choices=earth.ZONES,default='Mombasa');p.add_argument('--start',default='2025-01-01');p.add_argument('--end',default='2025-04-01');p.add_argument('--products-only',action='store_true');p.add_argument('--acquisitions-only',action='store_true');p.add_argument('--matchups-only',action='store_true');p.add_argument('--restart',action='store_true',help='Archive current report and recompute');a=p.parse_args()
    if sum((a.products_only,a.acquisitions_only,a.matchups_only))>1:p.error('Choose only one restricted run.')
    r=run(a.city,a.start,a.end,acquisitions=not(a.products_only or a.matchups_only),products=not(a.acquisitions_only or a.matchups_only),match=not(a.products_only or a.acquisitions_only),classes=not(a.products_only or a.acquisitions_only or a.matchups_only),restart=a.restart);print('Saved:',report_path(a.city,a.start,a.end),'full audit complete:',r['complete'],'step errors:',r['errors'],flush=True)
if __name__=='__main__':main()
