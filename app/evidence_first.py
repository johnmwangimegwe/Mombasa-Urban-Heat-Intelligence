"""Question-specific, deterministic thermal evidence selection.

No averaging across products, no inferred neighbourhood temperatures from coarse data,
no promotion of research-only observations, no numerical calibration by literature.
"""
import json, hashlib, logging, statistics, time, re
from pathlib import Path
from datetime import date
from .config import ROOT, setting
from .quality import finite, month_windows, VERSION, MIN_COVERAGE
from . import earth, validation
from .cache import Cache

LOG=logging.getLogger(__name__)

def _mean(xs):
    v=[x for x in xs if finite(x)]
    return statistics.mean(v) if v else None

def _diff(a,b):return a-b if finite(a) and finite(b) else None

def _coverage(v):return max(0.,min(1.,float(v))) if finite(v) else None

def _read(path):
    try:
        if path.stat().st_size>30_000_000:return None
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError,ValueError):return None

def _window(r,city,start,end):
    return isinstance(r,dict) and (r.get('city'),r.get('start'),r.get('end'))==(city,start,end) and r.get('boundary_fingerprint')==validation.boundary_fingerprint()

def root_audit(city,start,end):
    """Native scene audit predates the new estimator; it remains diagnostic only."""
    root=ROOT/'data'/'validation'
    for p in (root/f'temperature-root-cause_{city.lower()}_{start}_{end}.json',root/'temperature-root-cause.json'):
        r=_read(p)
        if _window(r,city,start,end) and r.get('status') in ('completed','completed_with_errors'):
            return r,{'file':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'status':r['status'],'scope':'native scene diagnostic, not current period estimator'}
    return None,None

def historical_acquisitions(city,start,end):
    """Only use previous reports for labelled native diagnostic evidence; never reuse their period values."""
    paths=[validation.report_path(city,start,end)]
    paths.extend(sorted(paths[0].parent.joinpath('history').glob(paths[0].stem+'_*.json'),reverse=True))
    for path in paths:
        r=_read(path)
        if _window(r,city,start,end) and r.get('acquisitions'):
            return r['acquisitions'],{'file':path.name,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'status':'current_method' if r.get('method_fingerprint')==VERSION else 'historical_native_diagnostic','complete':bool(r.get('complete'))}
    return [],None

def compact_root(r):
    rows=[]
    for x in r.get('rows',[]):
        if x.get('status')!='processed':continue
        n=x['native'];s=n['stages'];g=x['grid']['research'];ret=n['retrieval']
        rows.append({'area':x['area'],'date':x['time_utc'][:10],'time_utc':x['time_utc'],'product':x['product'],'kind':'native_scene','clear_c':s['physical']['mean_c'],'clear_coverage':s['physical']['coverage'],'research_c':s['research']['mean_c'],'research_coverage':s['research']['coverage'],'strict_c':s['strict']['mean_c'],'strict_coverage':s['strict']['coverage'],'qa_k':ret['st_qa_k']['physical']['50'],'cloud_km':ret['cloud_distance_km']['physical']['50'],'emissivity':ret['emissivity']['physical']['50'],'transmittance':ret['transmittance']['physical']['50'],'p5_c':s['physical']['percentiles_c']['5'],'p95_c':s['physical']['percentiles_c']['95'],'u5_coverage':s['u5']['coverage'],'sampling_minus_aggregation_c':g['sampling_minus_aggregation_c'],'classes':n['land_cover']})
    return rows

def compact_native(rows):
    out=[]
    for x in rows:
        if x.get('status')!='processed':continue
        out.append({'area':x['name'],'date':x['time_utc'][:10],'time_utc':x['time_utc'],'product':x['product'],'kind':'native_scene','clear_c':x.get('clear_lst_mean'),'clear_coverage':x.get('clear_coverage'),'research_c':x.get('research_lst_mean'),'research_coverage':x.get('research_coverage'),'strict_c':x.get('strict_lst_mean'),'strict_coverage':x.get('strict_coverage'),'qa_k':x.get('st_qa_k_p50'),'cloud_km':x.get('cloud_km_p50'),'emissivity':x.get('emissivity_p50'),'transmittance':x.get('transmittance_p50'),'p5_c':x.get('clear_lst_p5'),'p95_c':x.get('clear_lst_p95')})
    return out

