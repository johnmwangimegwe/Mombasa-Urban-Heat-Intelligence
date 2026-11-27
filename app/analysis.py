"""Deterministic analysis of quality-qualified observations; no fabricated measurements."""
import math, statistics, time, hashlib, json
from dataclasses import asdict
from pathlib import Path
from datetime import date, datetime, timezone
from . import earth
from .cache import Cache
from .models import QueryPlan
from .config import setting
from .quality import VERSION, STRICT, MIN_COVERAGE, MIN_PERSISTENCE_PERIODS, month_windows, finite
from .evidence import retrieve

def get_snapshot(city,start,end,mode,grid=True,context=True):
    if mode not in ('live','cached'):raise ValueError('Only satellite data is supported.')
    cache=Cache();key=cache.key({'algorithm':VERSION,'policy':asdict(STRICT),'city':city,'start':start,'end':end,'grid':grid,'context':context,'boundary':hashlib.sha256(Path(setting('BOUNDARY_FILE')).read_bytes()).hexdigest() if setting('BOUNDARY_FILE') else earth.SOURCES[4],'zones':earth.ZONES[city],'scale':earth.SCALE,'grid_m':earth.GRID,'sources':earth.SOURCES})
    cached=cache.get(key,stale=mode=='cached')
    if cached:
        if cached.get('quality_policy',{}).get('method_version')!=VERSION:raise ValueError('Incompatible cache version; fetch live.')
        return cached,True
    if mode=='cached':raise ValueError(f'No saved qualified-method satellite result for {city}, {start} to {end}. Run live first.')
    result=earth.snapshot(city,start,end,grid,context=context)
    result['retrieved_at']=datetime.now(timezone.utc).isoformat();result['snapshot_id']=key
    # Do not reuse partially failed optional-product requests as a complete fresh snapshot.
    failed=any(r.get('product_errors') for r in [result['county'],*result['zones'],*result['cells']]) or any(p.get('status')=='request_failed' for p in (result.get('context') or {}).get('modis_products',[]))
    ctx=result.get('context') or {}
    failed=failed or ctx.get('matched_status')=='request_failed' or ctx.get('air_status')=='request_failed' or (ctx.get('sampling_context') or {}).get('status')=='request_failed'
    if result.get('daily_series_status')=='request_failed':failed=True
    if not failed:cache.put(key,result)
    return result,False

def valid(row):return bool(row and row.get('quality_status')=='qualified' and finite(row.get('lst')) and row.get('coverage',0)>=MIN_COVERAGE)

def corr(points):
    if len(points)<3:return None
    xs=[p['x'] for p in points];ys=[p['y'] for p in points]
    if max(xs)==min(xs) or max(ys)==min(ys):return None
    return statistics.correlation(xs,ys)

def periods(start,end):
    out=[];cur=start;yearly=(end-start).days>366
    while cur<end:
        nxt=date(cur.year+1,1,1) if yearly else date(cur.year+(cur.month==12),cur.month%12+1,1)
        nxt=min(nxt,end);out.append((cur.isoformat(),nxt.isoformat()));cur=nxt
    return out

def complete_period(a,b,yearly):
    x,y=date.fromisoformat(a),date.fromisoformat(b)
    return x.day==1 and (y==date(x.year+1,1,1) and x.month==1 if yearly else y==date(x.year+(x.month==12),x.month%12+1,1))

def seasonal_periods(start,end):
    def shift(d,n):
        try:return d.replace(year=d.year-n)
        except ValueError:return d.replace(year=d.year-n,day=28)
    if (end-start).days>366:raise ValueError('Persistence and change require a season of at most one year.')
    return [(shift(start,k).isoformat(),shift(end,k).isoformat()) for k in reversed(range(min(5,start.year-2013+1))) if shift(start,k)>=date(2013,4,1)]

def clean(row):return {k:v for k,v in row.items() if k!='geometry'}
def feature(row):return {'type':'Feature','geometry':row['geometry'],'properties':clean(row)}
def weighted(rows):
    rows=[x for x in rows if valid(x)];w=sum(r['valid_km2'] for r in rows)
    return sum(r['lst']*r['valid_km2'] for r in rows)/w if w else None

