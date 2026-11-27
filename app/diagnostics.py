"""Independent observation support. Never promote exploratory data into strict LST."""
import math
from datetime import date
from .quality import month_windows, finite

EXPLORATORY_MAX_K = 5.0
EXPLORATORY_CLOUD_KM = 1.0
MODIS_PRODUCTS = {'terra':'MODIS/061/MOD11A1','aqua':'MODIS/061/MYD11A1'}


def area_band(ee, mask, name, land):
    # Zero inside reference land is a measured lack of support, not a temperature.
    return ee.Image.pixelArea().multiply(mask.unmask(0, False)).updateMask(land).rename(name)


def optical(ee, raw, native_land, land, start, end, crs, scale, cast, empty, dates=None):
    """Landsat SR (including L2SR), independent of thermal retrieval; paired indices handled elsewhere."""
    names=['ndvi_independent','ndbi_independent']
    def prep(i):
        qa=i.select('QA_PIXEL'); mask=qa.bitwiseAnd(63).eq(0).And(qa.bitwiseAnd(128).eq(0)).And(qa.rightShift(8).bitwiseAnd(3).lt(2)).And(i.select('QA_RADSAT').eq(0))
        red=i.select('SR_B4').multiply(.0000275).subtract(.2)
        nir=i.select('SR_B5').multiply(.0000275).subtract(.2)
        swir=i.select('SR_B6').multiply(.0000275).subtract(.2)
        def idx(a,b,n):return a.subtract(b).divide(a.add(b)).updateMask(a.gte(0).And(b.gte(0)).And(a.add(b).gt(.001))).rename(n)
        return ee.Image(idx(nir,red,names[0]).addBands(idx(swir,nir,names[1])).updateMask(mask).copyProperties(i,['system:time_start']))
    col=cast(raw.map(prep), names)
    if dates is not None:
        # Count each UTC date once, including adjacent paths and L2SR acquisitions.
        imgs=[col.filterDate(d,ee.Date(d).advance(1,'day')).median().setDefaultProjection(crs,None,scale).set('system:time_start',ee.Date(d).millis()) for d in dates]
        col=cast(ee.ImageCollection.fromImages(imgs or [empty(ee,names).set('system:time_start',0)]),names)
    months=[]
    for a,b in month_windows(start,end):
        group=cast(col.filterDate(a,b).merge(ee.ImageCollection.fromImages([empty(ee,names)])),names)
        months.append(group.median().setDefaultProjection(crs,None,scale))
    mc=cast(ee.ImageCollection.fromImages(months),names)
    required=max(1,math.ceil(.5*len(months)))
    out=[]
    for name in names:
        valid=mc.select(name).count().unmask(0).gte(required).And(col.select(name).count().unmask(0).gte(2)).And(land)
        out.extend([mc.select(name).mean().updateMask(valid).rename(name),area_band(ee,valid,name+'_area',land),mc.select(name).count().unmask(0).updateMask(land).rename(name+'_months')])
    return ee.Image.cat(out)


def exploratory(ee, daily, land, start, end, crs, scale, cast, empty):
    """Monthly medians of actual clear-sky observations. Candidate pixels need >=2 dates and >=50% months.
    All values are research-only even if coverage is high. No interpolation or strict substitution.
    """
    names=['lst','uncertainty']; months=[]; bands=[]
    for a,b in month_windows(start,end):
        group=cast(daily.filterDate(a,b).select(names).merge(ee.ImageCollection.fromImages([empty(ee,names)])),names)
        count=group.select('lst').count().unmask(0,False)
        months.append(group.median().setDefaultProjection(crs,None,scale))
        key=a[:7].replace('-','_')
        bands.extend([area_band(ee,count.gt(0),'month_'+key+'_area',land),count.updateMask(land).rename('month_'+key+'_dates')])
    mc=cast(ee.ImageCollection.fromImages(months),names)
    count=daily.select('lst').count().unmask(0,False); mcount=mc.select('lst').count().unmask(0,False)
    support=count.gte(2).And(mcount.gte(math.ceil(.5*len(months)))).And(land)
    means=mc.mean().updateMask(support).rename(['exploratory_lst','exploratory_uncertainty'])
    return means.addBands(count.updateMask(support).rename('exploratory_dates')).addBands(mcount.updateMask(support).rename('exploratory_months')).addBands(area_band(ee,support,'exploratory_area',land)).addBands(ee.Image.cat(bands))