def scene_selection(rows):
    """Equal scene means only. Never a correction offset or a period mean."""
    out=[]
    for area in sorted({r['area'] for r in rows}):
        group=[r for r in rows if r['area']==area and r['kind']=='native_scene'];paired=[r for r in group if finite(r.get('clear_c')) and finite(r.get('research_c'))]
        if not group:continue
        clear=_mean([r.get('clear_c') for r in group]);selected=_mean([r['clear_c'] for r in paired]);screened=_mean([r['research_c'] for r in paired])
        out.append({'area':area,'audited_scenes':len(group),'research_scenes':len(paired),'all_clear_scene_mean_c':clear,'selected_clear_scene_mean_c':selected,'research_scene_mean_c':screened,'date_selection_shift_c':_diff(selected,clear),'within_scene_shift_c':_diff(screened,selected),'max_abs_grid_shift_c':max((abs(r['sampling_minus_aggregation_c']) for r in group if finite(r.get('sampling_minus_aggregation_c'))),default=None),'months':[{ 'month':m,'scenes':sum(r['date'][:7]==m for r in group),'research_scenes':sum(r['date'][:7]==m and finite(r.get('research_c')) for r in group)} for m in sorted({r['date'][:7] for r in group})],'limitation':'Descriptive equal-scene means with unequal spatial support; not an adjustment or quarterly estimate.'})
    return out

def automatic_products(city,start,end,mode,snapshot,report=None):
    """Use a bounded independent cache. Full collection remains a resumable CLI audit.
    Real snapshots carry snapshot_id; fixtures, errors and cached mode never trigger remote fetches.
    """
    try:limit=setting('AUTO_THERMAL_ASSETS','3');limit=len(validation.PRODUCTS) if limit.lower()=='all' else max(0,min(len(validation.PRODUCTS),int(limit)))
    except ValueError:limit=3
    # Prioritize independent daytime products; do not count MOD11 and TES twice as instruments.
    preferred=['NASA/ECOSTRESS/L2T_LSTE/V2','MODIS/061/MOD21A1D','NASA/VIIRS/002/VNP21A1D']
    ordered=sorted(validation.PRODUCTS,key=lambda p:(preferred.index(p['asset']) if p['asset'] in preferred else len(preferred),p['phase']!='day',p['asset']))
    products=ordered[:limit];report_rows=list((report or {}).get('products',[]));cache=Cache()
    key=cache.key({'type':'independent_thermal_context','fingerprint':VERSION,'boundary':validation.boundary_fingerprint(),'city':city,'start':start,'end':end})
    real=bool(re.fullmatch(r'[0-9a-f]{64}',snapshot.get('snapshot_id') or ''))
    try:old=cache.get(key,stale=mode=='cached') if real else None
    except Exception:
        LOG.exception('Independent context cache read failed');old=None
    rows=list((old or {}).get('rows',[])); merged={(r.get('asset'),r.get('phase')):r for r in rows}
    for r in report_rows:
        k=(r.get('asset'),r.get('phase'))
        if r.get('status')!='request_failed' or k not in merged:merged[k]=r
    rows=list(merged.values())
    def done(p):
        expected={'day','night'} if p['kind']=='eco' else {p['phase']}
        return {r.get('phase') for r in rows if r.get('asset')==p['asset'] and r.get('status')!='request_failed'}>=expected
    needed=[p for p in products if not done(p)]
    errors=[]
    if needed and mode=='live' and real and time.time()-(old or {}).get('attempted_at',0)>900:
        try:
            ee=earth.initialize();region=earth.county(ee,city);native=earth.land_mask(ee)
            def checkpoint():
                try:cache.put(key,{'rows':rows,'attempted_at':time.time()})
                except Exception:LOG.exception('Independent context cache write failed')
            validation.contexts(ee,region,native,start,end,checkpoint,rows,products=needed)
            checkpoint()
        except Exception:
            LOG.exception('Automatic supplementary context failed');errors.append('Supplementary request failed; core measurements retained. See terminal logs.')
    states=[]
    for p in validation.PRODUCTS:
        for phase in ('day','night') if p['kind']=='eco' else (p['phase'],):
            match=next((r for r in rows if r.get('asset')==p['asset'] and r.get('phase') in (phase,'variable')),None)
            states.append({'asset':p['asset'],'sensor':p['sensor'],'phase':phase,'status':match.get('status','unknown') if match else 'not_computed','reason':match.get('reason') if match else 'Run the full resumable scientific audit for this product.'})
    return rows,states,errors

