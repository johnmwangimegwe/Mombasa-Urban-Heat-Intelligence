"""Deterministic server-side Earth Engine processing; no credentials in browser."""
import json, math
from datetime import datetime, timezone, date
from .quality import STRICT, SENSITIVITY, requirements, month_windows, qualify, MIN_MODIS_LAND
from dataclasses import replace
from . import diagnostics
from functools import lru_cache
from .config import setting
from .models import ZONES
SOURCES = [
    'LANDSAT/LC08/C02/T1_L2',
    'LANDSAT/LC09/C02/T1_L2',
    'GOOGLE/DYNAMICWORLD/V1',
    'ESA/WorldCover/v200',
    'WM/geoLab/geoBoundaries/600/ADM1',
    'MODIS/061/MOD11A1',
    'ECMWF/ERA5_LAND/DAILY_AGGR',
    'JRC/GSW1_4/GlobalSurfaceWater',
    'MODIS/061/MYD11A1'
]
SCALE=100; GRID=1000; CRS='EPSG:32737'
def celsius(dn): return dn*0.00341802+149-273.15
@lru_cache(maxsize=1)
def initialize():
    import ee
    project=setting('GEE_PROJECT')
    if not project: raise ValueError('GEE_PROJECT is not configured. See README.')
    ee.Initialize(project=project)
    ee.data.setDeadline(180000)
    return ee


def county(ee, city):

    path = setting('BOUNDARY_FILE')

    # Use a local boundary file if configured
    if path:
        with open(path, encoding='utf-8') as f:
            fc = json.load(f)

        features = [
            ee.Feature(ee.Geometry(x['geometry']))
            for x in fc['features']
            if x['properties'].get('city') == city
            and x['properties'].get('type') == 'county'
        ]

        if not features:
            raise ValueError(
                'Boundary file missing county ' + city
            )

        return ee.FeatureCollection(
            features
        ).geometry().simplify(15)

    # Retrieve updated administrative boundaries
    kenya = ee.FeatureCollection(SOURCES[4]).filter(
        ee.Filter.eq('shapeGroup', 'KEN')
    )

    fc = kenya.filter(
        ee.Filter.eq('shapeName', city)
    )

    # Verify that the boundary exists
    count = fc.size().getInfo()

    if count == 0:
        available = kenya.aggregate_array(
            'shapeName'
        ).getInfo()

        raise ValueError(
            f'Boundary not found for {city}. '
            f'Available counties: {available}'
        )

    return fc.geometry().simplify(15)


# Emissivity and thermal availability are independent; clear_land and later stages are cumulative.
STAGES=('footprint','emissivity','thermal','clear_land','unsaturated','uncertainty_ok','cloud_distance_ok','accepted')
SCIENCE=('lst','uncertainty','ndvi','ndbi','pair_ndvi_lst')

def prep(ee,image,policy=STRICT):
    qa=image.select('QA_PIXEL')
    footprint=qa.bitwiseAnd(1).eq(0).And(qa.mask())
    thermal=image.select('ST_B10')
    emis=image.select('ST_EMIS')
    emissivity=footprint.And(emis.mask()).And(emis.gt(0).unmask(0))
    available=footprint.And(thermal.mask()).And(thermal.gt(0).unmask(0))
    clear=available.And(emissivity).And(qa.bitwiseAnd(63).eq(0)).And(qa.bitwiseAnd(128).eq(0)).And(qa.rightShift(8).bitwiseAnd(3).lt(2))
    saturation=clear.And(image.select('QA_RADSAT').eq(0))
    uncertainty=image.select('ST_QA').multiply(.01)
    uncertain=saturation.And(uncertainty.lte(policy.max_st_uncertainty_k)).And(uncertainty.mask())
    distant=uncertain.And(image.select('ST_CDIST').multiply(.01).gte(policy.min_cloud_distance_km))
    lst=thermal.multiply(.00341802).add(149).subtract(273.15)
    accepted=distant.And(lst.gte(policy.physical_min_c)).And(lst.lte(policy.physical_max_c))
    lst=lst.updateMask(accepted).rename('lst')
    red=image.select('SR_B4').multiply(.0000275).subtract(.2)
    nir=image.select('SR_B5').multiply(.0000275).subtract(.2)
    swir=image.select('SR_B6').multiply(.0000275).subtract(.2)
    def index(a,b,name):
        return a.subtract(b).divide(a.add(b)).updateMask(a.add(b).gt(.001)).updateMask(a.gte(0).And(b.gte(0))).updateMask(accepted).rename(name)
    ndvi=index(nir,red,'ndvi'); ndbi=index(swir,nir,'ndbi')
    diagnostic=ee.Image.cat([x.unmask(0).rename(k).toByte() for k,x in zip(STAGES,(footprint,emissivity,available,clear,saturation,uncertain,distant,accepted))])
    return ee.Image(ee.Image.cat([lst,uncertainty.updateMask(accepted).rename('uncertainty'),ndvi,ndbi,lst.updateMask(ndvi.mask()).rename('pair_ndvi_lst'),diagnostic]).copyProperties(image,['system:time_start']))