def modis_qc(
    ee,
    image,
    phase,
    max_error_code=0,
    allow_other_produced=False
):
    """Apply MODIS surface temperature quality screening."""

    image = ee.Image(image)

    raw = image.select('LST_' + phase + '_1km')
    q = image.select('QC_' + phase)

    mandatory = q.bitwiseAnd(3)

    produced = mandatory.lte(1).And(raw.gte(7500))

    good = produced.And(
        mandatory.lte(1 if allow_other_produced else 0)
    )

    detailed = good.And(
        q.rightShift(2).bitwiseAnd(3).eq(0)
    ).And(
        q.rightShift(4).bitwiseAnd(3).lte(1)
    ).And(
        q.rightShift(6).bitwiseAnd(3).lte(max_error_code)
    )

    # Convert raw MODIS temperature to Celsius
    value = raw.multiply(0.02).subtract(273.15)

    mask = detailed.And(
        value.gte(-60)
    ).And(
        value.lte(90)
    )

    result = value.updateMask(mask).rename('m')

    # Preserve the acquisition timestamp and image type
    return ee.Image(
        result.copyProperties(
            image,
            ['system:time_start']
        )
    )


def modis_context(ee,region,start,end,native_land,cast,empty):
    """Independent MODIS day/night, strict profiles preserved, research subset separately reported.
    Record actual calendar availability and distinguish produced, candidate, and qualified support.
    """
    out=[]
    windows=month_windows(start,end); minimum=math.ceil(.75*len(windows)); requested=(date.fromisoformat(end)-date.fromisoformat(start)).days
    research_months=math.ceil(.5*len(windows))
    for sensor,asset in MODIS_PRODUCTS.items():
        collection=ee.ImageCollection(asset).filterBounds(region).filterDate(start,end)
        try:
            n=collection.size().getInfo()
            # Global daily products contain one image per day. Count actual available dates, not requested days.
            stamps=collection.aggregate_array('system:time_start').getInfo() if n else []
            from datetime import datetime, timezone
            dates=sorted({datetime.fromtimestamp(t/1000,timezone.utc).date().isoformat() for t in stamps}) if isinstance(stamps,list) else []
            ndays=len(dates) if dates else n
        except Exception as exc:
            for phase in ('Day','Night'):
                out.append({'sensor':sensor,'phase':phase.lower(),'source':asset,'status':'request_failed','reason':type(exc).__name__+': Earth Engine inventory request failed','profiles':[]})
            continue
        for phase in ('Day','Night'):
            base={'sensor':sensor,'phase':phase.lower(),'source':asset,'scene_days':ndays,'image_count':n,'requested_days':requested,'first_product_date':dates[0] if dates else None,'last_product_date':dates[-1] if dates else None,'calendar_fraction':min(1,ndays/requested),'minimum_months':minimum,'minimum_days_per_month':3,'min_land_fraction':.8,'min_coverage':.6}
            if not n:
                out.append({**base,'status':'withheld','reason':'no_available_product_dates','profiles':[]});continue
            try:
                rawname='LST_'+phase+'_1km'; qcname='QC_'+phase
                proj=ee.Image(collection.first()).select(rawname).projection()
                fraction=native_land.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=65536).reproject(proj)
                eligible=fraction.gte(.8)
                area=ee.Image.pixelArea().multiply(fraction).rename('reference_area')
                bands=[area,area.updateMask(eligible).rename('eligible_area')]
                def produced(i):
                    raw=i.select(rawname);q=i.select(qcname)
                    return raw.updateMask(raw.gte(7500).And(q.bitwiseAnd(3).lte(1))).rename('produced')
                produced_count=cast(collection.map(produced),['produced']).count().unmask(0,False)
                bands.extend([area.multiply(produced_count).updateMask(eligible).rename('produced_days'),area.updateMask(eligible.And(produced_count.gt(0))).rename('produced_area')])
                for key,code,other,min_days,min_months,min_total in [('1',0,False,3,minimum,3),('2',1,False,3,minimum,3),('research',1,True,1,research_months,3)]:
                    col=cast(collection.map(lambda i:modis_qc(ee,i,phase,code,other)),['m']); monthly=[]
                    for a,b in windows:
                        g=cast(col.filterDate(a,b).merge(ee.ImageCollection.fromImages([empty(ee,['m']).setDefaultProjection(proj)])),['m'])
                        monthly.append(g.median().updateMask(g.count().gte(min_days)).setDefaultProjection(proj))
                    mc=cast(ee.ImageCollection.fromImages(monthly),['m']); days=col.count().unmask(0,False); months=mc.count().unmask(0,False)
                    supported=months.gte(min_months).And(days.gte(min_total)).And(eligible)
                    value=mc.mean().updateMask(supported)
                    bands.extend([area.updateMask(supported).rename('supported_'+key), value.multiply(area).rename('weighted_'+key),days.multiply(area).updateMask(eligible).rename('days_'+key), months.multiply(area).updateMask(eligible).rename('months_'+key),area.updateMask(days.gt(0).And(eligible)).rename('candidate_'+key),days.multiply(area).updateMask(supported).rename('supported_days_'+key),months.multiply(area).updateMask(supported).rename('supported_months_'+key)])
                stats=ee.Image.cat(bands).reduceRegion(reducer=ee.Reducer.sum(),geometry=region,crs=proj,scale=proj.nominalScale(),maxPixels=10000000,tileScale=2).getInfo()
                total=stats.get('reference_area') or 0; eligible_area=stats.get('eligible_area') or 0
                def profile(k, research=False):
                    sup=stats.get('supported_'+k) or 0; cov=sup/eligible_area if eligible_area else 0
                    val=stats.get('weighted_'+k); observed=val/sup if sup>0 and finite(val) else None
                    candidate=(stats.get('candidate_'+k) or 0)/eligible_area if eligible_area else 0
                    cal_ok=ndays>=math.ceil(.75*requested)
                    qualified=not research and cov>=.6 and observed is not None and cal_ok
                    reason=None if qualified else 'no_eligible_land' if not eligible_area else 'no_quality_screened_observations' if not candidate else 'insufficient_monthly_support' if not sup else 'incomplete_product_calendar' if not cal_ok else 'insufficient_spatial_coverage' if cov<.6 else 'research_only_not_area_representative' if research else 'temperature_unavailable'
                    return {'max_reported_error_k':2 if research else int(k),'profile':'research_only' if research else 'strict_context','mandatory_other_quality_allowed':research,'minimum_days_per_month':1 if research else 3,'minimum_months':research_months if research else minimum,'minimum_total_days':3,'lst_c':observed if qualified else None,'observed_subset_lst_c':observed,'status':'context_qualified' if qualified else 'research_only' if research and observed is not None else 'withheld','reason':reason,'coverage':cov,'eligible_land_fraction':eligible_area/total if total else 0,'reference_land_coverage':sup/total if total else 0,'valid_days_mean':(stats.get('days_'+k) or 0)/eligible_area if eligible_area else None,'valid_months_mean':(stats.get('months_'+k) or 0)/eligible_area if eligible_area else None,'supported_days_mean':(stats.get('supported_days_'+k) or 0)/sup if sup and stats.get('supported_days_'+k) is not None else None,'supported_months_mean':(stats.get('supported_months_'+k) or 0)/sup if sup and stats.get('supported_months_'+k) is not None else None,'candidate_coverage':candidate}
                out.append({**base,'status':'processed','produced_coverage':(stats.get('produced_area') or 0)/eligible_area if eligible_area else 0,'produced_days_mean':(stats.get('produced_days') or 0)/eligible_area if eligible_area else None,'profiles':[profile('1'),profile('2')],'research_profile':profile('research',True)})
            except Exception as exc:
                import logging;logging.getLogger(__name__).exception('MODIS %s %s failed',sensor,phase)
                out.append({**base,'status':'request_failed','reason':type(exc).__name__+': Earth Engine request failed','profiles':[]})
    return out