def candidate(city,source,sensor,family,phase,scale,value,status,coverage,dates,months,requested,qa,**extra):
    return dict(city=city,source=source,sensor=sensor,family=family,phase=phase,effective_resolution_m=scale,lst_c=value if finite(value) else None,status=status,reference_land_coverage=_coverage(coverage),mean_dates=dates,mean_months=months,requested_months=requested,qa_profile=qa,**extra)

def regional_candidates(snap,products,start,end):
    city=snap['city'];ctx=snap.get('context') or {};n=len(month_windows(start,end));out=[]
    for p in ctx.get('modis_products',[]):
        strict=next((x for x in sorted(p.get('profiles',[]),key=lambda x:x['max_reported_error_k']) if x.get('status')=='context_qualified' and finite(x.get('lst_c'))),None)
        research=p.get('research_profile') or {};q=strict or research
        if not q:continue
        value=q.get('lst_c') if strict else q.get('observed_subset_lst_c');status=q.get('status','withheld')
        out.append(candidate(city,p['source'],'MODIS '+p['sensor'].title(),'MODIS '+p['sensor'].title(),p['phase'],1000,value,status,q.get('reference_land_coverage'),q.get('supported_days_mean'),q.get('supported_months_mean'),n,f"MOD11 {q.get('profile','context')}; error category <= {q.get('max_reported_error_k','?')} K",eligible_land_coverage=q.get('coverage'),calendar_fraction=p.get('calendar_fraction'),reason=q.get('reason')))
    for p in products:
        if p.get('phase') not in ('day','night'):continue
        out.append(candidate(city,p['asset'],p['sensor'],p['family'],p['phase'],100 if p['kind']=='eco' else p['scale'],p.get('lst_c'),p.get('status','withheld'),p.get('reference_land_coverage'),p.get('mean_dates'),p.get('mean_months'),n,p.get('qa_profile','sensor-specific screened observations'),eligible_land_coverage=p.get('coverage'),all_months_coverage=p.get('all_months_coverage'),monthly_availability=p.get('monthly_availability'),reason=p.get('reason')))
    return out

def rank_context(candidates):
    """One principal context per instrument family/phase, never a synthetic fused estimate.
    Preference is completeness, NOT lower temperatures or inferred accuracy. Keep all alternatives.
    """
    eligible=[x for x in candidates if finite(x.get('lst_c')) and x.get('status') in ('context_qualified','research_only') and x.get('effective_resolution_m',0)>=500]
    def score(x):
        cov=x.get('reference_land_coverage');m=x.get('mean_months');n=x.get('requested_months') or 1
        # Missing support is not evidence of completeness. Strict contextual status takes precedence.
        full=finite(cov) and cov>=MIN_COVERAGE and finite(m) and m/n>=.75
        return (bool(full),x['status']=='context_qualified',cov if finite(cov) else -1,m/n if finite(m) else -1,x.get('mean_dates') if finite(x.get('mean_dates')) else -1,x['source'])
    result=[];seen=set()
    for x in sorted(eligible,key=score,reverse=True):
        k=x['family'],x['phase']
        if k not in seen:result.append(x);seen.add(k)
    return sorted(result,key=lambda x:x['phase']!='day')