def land_mask(ee):
    # Fixed land reference for temporal comparisons; permanent water excluded. Mangroves are vegetation, not automatically water.
    wc=ee.ImageCollection(SOURCES[3]).first().select('Map')
    water=ee.Image(SOURCES[7]).select('occurrence').unmask(0)
    return wc.neq(80).And(water.lt(90)).unmask(0,False).rename('land').setDefaultProjection(CRS,None,10)

def empty(ee,names,masked=True):
    image=ee.Image.constant([0]*len(names)).rename(list(names)).toFloat().setDefaultProjection(CRS,None,SCALE)
    return image.updateMask(ee.Image.constant(0)) if masked else image

def uniform_float(collection, names):
    # Explicitly cast each band's type, including its inferred numeric range.
    # Masks, values and band order are preserved; no missing values are filled.
    return collection.cast({name: 'float' for name in names}, list(names))

def aggregate_scene(ee,image,policy=STRICT,native_land=None):
    """Explicit overlap-weighted mean on the 100 m grid, before time aggregation.

    Source samples are delivered at 30 m (not independent 30 m thermal pixels).
    Require >=80% accepted reference-land support in each target cell. Stage
    indicators count target cells meeting the same area gate, not native pixels.
    """
    image=ee.Image(image)
    src=image.select('ST_B10').projection(); dst=ee.Projection(CRS).atScale(SCALE)
    native_land=land_mask(ee) if native_land is None else native_land
    source_land=native_land.reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(src).gte(.8)
    target_land=native_land.reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(dst).gte(.8)
    processed=prep(ee,image,policy)
    def fraction(mask):
        return mask.unmask(0,False).setDefaultProjection(src).reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(dst)
    def aggregate(name):
        v=processed.select(name).updateMask(source_land).setDefaultProjection(src)
        return v.reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(dst).updateMask(fraction(v.mask()).gte(.8)).updateMask(target_land).rename(name)
    science=ee.Image.cat([aggregate(k) for k in SCIENCE])
    stage=ee.Image.cat([fraction(processed.select(k).And(source_land)).gte(.8).And(target_land).rename(k) for k in STAGES])
    return ee.Image(science.addBands(stage).toFloat().copyProperties(image,['system:time_start']))

def day_images(ee,raw,dates,policy,native_land=None):
    # Area aggregate each scene before merging dates; never average missing data as zero.
    native_land=land_mask(ee) if native_land is None else native_land
    processed=uniform_float(raw.map(lambda i:aggregate_scene(ee,i,policy,native_land)), SCIENCE+STAGES)
    images=[]
    for d in dates:
        daily=processed.filterDate(d,ee.Date(d).advance(1,'day'))
        image=daily.select(list(SCIENCE)).median().addBands(daily.select(list(STAGES)).max())
        images.append(image.toFloat().setDefaultProjection(CRS,None,SCALE).set('system:time_start',ee.Date(d).millis()))
    if not images:images=[empty(ee,SCIENCE).addBands(empty(ee,STAGES,False)).set('system:time_start',0)]
    return uniform_float(ee.ImageCollection.fromImages(images), SCIENCE+STAGES)

