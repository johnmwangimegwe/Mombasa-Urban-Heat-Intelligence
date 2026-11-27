"""Read-only live Landsat diagnostic. No changes to dashboard measurements or quality policy."""
import argparse
import csv
import json
import math
import statistics
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from . import earth, diagnostics
from .config import ROOT
from .quality import STRICT, finite
from .validation import zones, check_window, save, boundary_fingerprint

STAGES = ('footprint', 'thermal', 'emissivity', 'clear', 'unsaturated',
          'physical', 'qa_available', 'u2', 'u3', 'u4', 'u5', 'strict',
          'research', 'research_rejected_uncertainty', 'research_rejected_distance')
TEMP_STAGES = ('physical', 'u2', 'u3', 'u4', 'u5', 'strict', 'research',
               'research_rejected_uncertainty', 'research_rejected_distance')


def ratio(a, b):
    return a / b if finite(a) and finite(b) and b > 0 else None


def stages(ee, i):
    """Masks on delivered source grid. Match existing QA before testing alternatives."""
    i = ee.Image(i)
    qa, dn, em = i.select('QA_PIXEL'), i.select('ST_B10'), i.select('ST_EMIS')
    u = i.select('ST_QA').multiply(.01)
    d = i.select('ST_CDIST').multiply(.01)
    t = dn.multiply(.00341802).add(149).subtract(273.15).rename('lst')
    footprint = qa.bitwiseAnd(1).eq(0).And(qa.mask())
    thermal = footprint.And(dn.mask()).And(dn.gt(0))
    emissivity = thermal.And(em.mask()).And(em.gt(0))
    clear = emissivity.And(qa.bitwiseAnd(63).eq(0)).And(qa.bitwiseAnd(128).eq(0)).And(qa.rightShift(8).bitwiseAnd(3).lt(2))
    unsaturated = clear.And(i.select('QA_RADSAT').eq(0))
    physical = unsaturated.And(t.gte(STRICT.physical_min_c)).And(t.lte(STRICT.physical_max_c))
    qa_available = physical.And(u.mask()).And(u.gte(0))
    masks = dict(footprint=footprint, thermal=thermal, emissivity=emissivity, clear=clear,
                 unsaturated=unsaturated, physical=physical, qa_available=qa_available)
    for k in (2, 3, 4, 5):
        masks[f'u{k}'] = qa_available.And(u.lte(k))
    masks['strict'] = masks['u3'].And(d.gte(STRICT.min_cloud_distance_km))
    masks['research'] = masks['u5'].And(d.gte(diagnostics.EXPLORATORY_CLOUD_KM))
    masks['research_rejected_uncertainty'] = qa_available.And(u.gt(diagnostics.EXPLORATORY_MAX_K)).And(d.gte(diagnostics.EXPLORATORY_CLOUD_KM))
    masks['research_rejected_distance'] = masks['u5'].And(d.lt(diagnostics.EXPLORATORY_CLOUD_KM))
    return t, u, d, masks


def native_graph(ee, i, native_land):
    t, u, d, masks = stages(ee, i)
    proj = i.select('ST_B10').projection()
    lf = native_land.reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(proj)
    land = lf.gte(.8)
    area = ee.Image.pixelArea()
    bands = [area.updateMask(land).rename('land_m2')]
    for k, m in masks.items():
        support = m.unmask(0, False).And(land)
        bands.append(area.multiply(support).updateMask(land).rename(k+'_m2'))
        if k in TEMP_STAGES:
            bands.append(t.updateMask(support).rename(k+'_temp'))
            bands.append(t.multiply(area).updateMask(support).rename(k+'_weighted'))
    for k, v in [('st_qa_k', u), ('cloud_distance_km', d), ('emissivity', i.select('ST_EMIS').multiply(.0001)), ('transmittance', i.select('ST_ATRAN').multiply(.0001)), ('emissivity_sd', i.select('ST_EMSD').multiply(.0001))]:
        for stage in ('physical','research'):
            bands.append(v.updateMask(masks[stage]).updateMask(land).rename(k+'_'+stage))
    # WorldCover 2021 is a fixed reference, not a 2025 classification claim.
    wc = ee.ImageCollection(earth.SOURCES[3]).first().select('Map')
    for code, label in [(50,'built'), (10,'trees'), (30,'grass'), (40,'crop'), (60,'bare'), (95,'mangrove')]:
        cls = wc.eq(code).reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(proj).gte(.8).And(land)
        bands.append(area.updateMask(cls).rename(label+'_land_m2'))
        for stage in ('physical','research'):
            support = cls.And(masks[stage])
            bands.append(area.updateMask(support).rename(label+'_'+stage+'_m2'))
            bands.append(t.multiply(area).updateMask(support).rename(label+'_'+stage+'_weighted'))
    return ee.Image.cat(bands), proj