def area_assessment(r,start,end):
    months=len(month_windows(start,end));avail=r.get('monthly_availability') or []
    missing=[x['month'] for x in avail if finite(x.get('coverage')) and x['coverage']==0]
    strict=r.get('lst') if r.get('quality_status')=='qualified' and finite(r.get('lst')) else None
    # Headline area-period value requires existing strict qualification AND no wholly missing month.
    # Research values are accessible as diagnostics only, irrespective of temperature.
    strict_avail=r.get('monthly_strict_availability') or []
    strict_missing=[x['month'] for x in strict_avail if finite(x.get('coverage')) and x['coverage']==0]
    headline=strict if not strict_missing else None
    return {'name':r['name'],'city':r['city'],'boundary_source':r.get('boundary_source'),'headline_lst_c':headline,'headline_status':'qualified_not_independently_validated' if finite(headline) else 'withheld','research_lst_c':r.get('exploratory_lst_c'),'coverage':r.get('exploratory_coverage'),'mean_dates':r.get('exploratory_dates'),'mean_months':r.get('exploratory_months'),'requested_months':months,'missing_research_months':missing,'missing_strict_months':strict_missing,'strict_reasons':r.get('quality_reasons',[]),'high_temperature_review':bool(r.get('exploratory_review_flags') or r.get('review_flags') or (finite(r.get('exploratory_lst_c')) and r['exploratory_lst_c']>=45)),'worldcover_built_fraction':r.get('worldcover_built_fraction'),'worldcover_built_coverage':r.get('worldcover_built_coverage'),'dynamic_world_built_fraction':r.get('built_independent'),'limitation':'No comparable neighbourhood value is inferred from coarse county LST. Study buffers are not official administrative boundaries.'}

def build(snap,start,end,mode,selected_names,report=None):
    city=snap['city'];products,inventory,errors=automatic_products(city,start,end,mode,snap,report)
    candidates=regional_candidates(snap,products,start,end)
    ra,provenance=root_audit(city,start,end);historical,hp=historical_acquisitions(city,start,end)
    rows=compact_root(ra) if ra else []
    old=compact_native(historical);keys={(x['area'],x['product']) for x in rows};rows.extend(x for x in old if (x['area'],x['product']) not in keys)
    areas=[r for r in [snap['county'],*snap['zones']] if r['name']==city or not selected_names or r['name'] in selected_names]
    names={r['name'] for r in areas};rows=[r for r in rows if r['area'] in names];rows.sort(key=lambda r:(r['date'],r['area']))
    current=[r for r in snap.get('daily_series',[]) if r['area'] in names]
    return {'city':city,'start':start,'end':end,'requested_months':len(month_windows(start,end)),'regional_context':rank_context(candidates),'all_thermal_products':candidates,'fine_context':[x for x in candidates if x['effective_resolution_m']<500 and finite(x.get('lst_c'))],'availability':inventory,'automatic_errors':errors,'areas':[area_assessment(r,start,end) for r in areas],'native_acquisitions':rows,'native_audit_provenance':[p for p in (provenance,hp) if p],'daily_area_series':current,'daily_series_status':snap.get('daily_series_status','not_computed'),'selection_diagnostics':scene_selection(rows),'matchups':[{k:v for k,v in r.items() if k!='pairs'} for r in (report or {}).get('matchups',[])],'modis_view_time':[{k:v for k,v in r.items() if k!='pairs'} for r in (report or {}).get('modis_view_time',[])],'full_audit_complete':bool((report or {}).get('complete')),'air_c':(snap.get('context') or {}).get('air_temperature_c'),'air_days':(snap.get('context') or {}).get('air_days'),'policy_status':'not independently field validated','selection_rule':'Regional phase-specific context ordered by spatial and temporal support and quality status; no cross-sensor averaging or neighbourhood substitution. Strict area LST requires the original qualification and no wholly missing month. All research values are diagnostics.'}