def composite(ee,daily,start,end,policy,land):
    req=requirements(start,end,policy)
    windows=month_windows(start,end)
    monthly=[]; monthly_diagnostics=[]
    for a,b in windows:
        group=uniform_float(daily.filterDate(a,b).select(list(SCIENCE)).merge(ee.ImageCollection.fromImages([empty(ee,SCIENCE)])), SCIENCE)
        med=group.median().updateMask(group.select('lst').count().gte(policy.min_days_per_month))
        monthly.append(med.setDefaultProjection(CRS,None,SCALE))
        key=a[:7].replace('-','_'); valid_count=group.select('lst').count().unmask(0,False)
        monthly_diagnostics.extend([diagnostics.area_band(ee,valid_count.gt(0),'strict_month_'+key+'_area',land),valid_count.updateMask(land).rename('strict_month_'+key+'_dates')])
    months=uniform_float(ee.ImageCollection.fromImages(monthly), SCIENCE)
    count=daily.select('lst').count().unmask(0).rename('observations')
    month_count=months.select('lst').count().unmask(0).rename('months')
    qualify_pixel=count.gte(req['min_days']).And(month_count.gte(req['min_months'])).And(land)
    # Avoid annual values derived entirely from one season: all four quarters must contribute for >= 330 days.
    if req['requested_days']>=330:
        for quarter in range(4):
            subset=[m for m,(a,b) in zip(monthly,windows) if (int(a[5:7])-1)//3==quarter]
            if subset:qualify_pixel=qualify_pixel.And(uniform_float(ee.ImageCollection.fromImages(subset), SCIENCE).select('lst').count().unmask(0).gte(1))
            else:qualify_pixel=qualify_pixel.And(ee.Image.constant(0))
    med=months.mean().updateMask(qualify_pixel)
    # Paired monthly NDVI/temperature support, not separately sampled locations.
    paired_days=daily.select('ndvi').count().unmask(0)
    paired_months=months.select('ndvi').count().unmask(0)
    paired_mask=qualify_pixel.And(paired_days.gte(req['min_days'])).And(paired_months.gte(req['min_months']))
    paired=months.map(lambda i:i.select(['ndvi','pair_ndvi_lst']).updateMask(i.select('ndvi').mask().And(i.select('pair_ndvi_lst').mask()))).mean().updateMask(paired_mask)
    med=med.select(['lst','uncertainty','ndbi']).addBands(paired)
    area=ee.Image.pixelArea()
    stage_counts=daily.select(list(STAGES)).sum().unmask(0).updateMask(land)
    stage_areas=[stage_counts.select(k).multiply(area).rename(k+'_day_area') for k in STAGES]
    never_emis=stage_counts.select('footprint').gt(0).And(stage_counts.select('emissivity').eq(0))
    img=med.addBands(count.updateMask(qualify_pixel)).addBands(month_count.updateMask(qualify_pixel))
    # Retain observation support even when no pixel qualifies. Counts are not temperatures.
    img=img.addBands(count.unmask(0,False).updateMask(land).rename('dates_all_land')).addBands(month_count.unmask(0,False).updateMask(land).rename('months_all_land')).addBands(count.updateMask(count.gt(0).And(land)).rename('dates_candidate_land'))
    img=img.addBands(daily.select('lst').reduce(ee.Reducer.stdDev()).rename('temporal_sd').updateMask(qualify_pixel))
    return img.addBands(ee.Image.cat(monthly_diagnostics)).addBands(ee.Image.cat(stage_areas+[area.updateMask(land).rename('land_area'),area.updateMask(qualify_pixel).rename('valid_area'),area.updateMask(count.gt(0).And(land)).rename('candidate_area'),area.updateMask(never_emis.And(land)).rename('no_emissivity_area'),area.updateMask(stage_counts.select('footprint').gt(0).And(stage_counts.select('thermal').eq(0)).And(land)).rename('never_thermal_area'),area.updateMask(paired_mask).rename('paired_ndvi_area')]))

def context_products(ee,region,start,end,dates,land,daily):
    """Separate, native-resolution context. No MODIS/ERA5 substitution into Landsat results."""
    result={'modis_source':SOURCES[5],'air_source':SOURCES[6],'modis_scale_m':1000,'air_scale_m':11132,'matched_landsat_candidate_dates':len(dates),'modis_lst_c':None,'modis_valid_days_mean':None,'modis_land_coverage':None,'air_temperature_c':None,'air_days':0,'modis_difference_c':None,'matched_status':'withheld','matched_reason':'insufficient_matching_dates_or_coverage','air_status':'withheld','air_reason':'insufficient_air_observations','notes':[]}
    def reduce(image,scale,projection):
        return image.reduceRegion(reducer=ee.Reducer.mean(),geometry=region,scale=scale,crs=projection,maxPixels=10000000,tileScale=2).getInfo()
    # Independently process both sensors and day/night before the matched-date check.
    result['modis_products']=diagnostics.modis_context(ee,region,start,end,land,uniform_float,empty)
    try:
        all_modis=ee.ImageCollection(SOURCES[5]).filterBounds(region).filterDate(start,end)

        def modis_prep(i):

            image = ee.Image(i)

            temperature = ee.Image(
                diagnostics.modis_qc(
                    ee, image, 'Day', 0, False
                )
            ).rename('modis_lst')

            return ee.Image(
                temperature.copyProperties(
                    image,
                    ['system:time_start']
                )
            )

        total=all_modis.size().getInfo();result['modis_full_scene_days']=total
        terra=next((x for x in result['modis_products'] if x['sensor']=='terra' and x['phase']=='day'),{})
        strict=next((x for x in terra.get('profiles',[]) if x['max_reported_error_k']==1),{})
        result.update(modis_full_coverage=strict.get('coverage'),modis_full_lst_c=strict.get('lst_c'))
        # Matched date comparison remains separate from the all-date coarse product.
        modis=all_modis.map(lambda i:i.set('date_key',i.date().format('YYYY-MM-dd'))).filter(ee.Filter.inList('date_key',dates))
        n=modis.size().getInfo() if dates else 0;result['modis_scene_days']=n
        if n>=3:
            proj=ee.Image(modis.first()).select('LST_Day_1km').projection()
            fraction=land.unmask(0).reduceResolution(reducer=ee.Reducer.mean(),maxPixels=65536).reproject(proj)
            eligible=fraction.gte(MIN_MODIS_LAND)
            matched_dates=sorted(set(modis.aggregate_array('date_key').getInfo()))
            pairs=[]
            for d in matched_dates:
                m=uniform_float(modis.filter(ee.Filter.eq('date_key',d)).map(modis_prep), ['modis_lst']).median().setDefaultProjection(proj)
                fine=ee.Image(daily.filterDate(d,ee.Date(d).advance(1,'day')).first()).select('lst').setDefaultProjection(CRS,None,SCALE)
                fine_land=land.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(CRS,None,SCALE).gte(.8)
                fine=fine.updateMask(fine_land)
                # Aggregate Landsat at the MODIS grid, rejecting coarse cells with sparse Landsat support.
                coarse=fine.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=4096).reproject(proj)
                support=fine.mask().unmask(0,False).reduceResolution(reducer=ee.Reducer.mean(),maxPixels=4096).reproject(proj).gte(.60)
                mask=eligible.And(support).And(m.mask()).And(coarse.mask())
                pairs.append(ee.Image.cat([m.rename('modis_lst'),coarse.rename('matched_landsat_lst'),coarse.subtract(m).rename('bias')]).updateMask(mask))
            paired=uniform_float(ee.ImageCollection.fromImages(pairs), ['modis_lst','matched_landsat_lst','bias']);count=paired.select('bias').count().rename('modis_days')
            support=count.unmask(0).gte(max(3,math.ceil(len(pairs)*.5))).And(eligible)
            image=paired.mean().updateMask(support).addBands(count.updateMask(support)).addBands(support.unmask(0).updateMask(eligible).rename('modis_coverage'))
            bias=image.select('bias');image=image.addBands(bias.abs().rename('abs_bias')).addBands(bias.pow(2).rename('sq_bias'))
            v=reduce(image,1000,proj); result.update(modis_valid_days_mean=v.get('modis_days'),modis_land_coverage=v.get('modis_coverage'),modis_matched_dates=matched_dates)
            if (v.get('modis_coverage') or 0)>=.6:
                result.update(matched_status='context_qualified',matched_reason=None,modis_lst_c=v.get('modis_lst'),modis_matched_landsat_c=v.get('matched_landsat_lst'),modis_difference_c=v.get('bias'),modis_spatial_mae_c=v.get('abs_bias'),modis_spatial_rmse_c=math.sqrt(v['sq_bias']) if v.get('sq_bias') is not None else None)
        result['notes'].append('MODIS full-window LST is independent 1 km context, requiring at least three QC-passed days in 75% of months and 60% eligible land coverage. It never fills Landsat gaps.')
        result['notes'].append('MODIS Terra: paired dates and coarse grid cells, strict QC, at least 80% land and 60% Landsat support, at least three and half of matching dates. Differences describe paired period-mean cells, not ground validation or calibration.')
        if result['modis_lst_c'] is None:result['notes'].append('MODIS cross-check unavailable or insufficient paired coverage; independent MODIS observations are not a substitute.')
    except Exception:
        import logging;logging.getLogger(__name__).exception('MODIS context unavailable');result.update(matched_status='request_failed',matched_reason='earth_engine_request_failed');result['notes'].append('MODIS request failed; no substitution.')
    try:
        air=ee.ImageCollection(SOURCES[6]).filterBounds(region).filterDate(start,end).select('temperature_2m')
        n=air.size().getInfo();result['air_days']=n
        if n>=math.ceil(.8*(date.fromisoformat(end)-date.fromisoformat(start)).days):
            # Coarse reanalysis, use intersecting native-scale cells; not station observations.
            proj=ee.Image(air.first()).projection()
            result['air_temperature_c']=reduce(air.mean().updateMask(air.count().gte(math.ceil(.8*(date.fromisoformat(end)-date.fromisoformat(start)).days))).subtract(273.15).rename('air'),11132,proj).get('air')
        if result['air_temperature_c'] is not None:result.update(air_status='context_qualified',air_reason=None)
        result['notes'].append('ERA5-Land daily 2 m air temperature mean: coarse reanalysis context, not a neighbourhood measurement or LST validation.')
    except Exception:
        import logging;logging.getLogger(__name__).exception('Air context unavailable');result.update(air_status='request_failed',air_reason='earth_engine_request_failed');result['notes'].append('ERA5-Land request failed; air temperature unavailable.')
    result['sampling_context']=diagnostics.sampling_context(ee,region,start,end,dates,daily,land,uniform_float,empty,CRS,SCALE)
    return result