def grid_graph(ee, i, native_land):
    """Compare existing requested 100m sampling with explicit overlap aggregation.
    Pair differences are computed only on identical target cells. No calibration.
    """
    t, _, _, masks = stages(ee, i)
    src = i.select('ST_B10').projection()
    dst = ee.Projection(earth.CRS).atScale(earth.SCALE)
    native_fraction = native_land.reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(src)
    source_land = native_fraction.gte(.8)
    target_land = native_land.reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(dst).gte(.8)
    a = ee.Image.pixelArea()
    out = [a.updateMask(target_land).rename('land_m2')]
    for stage in ('strict','research'):
        mask = masks[stage].And(source_land)
        # Native valid temperatures averaged by source-pixel overlap at target resolution.
        agg = t.updateMask(mask).setDefaultProjection(src).reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(dst)
        valid_fraction = mask.unmask(0, False).setDefaultProjection(src).reduceResolution(ee.Reducer.mean(), maxPixels=1024).reproject(dst)
        # Require >=80% of the whole target cell to be accepted land samples.
        agg = agg.updateMask(valid_fraction.gte(.8)).updateMask(target_land)
        # Same screen evaluated on the existing 100m requested grid, without explicit overlap aggregation.
        sampled = t.updateMask(masks[stage]).reproject(dst).updateMask(target_land)
        joint = agg.mask().And(sampled.mask())
        for name, im in [('sampled',sampled), ('aggregated',agg), ('sampled_joint',sampled.updateMask(joint)), ('aggregated_joint',agg.updateMask(joint))]:
            k = stage+'_'+name
            out.extend([a.updateMask(im.mask()).rename(k+'_m2'), im.multiply(a).rename(k+'_weighted')])
    return ee.Image.cat(out), dst


def props(ee, image, proj, areas, with_percentiles=False):
    rd = ee.Reducer.sum()
    if with_percentiles:
        rd = rd.combine(ee.Reducer.percentile([5,25,50,75,95]), sharedInputs=True)
    return {f['properties']['name']:f['properties'] for f in image.reduceRegions(collection=areas, reducer=rd, crs=proj, tileScale=4).getInfo()['features']}


def native_summary(p):
    den = p.get('land_m2_sum') or 0
    s = {'land_km2':den/1e6, 'stages':{}, 'land_cover':{}, 'retrieval':{}}
    for k in STAGES:
        area = p.get(k+'_m2_sum') or 0
        row = {'coverage':ratio(area,den), 'area_km2':area/1e6}
        if k in TEMP_STAGES:
            row.update(mean_c=ratio(p.get(k+'_weighted_sum'),area), percentiles_c={str(q):p.get(k+'_temp_p'+str(q)) for q in (5,25,50,75,95)})
        s['stages'][k] = row
    for label in ('built','trees','grass','crop','bare','mangrove'):
        den_cls = p.get(label+'_land_m2_sum') or 0
        s['land_cover'][label] = {'land_km2':den_cls/1e6}
        for k in ('physical','research'):
            area = p.get(label+'_'+k+'_m2_sum') or 0
            s['land_cover'][label][k] = {'coverage':ratio(area,den_cls),'mean_c':ratio(p.get(label+'_'+k+'_weighted_sum'),area)}
    for name in ('st_qa_k','cloud_distance_km','emissivity','transmittance','emissivity_sd'):
        s['retrieval'][name] = {k:{str(q):p.get(name+'_'+k+'_p'+str(q)) for q in (5,50,95)} for k in ('physical','research')}
    return s


def grid_summary(p):
    # Single reducer outputs use input band names without _sum suffix.
    den = p.get('land_m2') or 0
    out = {}
    for stage in ('strict','research'):
        r = {}
        for mode in ('sampled','aggregated','sampled_joint','aggregated_joint'):
            k = stage+'_'+mode; area = p.get(k+'_m2') or 0
            r[mode] = {'coverage':ratio(area,den),'mean_c':ratio(p.get(k+'_weighted'),area)}
        x,y = r['sampled_joint']['mean_c'],r['aggregated_joint']['mean_c']
        r['sampling_minus_aggregation_c'] = x-y if finite(x) and finite(y) else None
        out[stage] = r
    return out