def observation_fields(row, props, area, coverage, start, end):
    """Keep independent variables and exploratory values out of policy LST fields."""
    for key in ('ndvi_independent','ndbi_independent'):
        row[key+'_coverage']=coverage(key+'_area');row[key+'_months']=props.get(key+'_months_mean')
        row[key]=props.get(key+'_mean') if row[key+'_coverage']>=.6 else None
    row['built_independent_coverage']=coverage('built_independent_area')
    row['built_independent']=props.get('built_independent_mean') if row['built_independent_coverage']>=.6 else None
    row['exploratory_coverage']=coverage('exploratory_area');row['exploratory_dates']=props.get('exploratory_dates_mean');row['exploratory_months']=props.get('exploratory_months_mean');row['exploratory_uncertainty_k']=props.get('exploratory_uncertainty_mean')
    value=props.get('exploratory_lst_mean');row['exploratory_lst_c']=value if finite(value) and row['exploratory_coverage']>0 else None
    row['exploratory_review_flags']=['high_surface_temperature_review'] if finite(row['exploratory_lst_c']) and row['exploratory_lst_c']>=45 else []
    row['exploratory_status']='research_only' if row['exploratory_lst_c'] is not None else 'withheld';row['exploratory_reason']='Observed subset only; not a representative area mean or policy-qualified result.' if row['exploratory_lst_c'] is not None else 'No pixels meet exploratory date/month requirements.'
    row['monthly_availability']=[{'month':a[:7],'coverage':coverage('month_'+a[:7].replace('-','_')+'_area'),'mean_dates_all_land':props.get('month_'+a[:7].replace('-','_')+'_dates_mean')} for a,b in month_windows(start,end)]
    return row