def snapshot(city,start,end,grid=True,policy=STRICT,context=True,extras=True):
    ee=initialize(); region=county(ee,city);req=requirements(start,end,policy)
    all_scenes=ee.ImageCollection(SOURCES[0]).merge(ee.ImageCollection(SOURCES[1])).filterBounds(region).filterDate(start,end)
    raw=all_scenes.filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
    # Preserve product IDs and processing levels for reproducible audit.
    inventory=all_scenes.reduceColumns(ee.Reducer.toList(4),['LANDSAT_PRODUCT_ID','PROCESSING_LEVEL','system:time_start','SPACECRAFT_ID']).get('list').getInfo() or []
    dates=sorted({datetime.fromtimestamp(x[2]/1000,timezone.utc).date().isoformat() for x in inventory if x[1]=='L2SP'})
    products=[{'id':x[0],'processing_level':x[1],'date':datetime.fromtimestamp(x[2]/1000,timezone.utc).date().isoformat(),'time_utc':datetime.fromtimestamp(x[2]/1000,timezone.utc).isoformat(),'sensor':x[3]} for x in inventory]
    native_land=land_mask(ee)
    land=native_land.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(CRS,None,SCALE).gte(.8)
    daily=day_images(ee,raw,dates,policy,native_land);img=composite(ee,daily,start,end,policy,land)
    optional={}; product_errors={}; research_daily=None
    def build(name,fn):
        try:optional[name]=fn()
        except Exception as exc:
            import logging;logging.getLogger(__name__).exception('%s graph failed',name)
            product_errors[name]=type(exc).__name__+': Earth Engine graph construction failed'
    if extras:
        build('optical',lambda:diagnostics.optical(ee,all_scenes,native_land,land,start,end,CRS,SCALE,uniform_float,empty,sorted({x['date'] for x in products})))
        research_policy=replace(STRICT,max_st_uncertainty_k=diagnostics.EXPLORATORY_MAX_K,min_cloud_distance_km=diagnostics.EXPLORATORY_CLOUD_KM)
        def research_graph():
            nonlocal research_daily
            research_daily=day_images(ee,raw,dates,research_policy,native_land)
            return diagnostics.exploratory(ee,research_daily,land,start,end,CRS,SCALE,uniform_float,empty)
        build('exploratory',research_graph)
    if extras:
        def cover_reference():
            wc=ee.ImageCollection(SOURCES[3]).first().select('Map'); valid=wc.mask().And(native_land)
            ref=wc.eq(50).updateMask(valid).reduceResolution(ee.Reducer.mean(),maxPixels=1024).reproject(CRS,None,SCALE).updateMask(land).rename('worldcover_built')
            return ref.addBands(ee.Image.pixelArea().updateMask(ref.mask()).rename('worldcover_built_area'))
        build('worldcover',cover_reference)
    def built_graph():
        dw=ee.ImageCollection(SOURCES[2]).filterBounds(region).filterDate(start,end)
        dw_labels=uniform_float(dw.select('label').merge(ee.ImageCollection.fromImages([empty(ee,['label']).setDefaultProjection(CRS,None,10)])), ['label'])
        built_native=dw_labels.mode().eq(6).updateMask(dw_labels.count().gte(2)).updateMask(native_land).setDefaultProjection(CRS,None,10)
        optical_support=dw_labels.count().gte(2).And(native_land).unmask(0,False).setDefaultProjection(CRS,None,10).reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(CRS,None,SCALE)
        built=built_native.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(CRS,None,SCALE).rename('built_up').updateMask(optical_support.gte(.6)).updateMask(land)
        independent=built.rename('built_independent')
        paired=built.updateMask(img.select('lst').mask())
        return independent.addBands(ee.Image.pixelArea().updateMask(independent.mask()).rename('built_independent_area')).addBands(paired).addBands(img.select('lst').updateMask(paired.mask()).rename('pair_built_lst')).addBands(ee.Image.pixelArea().updateMask(paired.mask()).rename('paired_built_area'))
    if extras:build('dynamic_world',built_graph)
    # Every reduction uses the same fixed equal-metre sampling grid and fractional boundary weighting.
    reducer=ee.Reducer.mean().combine(ee.Reducer.minMax(),sharedInputs=True).combine(ee.Reducer.sum(),sharedInputs=True)
    def convert(f):
        p=f['properties']; landarea=p.get('land_area_sum') or 0
        area=lambda k:(p.get(k+'_sum') or 0)/1e6
        coverage=lambda k:min(1,area(k)*1e6/landarea) if landarea else 0
        row={'name':p['name'],'city':city,'kind':p['kind'],'lst':p.get('lst_mean'),'min_lst':p.get('lst_min'),'max_lst':p.get('lst_max'),'ndvi':p.get('ndvi_mean'),'ndbi':p.get('ndbi_mean'),'built_up':p.get('built_up_mean'),'paired_ndvi_lst':p.get('pair_ndvi_lst_mean'),'paired_built_lst':p.get('pair_built_lst_mean'),'observations':p.get('observations_mean'),'min_observations':p.get('observations_min'),'months':p.get('months_mean'),'min_months':p.get('months_min'),'uncertainty_k':p.get('uncertainty_mean'),'max_uncertainty_k':p.get('uncertainty_max'),'temporal_sd_c':p.get('temporal_sd_mean'),'valid_km2':area('valid_area'),'land_km2':landarea/1e6,'candidate_km2':area('candidate_area'),'candidate_coverage':coverage('candidate_area'),'coverage':coverage('valid_area'),'no_emissivity_km2':area('no_emissivity_area'),'no_emissivity_fraction':coverage('no_emissivity_area'),'never_thermal_km2':area('never_thermal_area'),'never_thermal_fraction':coverage('never_thermal_area'),'ndvi_coverage':coverage('paired_ndvi_area'),'built_up_coverage':coverage('paired_built_area'),'acquisition_dates':len(dates),'scene_count':len(products),'thermal_scene_count':sum(x['processing_level']=='L2SP' for x in products),'sr_only_scene_count':sum(x['processing_level']!='L2SP' for x in products),'geometry':f.get('geometry'),'boundary_source':p.get('boundary_source','geoBoundaries v6 or configured county')}
        row.update({k+'_pixel_day_km2':area(k+'_day_area') for k in STAGES})
        row.update(strict_dates_mean_all_land=p.get('dates_all_land_mean'),strict_months_mean_all_land=p.get('months_all_land_mean'),strict_dates_mean_candidate_land=p.get('dates_candidate_land_mean'),strict_dates_max=p.get('dates_all_land_max'),strict_months_max=p.get('months_all_land_max'))
        row['uncertainty_stage_retention']=row['uncertainty_ok_pixel_day_km2']/row['unsaturated_pixel_day_km2'] if row['unsaturated_pixel_day_km2'] else None
        row['missing_thermal_pixel_day_km2']=max(0,row['footprint_pixel_day_km2']-row['thermal_pixel_day_km2'])
        row['monthly_strict_availability']=[{'month':a[:7],'coverage':coverage('strict_month_'+a[:7].replace('-','_')+'_area'),'mean_dates_all_land':p.get('strict_month_'+a[:7].replace('-','_')+'_dates_mean')} for a,b in month_windows(start,end)]
        row['worldcover_built_coverage']=coverage('worldcover_built_area')
        row['worldcover_built_fraction']=p.get('worldcover_built_mean') if row['worldcover_built_coverage']>=.6 else None
        row['worldcover_reference_year']=2021
        row['accepted_fraction_of_thermal_pixel_days']=row['accepted_pixel_day_km2']/row['thermal_pixel_day_km2'] if row['thermal_pixel_day_km2'] else None
        if row['ndvi_coverage']<.6:row.update(ndvi=None,paired_ndvi_lst=None)
        if row['built_up_coverage']<.6:row.update(built_up=None,paired_built_lst=None)
        return qualify(diagnostics.observation_fields(row,p,area,coverage,start,end) if extras else row,req)
    areas=[ee.Feature(region,{'name':city,'kind':'county','boundary_source':'configured local file' if setting('BOUNDARY_FILE') else SOURCES[4]})]
    custom={}
    if setting('BOUNDARY_FILE'):
        for f in json.loads(open(setting('BOUNDARY_FILE'),encoding='utf-8').read())['features']:
            p=f['properties']
            if p.get('city')==city and p.get('type') in ('ward','zone','subcounty'):custom[p['name']]=f
    for name,(lon,lat) in ZONES[city].items():
        if name in custom:
            f=custom[name];g=ee.Geometry(f['geometry']).intersection(region,10);kind=f['properties']['type'];source=f['properties']['source']
        else:g=ee.Geometry.Point([lon,lat]).buffer(1000,10).intersection(region,10);kind='zone';source='1 km radius study buffer, not official boundary'
        areas.append(ee.Feature(g,{'name':name,'kind':kind,'boundary_source':source}))
    def summarize(fc):
        def reduce(image):return image.reduceRegions(collection=fc,reducer=reducer,scale=SCALE,crs=CRS,tileScale=4).getInfo()['features']
        base=reduce(img)
        # Separate requests prevent a failing optical/context graph from erasing successful thermal data.
        errors=dict(product_errors)
        for name,image in optional.items():
            try:
                additional=reduce(image); index={(f['properties']['kind'],f['properties']['name']):f['properties'] for f in additional}
                for f in base:
                    p=f['properties'];p.update(index.get((p['kind'],p['name']),{}))
            except Exception as exc:
                import logging;logging.getLogger(__name__).exception('%s reduction failed',name)
                errors[name]=type(exc).__name__+': Earth Engine reduction failed'
        rows=[convert(f) for f in base]
        for row in rows:
            row['product_errors']=errors
            if 'exploratory' in errors:
                row.update(exploratory_status='request_failed',exploratory_coverage=None,monthly_availability=[],exploratory_reason='Earth Engine research-subset request failed; retry audit.')
            if 'optical' in errors:row.update(ndvi_independent_coverage=None,ndbi_independent_coverage=None)
            if 'dynamic_world' in errors:row['built_independent_coverage']=None
            row['independent_optical_status']='request_failed' if 'optical' in errors else 'qualified' if row.get('ndvi_independent') is not None else 'insufficient_support'
            row['independent_built_status']='request_failed' if 'dynamic_world' in errors else 'qualified' if row.get('built_independent') is not None else 'insufficient_support'
        return rows
    converted=summarize(ee.FeatureCollection(areas)); cells=[]
    if grid:
        def cell(f):
            g=f.geometry().intersection(region,10);xy=f.geometry().centroid(1,ee.Projection(CRS)).coordinates()
            gid=ee.Number(xy.get(0)).divide(GRID).floor().format('%d').cat('_').cat(ee.Number(xy.get(1)).divide(GRID).floor().format('%d'))
            return ee.Feature(g,{'name':gid,'kind':'grid'})
        cells=summarize(region.coveringGrid(ee.Projection(CRS),GRID).map(cell))
    daily_series=[]; daily_series_status='not_requested'
    if context and research_daily is not None:
        if not dates:daily_series_status='no_acquisitions'
        elif len(dates)>16:daily_series_status='long_window_use_acquisition_audit'
        else:
            try:
                daily_series=daily_area_series(ee,daily,research_daily,dates,land,ee.FeatureCollection(areas))
                daily_series_status='processed'
            except Exception:
                import logging;logging.getLogger(__name__).exception('Daily area series failed');daily_series_status='request_failed'
    ctx=context_products(ee,region,start,end,dates,native_land,daily) if context else None
    return {'city':city,'start':start,'end':end,'dates':dates,'products':products,'county':converted[0],'zones':converted[1:],'cells':cells,'sources':SOURCES,'scale':SCALE,'grid_m':GRID,'quality_policy':req,'context':ctx,'daily_series':daily_series,'daily_series_status':daily_series_status}