def summarize(rows):
    groups = defaultdict(list)
    for r in rows:
        if r.get('status') == 'processed':
            groups[(r['area'],r['time_utc'][:7])].append(r)
    output = []
    for (area,month),rs in sorted(groups.items()):
        result = {'area':area,'month':month,'scene_count':len(rs),'unique_dates':len({r['time_utc'][:10] for r in rs})}
        for k in ('physical','strict','research'):
            result[k+'_scenes_with_support'] = sum((r['native']['stages'][k]['area_km2'] or 0)>0 for r in rs)
        shifts=[]; grids=[]
        for r in rs:
            v=r['native']['stages']; a,b=v['research']['mean_c'],v['physical']['mean_c']
            if finite(a) and finite(b): shifts.append(a-b)
            g=r['grid']['research']['sampling_minus_aggregation_c']
            if finite(g):grids.append(g)
        result['median_research_minus_clear_c']=statistics.median(shifts) if shifts else None
        result['median_sampled_minus_aggregated_common_cells_c']=statistics.median(grids) if grids else None
        output.append(result)
    return output


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--city',choices=earth.ZONES,default='Mombasa');p.add_argument('--start',default='2025-01-01');p.add_argument('--end',default='2025-04-01')
    p.add_argument('--area',action='append',help='Repeat to select named study areas; default all.');p.add_argument('--out',default='data/validation/temperature-root-cause.json');args=p.parse_args()
    check_window(args.city,args.start,args.end)
    known={args.city,*earth.ZONES[args.city]}
    if args.area and not set(args.area)<=known:p.error('Unknown study area. Choose '+', '.join(sorted(known)))
    ee=earth.initialize(); region=earth.county(ee,args.city); native=earth.land_mask(ee); fc=zones(ee,args.city,region)
    if args.area:fc=fc.filter(ee.Filter.inList('name',args.area))
    out=Path(args.out);out=out if out.is_absolute() else ROOT/out
    report={'city':args.city,'start':args.start,'end':args.end,'boundary_fingerprint':boundary_fingerprint(),'areas':args.area or sorted(known),'status':'in_progress','rows':[],'errors':[], 'notes':['Native delivered 30m samples have approximately 100m effective thermal resolution.','Scene statistics are descriptive, not quarterly area estimates.','Explicit 100m aggregation requires 80% valid land support; compare only common cells for grid differences.','No temperature is corrected or promoted to policy status by this audit.']}
    save(out,report)
    for asset in earth.SOURCES[:2]:
        col=ee.ImageCollection(asset).filterBounds(region).filterDate(args.start,args.end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
        inventory=col.reduceColumns(ee.Reducer.toList(2),['system:index','system:time_start']).get('list').getInfo() or []
        for ix,ts in inventory:
            when=datetime.fromtimestamp(ts/1000,timezone.utc).isoformat()
            try:
                i=ee.Image(col.filter(ee.Filter.eq('system:index',ix)).first()); n,np=native_graph(ee,i,native); g,gp=grid_graph(ee,i,native)
                a=props(ee,n,np,fc,True); b=props(ee,g,gp,fc)
                for name, row in a.items():
                    if name not in b:raise ValueError('Missing comparison area '+name)
                    report['rows'].append({'status':'processed','area':name,'product':asset+'/'+ix,'time_utc':when,'native':native_summary(row),'grid':grid_summary(b[name])})
            except Exception as exc:
                report['errors'].append({'product':asset+'/'+ix,'time_utc':when,'error':str(exc)});print('Scene failed:',ix,str(exc),flush=True)
            report['monthly_summary']=summarize(report['rows']);save(out,report);print('Audited:',ix,when,flush=True)
    report['status']='completed_with_errors' if report['errors'] else 'completed' if report['rows'] else 'no_acquisitions';save(out,report)
    fields=['area','month','scene_count','unique_dates','physical_scenes_with_support','strict_scenes_with_support','research_scenes_with_support','median_research_minus_clear_c','median_sampled_minus_aggregated_common_cells_c']
    with out.with_suffix('.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(report.get('monthly_summary',[]))
    print('Saved:',out,'status:',report['status'],flush=True)
    if report['status']!='completed':raise SystemExit(2)

if __name__=='__main__':main()