def acquisition_audit(ee, region, raw, native_land, crs, scale):
    """Per scene diagnostics, independently varied ST_QA and cloud distance, no thermal imputation.
    Results are area-weighted pixel-scene support; overlapping scenes are not unique dates.
    """
    land=native_land.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(crs,None,scale).gte(.8)
    ids=raw.aggregate_array('system:index').getInfo() or []
    # Merged collections can prepend identifiers; filter by the merged index rather than constructing asset IDs.
    rows=[]
    for ix in ids:
        i=ee.Image(raw.filter(ee.Filter.eq('system:index',ix)).first());qa=i.select('QA_PIXEL');thermal=i.select('ST_B10');emis=i.select('ST_EMIS')
        u=i.select('ST_QA').multiply(.01); d=i.select('ST_CDIST').multiply(.01);t=thermal.multiply(.00341802).add(149).subtract(273.15)
        mask=qa.bitwiseAnd(63).eq(0).And(qa.bitwiseAnd(128).eq(0)).And(qa.rightShift(8).bitwiseAnd(3).lt(2)).And(i.select('QA_RADSAT').eq(0)).And(emis.gt(0)).And(thermal.gt(0)).And(t.gte(-60)).And(t.lte(90)).And(land)
        bands=[u.updateMask(mask).rename('st_qa_k'),d.updateMask(mask).rename('cloud_distance_km'),t.updateMask(mask).rename('clear_lst_c'),area_band(ee,mask,'clear_area',land)]
        for k in (2,3,4,5):
            for distance in (.5,1):
                key=f'area_{k}k_{str(distance).replace(".","p")}km'
                bands.append(area_band(ee,mask.And(u.lte(k)).And(d.gte(distance)),key,land))
        stats=ee.Image.cat(bands).reduceRegion(reducer=ee.Reducer.mean().combine(ee.Reducer.percentile([10,25,50,75,90,95]),sharedInputs=True).combine(ee.Reducer.sum(),sharedInputs=True),geometry=region,crs=crs,scale=scale,maxPixels=10000000,tileScale=4).getInfo()
        keep={k:v for k,v in stats.items() if (k.startswith(('st_qa_k_','cloud_distance_km_','clear_lst_c_')) and not k.endswith('_sum')) or (k.startswith(('area_','clear_area_')) and k.endswith('_sum'))}
        rows.append({'id':i.get('LANDSAT_PRODUCT_ID').getInfo(),'date':i.date().format('YYYY-MM-dd').getInfo(),'statistics':keep})
        print('Acquisition diagnostics:',len(rows),'/',len(ids),flush=True)
    return rows