def daily_area_graph(ee,daily,research,dates,land,areas):
    area=ee.Image.pixelArea().updateMask(land); subsets=[]
    reducer=ee.Reducer.mean().combine(ee.Reducer.sum(),sharedInputs=True)
    for d in dates:
        a=ee.Image(daily.filterDate(d,ee.Date(d).advance(1,'day')).first()).select('lst').rename('strict_lst')
        b=ee.Image(research.filterDate(d,ee.Date(d).advance(1,'day')).first()).select('lst').rename('research_lst')
        im=a.addBands(b).addBands(area.rename('land_m2')).addBands(area.updateMask(a.mask()).rename('strict_m2')).addBands(area.updateMask(b.mask()).rename('research_m2'))
        fc=im.reduceRegions(collection=areas,reducer=reducer,scale=SCALE,crs=CRS,tileScale=4).map(lambda f:f.set('date',d))
        subsets.append(fc)
    return ee.FeatureCollection(subsets).flatten()

def daily_area_series(ee,daily,research,dates,land,areas):
    rows=[]
    for f in daily_area_graph(ee,daily,research,dates,land,areas).getInfo()['features']:
        p=f['properties']; den=p.get('land_m2_sum') or 0
        rows.append({'area':p['name'],'date':p['date'],'strict_c':p.get('strict_lst_mean'),'research_c':p.get('research_lst_mean'),'strict_coverage':(p.get('strict_m2_sum') or 0)/den if den else None,'research_coverage':(p.get('research_m2_sum') or 0)/den if den else None,'kind':'date_composite','source':'Landsat 8/9 area-aggregated same-date observations; not an area-period estimate'})
    return rows