def run(plan:QueryPlan,mode):
    t=time.monotonic();hits=0;calls=0;audits=[]
    def fetch(c,s,e,g=True,context=True):
        nonlocal hits,calls
        r,hit=get_snapshot(c,s,e,mode,g,context);calls+=1;hits+=int(hit)
        audits.append({k:r.get(k) for k in ['city','start','end','dates','products','quality_policy','context','retrieved_at','snapshot_id']})
        return r
    s,e=plan.start.isoformat(),plan.end.isoformat();series=[];changes=[];persistence=[];yearly=(plan.end-plan.start).days>366
    # Trends do not compute a misleading full multi-year composite. Latest complete period map is explicit.
    if plan.intent=='trend':
        ps=periods(plan.start,plan.end);complete=[(a,b) for a,b in ps if complete_period(a,b,yearly)]
        if not complete:raise ValueError('Select at least one complete calendar month or year for a trend.')
        map_s,map_e=complete[-1];snaps=[]
        for a,b in ps:
            for c in plan.cities:
                names=plan.locations and [n for n in plan.locations if n in earth.ZONES[c]] or ([] if plan.locations else [c])
                if (a,b) not in complete:
                    series.extend({'date':a,'end':b,'name':n,'city':c,'value':None,'quality_status':'withheld','quality_reasons':['partial_calendar_period']} for n in names);continue
                snap=fetch(c,a,b,(a,b)==(map_s,map_e));
                if (a,b)==(map_s,map_e):snaps.append(snap)
                rows=[r for r in snap['zones'] if r['name'] in plan.locations] if plan.locations else [snap['county']]
                for r in rows:
                    if r:series.append({**clean(r),'date':a,'end':b,'value':r['lst'] if valid(r) else None,'snapshot_id':snap.get('snapshot_id'),'retrieved_at':snap.get('retrieved_at'),**{k:v for k,v in (snap.get('context') or {}).items() if r.get('kind')=='county' and k in ('modis_full_lst_c','modis_full_coverage','modis_full_scene_days','modis_lst_c','modis_matched_landsat_c','modis_valid_days_mean','modis_land_coverage','modis_difference_c','modis_spatial_mae_c','modis_spatial_rmse_c','air_temperature_c','air_days')}})
    else:
        map_s,map_e=s,e;snaps=[fetch(c,s,e) for c in plan.cities]
    county=[x['county'] for x in snaps if valid(x['county'])];zones=[];cells=[];boundaries=[]
    for snap in snaps:
        ref=snap['county']['lst'] if valid(snap['county']) else None
        if snap['county']:boundaries.append(snap['county'])
        for dest,src in [(zones,snap['zones']),(cells,snap['cells'])]:
            for row in src:
                r=dict(row);r['anomaly']=r['lst']-ref if valid(r) and ref is not None else None;dest.append(r)
    scoped=[r for r in zones if not plan.locations or r['name'] in plan.locations]
    target=[r for r in scoped if valid(r)]
    chosen=scoped if plan.locations else [x['county'] for x in snaps if x['county']]
    ranked=sorted(target,key=lambda r:r['lst'],reverse=True)
    if plan.intent=='threshold':ranked=[r for r in ranked if r['lst']>plan.threshold]
    ranked=ranked[:plan.limit]
    all_cells=cells
    if plan.locations and plan.intent!='compare':
        from shapely.geometry import shape
        footprints=[(r['city'],shape(r['geometry'])) for r in scoped if r.get('geometry')]
        all_cells=[r for r in cells if r.get('geometry') and any(c==r['city'] and g.covers(shape(r['geometry']).representative_point()) for c,g in footprints)]
    eligible=[r for r in all_cells if valid(r)];selected=eligible
    if plan.intent=='threshold':selected=[r for r in eligible if r['lst']>plan.threshold]
    valid_area=sum(r['valid_km2'] for r in eligible);above=sum(r['valid_km2'] for r in eligible if r['lst']>plan.threshold)
    comparison=chosen if plan.intent=='compare' else []
    pair_key='paired_ndvi_lst' if plan.relationship=='ndvi' else 'paired_built_lst'
    points=[{'x':r[plan.relationship],'y':r[pair_key],**clean(r)} for r in eligible if finite(r.get(plan.relationship)) and finite(r.get(pair_key))]
    if plan.intent in ('change','persistence'):
        ps=seasonal_periods(plan.start,plan.end);hist={}
        for a,b in ps:
            for c in plan.cities:
                snap=next((x for x in snaps if x['city']==c),None) if (a,b)==(s,e) else fetch(c,a,b)
                ref=snap['county']['lst'] if valid(snap['county']) else None
                for r in snap['cells']:
                    if valid(r) and ref is not None:hist.setdefault((c,r['name']),[]).append((a,r,r['lst']-ref))
        for key,rows in hist.items():
            latest=rows[-1][1];first=rows[0][1]
            # Compare supported areas; common pixel support not guaranteed, so flag exploratory.
            if len(rows)>=2 and rows[-1][0]==s and rows[0][0]==ps[0][0] and abs(latest['coverage']-first['coverage'])<=.15:
                changes.append({**latest,'change':latest['lst']-first['lst'],'baseline':rows[0][0],'baseline_coverage':first['coverage'],'baseline_observations':first['observations'],'baseline_uncertainty_k':first['uncertainty_k'],'baseline_lst':first['lst'],'comparison_support':'similar coverage; not common pixels'})
            if len(rows)>=MIN_PERSISTENCE_PERIODS and len(rows)>=math.ceil(.75*len(ps)):
                persistence.append({**latest,'persistence':sum(x[2]>=2 for x in rows)/len(rows),'period_count':len(rows),'requested_period_count':len(ps),'valid_periods':[x[0] for x in rows]})
        allowed={(r['city'],r['name']) for r in eligible};changes=[r for r in changes if (r['city'],r['name']) in allowed];persistence=[r for r in persistence if (r['city'],r['name']) in allowed]
        selected=changes if plan.intent=='change' else persistence
    metric='change' if plan.intent=='change' else 'persistence' if plan.intent=='persistence' else 'lst'
    source='Google Earth Engine / saved satellite results' if hits==calls else 'Google Earth Engine / satellite results'+(' and saved results' if hits else '')
    title={'overview':'Urban heat overview','hotspots':'Hottest analysis zones','threshold':'Temperature threshold','compare':'Location comparison','trend':'Temperature history','relationship':'Heat and '+('vegetation' if plan.relationship=='ndvi' else 'built-up cover'),'persistence':'Persistent heat anomalies','change':'Season-matched temperature change'}[plan.intent]
    top=max(target,key=lambda r:r['lst'],default=None);insights=[]
    if top:insights.append(f"Warmest qualifying named zone in map window: {top['name']} ({top['lst']:.1f} °C).")
    if plan.intent=='threshold':insights.append(f'{len(selected)} qualifying grid cells have mean LST strictly above {plan.threshold:g} °C; {100*above/valid_area:.1f}% of qualifying observed grid area, not all land.' if valid_area else 'No qualifying land observations.')
    if plan.intent=='compare' and len(comparison)>=2 and all(valid(x) for x in comparison[:2]):insights.append('Individual strict estimates are available. No matched temperature contrast is asserted without comparable observation dates and spatial or land-cover support.')
    r=corr(points)
    if plan.intent=='relationship':insights.append(f'Pearson r = {r:.3f} across {len(points)} paired grid means. Descriptive association only; spatial dependence, elevation and other confounders not controlled.' if r is not None else 'Insufficient nonconstant paired observations.')
    if plan.intent=='trend':insights.append(f'Trend uses complete {"calendar years" if yearly else "calendar months"}; incomplete periods withheld. Map: {map_s} to {map_e}. Gaps are not interpolated.')
    if plan.intent=='persistence':insights.append('Persistence: fraction of qualified season-matched periods with anomaly at least 2 °C, requiring at least three and 75% of requested periods. Not a health threshold.')
    if plan.intent=='change':insights.append('Season-matched change is exploratory; only endpoint coverage within 15 percentage points is compared. Common pixel support and attribution are not established.')
    if not county:insights.append('No representative high-resolution county temperature is available. Regional products provide separate phase-specific context; observed-subset Landsat temperatures remain diagnostic only.')
    if not county:insights.append('No county meets the spatial and temporal quality requirements. Missing values are withheld, not estimated.')
    withheld=[r for r in all_cells if not valid(r)];insights.append(f'{len(withheld)} of {len(all_cells)} grid cells withheld. Gray cells indicate insufficient evidence, not cooler surfaces.')
    flagged=[r for r in chosen+scoped if r.get('review_flags') or r.get('exploratory_review_flags')];
    if flagged:insights.append('High-temperature review flags are present. Check original acquisitions and independent measurements before interpretation.')
    if any((x.get('context') or {}).get('modis_lst_c') is None for x in snaps):insights.append('One or more matched MODIS cross-checks are unavailable; this does not validate or disprove the Landsat result.')
    if plan.intent=='compare' and any(not valid(x) for x in comparison):insights.append('Comparison is incomplete: at least one requested area has insufficient observations. No temperature difference is asserted.')
    # Include missing cells in a separate map layer; do not misrepresent them as below threshold.
    geo={'type':'FeatureCollection','features':[feature(r) for r in selected if r.get('geometry')]}
    missing={'type':'FeatureCollection','features':[feature(r) for r in withheld if r.get('geometry')]}
    outlines={'type':'FeatureCollection','features':[{'type':'Feature','geometry':r['geometry'],'properties':{'name':r['name']}} for r in boundaries if r.get('geometry')]}
    evidence=retrieve(' '.join([plan.intent,plan.relationship,*plan.cities,'land surface temperature missing quality policy']),limit=5)
    metadata={'sources':list(dict.fromkeys(z for x in snaps for z in x['sources'])),'dates':{x['city']:x['dates'] for x in snaps},'scale_m':earth.SCALE,'grid_m':earth.GRID,'min_coverage':MIN_COVERAGE,'cache_hits':hits,'snapshot_requests':calls,'elapsed_s':round(time.monotonic()-t,2),'zone_definition':'Default named 1 km study buffers are not wards. Configured local ward, subcounty or zone geometries retain source labels. Grid selection uses representative points; verify boundaries with local authorities.','method':'Clear-sky daytime LST: explicit overlap-weighted 100 m aggregation with at least 80% accepted source-land support; unique-date composites, monthly medians, equally weighted available months, minimum temporal and spatial coverage. Permanent water excluded; cells must be at least 80% reference land. Mangroves retained where land support qualifies. LST is not air temperature.','method_version':VERSION,'map_period':f'{map_s} to {map_e}','audits':audits,'area_quality':[clean(r) for r in boundaries+scoped],'evidence':evidence,'policy_use':'Screening only. Scientific validation, official boundary approval, ground observations, uncertainty assessment and authorized human review required before policy adoption.'}
    mean=weighted(county) if len(county)==len(plan.cities) else None;all_rows=[{**clean(r),'date':map_s,'end':map_e,'record_type':'area_quality'} for r in boundaries+zones]+[{**clean(r),'date':map_s,'end':map_e,'record_type':'grid_quality'} for r in cells]
    for item in all_rows:
        snap=next(x for x in snaps if x['city']==item['city']);item['snapshot_id']=snap.get('snapshot_id');item['retrieved_at']=snap.get('retrieved_at');item.update({k:v for k,v in (snap.get('context') or {}).items() if item.get('kind')=='county' and k in ('modis_full_lst_c','modis_full_coverage','modis_full_scene_days','modis_lst_c','modis_matched_landsat_c','modis_valid_days_mean','modis_land_coverage','modis_difference_c','modis_spatial_mae_c','modis_spatial_rmse_c','air_temperature_c','air_days')})
    # Full candidate metric inventory is retained in the audit. The public summary shows only
    # actual finite measurements, with an explicit availability note and no duplicate QC cards.
    metrics=[]; inventory=[]
    def add(label,value,unit='',detail='',status='available',reason=None,show=True):
        available=finite(value) or (isinstance(value,str) and bool(value.strip()))
        item={'label':label,'value':value if available else None,'unit':unit,'detail':detail,'status':status if available else 'unavailable','reason':reason}
        inventory.append(item)
        if available and show:metrics.append(item)
    add('Mean qualifying county LST',mean if len(snaps)==1 else None,'°C',detail='Strict screening; not independently field validated.',reason='strict spatial and temporal criteria not met, or multiple counties requested')
    add('Warmest qualifying named zone',top['name'] if top else None,detail='Strict quality-qualified results only',reason='no named zone qualifies')
    add('Qualified grid cells',len(eligible),detail='Strict quality-qualified grid cells',show=bool(eligible))
    add('Qualifying grid area above threshold',100*above/valid_area if valid_area else None,'%',reason='no qualified grid area')
    for snap in snaps:
        ctx=snap.get('context') or {};cr=snap['county'];city=snap['city']
        cov=cr.get('exploratory_coverage'); nd=cr.get('exploratory_dates'); nm=cr.get('exploratory_months'); u=cr.get('exploratory_uncertainty_k')
        def fnum(v,d=1):return f'{v:.{d}f}' if finite(v) else 'not reported'
        detail=f'Observed land: {fnum(cov*100 if finite(cov) else None)}%; mean valid dates: {fnum(nd)}; months: {fnum(nm)}; ST QA: {fnum(u)} K. Not a county-wide estimate.'
        if finite(cr.get('exploratory_lst_c')) and cr['exploratory_lst_c']>=45:detail+=' High-temperature review required.'
        add(city+' exploratory observed-subset LST (research only)',cr.get('exploratory_lst_c'),'°C',detail,'research_only',cr.get('exploratory_reason'))
        add(city+' exploratory land coverage',100*cov if finite(cov) else None,'%',detail='Land represented by the research-only LST estimate',show=finite(cr.get('exploratory_lst_c')))
        add(city+' independent NDVI',cr.get('ndvi_independent'),detail='Optical vegetation index; independent of thermal retrieval',reason=cr.get('independent_optical_status'))
        add(city+' independent NDBI',cr.get('ndbi_independent'),detail='Optical spectral index; independent of thermal retrieval',reason=cr.get('independent_optical_status'))
        add(city+' independent built-up fraction',100*cr['built_independent'] if finite(cr.get('built_independent')) else None,'%',detail='Dynamic World modal built class share on classified land; not building footprint coverage',reason=cr.get('independent_built_status'))
        for prod in ctx.get('modis_products',[]):
            profiles=prod.get('profiles',[]); research=prod.get('research_profile') or {}
            best=next((p for p in sorted(profiles,key=lambda p:p['max_reported_error_k']) if p.get('status')=='context_qualified' and finite(p.get('lst_c'))),None)
            name=f"{city} MODIS {prod['sensor'].title()} {prod['phase']} (1 km)"
            for prof in profiles:
                add(f"{name}, {prof['max_reported_error_k']} K QC",prof.get('lst_c'),'°C',status=prof.get('status','unavailable'),reason=prof.get('reason'),show=False)
            if research:
                add(name+' research diagnostic',research.get('observed_subset_lst_c'),'°C',status='research_only',reason=research.get('reason'),show=False)
            if best:
                add(name,best['lst_c'],'°C',f"{best['max_reported_error_k']} K QC; {fnum(best.get('coverage',0)*100)}% of eligible land; coarse independent context.",'context_qualified')
            elif research.get('status')=='research_only' and finite(research.get('observed_subset_lst_c')):
                add(name+' (research only)',research['observed_subset_lst_c'],'°C',f"Observed subset: {fnum(research.get('coverage',0)*100)}% of eligible land; mean valid dates: {fnum(research.get('supported_days_mean'))}; represented months: {fnum(research.get('supported_months_mean'))}. Not a full-area or Landsat estimate.",'research_only')
            else:
                add(name,None,'°C',reason=prod.get('reason') or research.get('reason') or 'insufficient monthly/spatial support')
        # Terra day full-window is already included in its sensor card; preserve legacy audit field only.
        add(city+' MODIS full-window LST (1 km)',ctx.get('modis_full_lst_c'),'°C',show=False,reason='strict Terra daytime support insufficient')
        add(city+' MODIS matched-date LST cross-check',ctx.get('modis_lst_c'),'°C',detail='Same-day coarse comparison, not exact-time validation or field validation',reason=ctx.get('matched_reason'))
        add(city+' ERA5-Land air temperature',ctx.get('air_temperature_c'),'°C',detail=f"Coarse 2 m air temperature; {ctx.get('air_days',0)} daily products; not surface temperature",reason=ctx.get('air_reason'))
    # Attach only exact-window, matching-method reports; do not launch expensive remote audits per query.
    from .validation import load_report
    from .offline_observations import inventory as external_inventory,local_matches
    from .evidence_first import build as build_thermal_evidence
    thermal_evidence=[]
    metadata['scientific_evidence']=[]
    for snap in snaps:
        c=snap['city']; rep=load_report(c,map_s,map_e); local=external_inventory(c,map_s,map_e)
        metadata['scientific_evidence'].append({'city':c,'start':map_s,'end':map_e,'report_available':bool(rep),'complete':rep.get('complete') if rep else False,'products':rep.get('products',[]) if rep else [],'matchups':[{k:v for k,v in x.items() if k!='pairs'} for x in rep.get('matchups',[])] if rep else [],'urban_rural':{k:v for k,v in rep.get('urban_rural',{}).items() if k!='rows'} if rep else {},'acquisition_review':rep.get('acquisition_review',[]) if rep else [],'offline_matches':[{k:v for k,v in m.items() if k!='pairs'} for m in local_matches(c,map_s,map_e)],'local_observations':[{k:v for k,v in x.items() if k in ('id','sensor','product_id','time_utc','kind','source_url','phase','reviewed_raster_mean_c','reviewed_raster_mean_error_k','accepted_sample_fraction')} for x in local]})
        eb=build_thermal_evidence(snap,map_s,map_e,mode,plan.locations,rep)
        eb['offline_matches']=metadata['scientific_evidence'][-1]['offline_matches']
        eb['offline_inventory']=metadata['scientific_evidence'][-1]['local_observations']
        thermal_evidence.append(eb)
        for x in eb['all_thermal_products']:
            all_rows.append({'name':c,'city':c,'record_type':'thermal_evidence','date':map_s,'end':map_e,**x})
        for x in eb['native_acquisitions']:
            all_rows.append({'name':x['area'],'city':c,'record_type':'native_acquisition_diagnostic',**x})
        for x in eb['selection_diagnostics']:
            if x.get('date_selection_shift_c') is not None and (not plan.locations or x['area'] in plan.locations):
                insights.append(f"{x['area']}: the native audit estimates a descriptive date-selection shift of {x['date_selection_shift_c']:+.2f} °C. This is not a correction factor or a period estimate.")
        if rep:
            for product in rep.get('products',[]):
                add(c+' '+product['sensor']+' '+product['phase']+' LST (research only)',product.get('lst_c'),'°C',detail='Independent observed subset; '+fnum((product.get('coverage') or 0)*100)+'% eligible land; not matched-time validation.',status='research_only',reason=product.get('reason'))
                all_rows.append({'name':c,'city':c,'record_type':'independent_thermal_context','date':map_s,'end':map_e,**product})
    metadata['elapsed_s']=round(time.monotonic()-t,2)
    metadata['thermal_evidence']=thermal_evidence
    metadata['metric_availability']=inventory
    metadata['availability_summary']={'strict_county_qualified':len(county),'county_requested':len(snaps),'strict_grid_qualified':len(eligible),'grid_requested':len(all_cells),'unavailable_metric_count':sum(x['value'] is None for x in inventory),'research_only_count':sum(x['status']=='research_only' for x in metrics),'policy_status':'not independently validated'}
    for snap in snaps:
        for prod in (snap.get('context') or {}).get('modis_products',[]):
            profiles=prod.get('profiles',[]) + ([prod['research_profile']] if prod.get('research_profile') else [])
            for prof in profiles or [{}]:
                all_rows.append({'name':snap['city'],'city':snap['city'],'date':map_s,'end':map_e,'record_type':'modis_county_context','sensor':prod['sensor'],'phase':prod['phase'],'product_source':prod['source'],'product_status':prod['status'],'scene_days':prod.get('scene_days'),'requested_days':prod.get('requested_days'),'produced_coverage':prod.get('produced_coverage'),**prof,'reason':prof.get('reason') or prod.get('reason')})
    export=[{**r,'record_type':'trend'} for r in series] if plan.intent=='trend' else [{**clean(r),'record_type':plan.intent,'date':map_s,'end':map_e} for r in (changes if plan.intent=='change' else persistence if plan.intent=='persistence' else points if plan.intent=='relationship' else comparison if plan.intent=='compare' else ranked)]
    export.extend(all_rows)
    return {'title':title,'scope':', '.join(plan.cities),'period':f'{s} to {e} (end exclusive)','source':source,'mode':mode,'metadata':metadata,'metrics':metrics,'thermalEvidence':thermal_evidence,'map':{'cells':geo,'missing':missing,'boundaries':outlines,'diagnostic_cells':{'type':'FeatureCollection','features':[feature(r) for r in all_cells if r.get('geometry')]},'metric':metric,'threshold':plan.threshold,'mode':mode,'research_default':False,'coverage_default':plan.intent in ('overview','hotspots','compare') and not eligible},'ranking':[clean(r) for r in ranked],'comparison':[clean(r) for r in comparison],'series':series,'scatter':{'points':points,'r':r,'x_label':'NDVI' if plan.relationship=='ndvi' else 'Built-up fraction (Dynamic World)'},'insights':insights,'table':[clean(r) for r in (changes if plan.intent=='change' else persistence if plan.intent=='persistence' else scoped)],'coverage':[clean(r) for r in boundaries+zones],'export_rows':export,'plan':plan.model_dump(mode='json')}