def sampling_context(ee,region,start,end,dates,daily,native_land,cast,empty,crs,scale):
    """Compare ERA5-Land air on candidate overpass dates versus all available days.
    This is a coarse temporal selection diagnostic, not a correction for LST.
    """
    source='ECMWF/ERA5_LAND/DAILY_AGGR'
    result={'source':source,'metric':'2 m daily air temperature','status':'withheld','candidate_date_air_c':None,'all_day_air_c':None,'candidate_minus_all_c':None,'candidate_dates':len(dates)}
    if not dates:
        result['reason']='no_landsat_candidate_dates';return result
    try:
        col=ee.ImageCollection(source).filterBounds(region).filterDate(start,end).select('temperature_2m').map(lambda i:i.set('date_key',i.date().format('YYYY-MM-dd')))
        subset=col.filter(ee.Filter.inList('date_key',dates)); n=col.size().getInfo(); m=subset.size().getInfo();result.update(all_air_days=n,matched_air_days=m)
        requested=(date.fromisoformat(end)-date.fromisoformat(start)).days
        if n<math.ceil(.8*requested) or m<max(2,math.ceil(.8*len(dates))):result['reason']='insufficient_air_date_coverage';return result
        proj=ee.Image(col.first()).projection()
        # Candidate acquisition dates, not the subset actually accepted by QA.
        im=col.mean().subtract(273.15).rename('all').addBands(subset.mean().subtract(273.15).rename('candidate'))
        v=im.reduceRegion(reducer=ee.Reducer.mean(),geometry=region,crs=proj,scale=proj.nominalScale(),maxPixels=1000000).getInfo()
        a,b=v.get('all'),v.get('candidate')
        if finite(a) and finite(b):result.update(status='diagnostic',all_day_air_c=a,candidate_date_air_c=b,candidate_minus_all_c=b-a,reason=None)
        else:result['reason']='no_air_pixels'
        # Compare air on QA-accepted Landsat pixel-dates against all-day air on the same spatial support.
        # This is only a coarse atmospheric selection diagnostic, not an all-sky LST bias correction.
        land=native_land.reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(crs,None,scale).gte(.8)
        def match(i):
            d=ee.Date(i.get('system:time_start')); accepted=ee.Image(daily.filterDate(d,d.advance(1,'day')).first()).select('lst').mask()
            return i.select('temperature_2m').subtract(273.15).rename('accepted_air').updateMask(accepted).updateMask(land)
        matched=cast(subset.map(match),['accepted_air']); support=matched.count().unmask(0).gte(2).And(land)
        accepted=matched.mean().updateMask(support); baseline=col.mean().subtract(273.15).updateMask(support).rename('baseline_air')
        paired=accepted.addBands(baseline).addBands(accepted.subtract(baseline).rename('accepted_minus_all')).addBands(area_band(ee,support,'accepted_area',land)).addBands(ee.Image.pixelArea().updateMask(land).rename('land_area'))
        q=paired.reduceRegion(reducer=ee.Reducer.mean().combine(ee.Reducer.sum(),sharedInputs=True),geometry=region,crs=crs,scale=scale,maxPixels=10000000,tileScale=4).getInfo()
        total=q.get('land_area_sum') or 0
        result.update(accepted_pixel_date_air_c=q.get('accepted_air_mean'),same_support_all_day_air_c=q.get('baseline_air_mean'),accepted_minus_all_air_c=q.get('accepted_minus_all_mean'),accepted_air_land_coverage=(q.get('accepted_area_sum') or 0)/total if total else 0,accepted_air_min_dates=2)
    except Exception as exc:result.update(status='request_failed',reason=type(exc).__name__+': Earth Engine request failed')
    return result
