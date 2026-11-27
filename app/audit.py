"""Run strict and sensitivity audits on actual imagery, without the application cache."""
import argparse,json
from datetime import datetime,timezone
from pathlib import Path
from .earth import snapshot, initialize, county, land_mask, SOURCES, CRS, SCALE
from .diagnostics import acquisition_audit
from dataclasses import replace
from .quality import STRICT,SENSITIVITY

def main():
    p=argparse.ArgumentParser();p.add_argument('--city',choices=['Mombasa','Nairobi'],default='Mombasa');p.add_argument('--start',default='2022-01-01');p.add_argument('--end',default='2023-01-01');p.add_argument('--sensitivity',action='store_true');p.add_argument('--threshold-sweep',action='store_true');p.add_argument('--acquisitions',action='store_true');p.add_argument('--grid',action='store_true');p.add_argument('--out',default='data/quality-audit.json');a=p.parse_args()
    print('Strict quality audit:',a.city,a.start,a.end,flush=True)
    r=snapshot(a.city,a.start,a.end,a.grid,STRICT,True)
    path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True)
    def save(report):
        tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(path)
    report={'created_at':datetime.now(timezone.utc).isoformat(),'strict':r,'review_status':'not independently validated','complete':False}
    save(report)
    print('Strict results checkpoint:',path,flush=True)
    c=r['county'];print('Research-only observed subset:',c.get('exploratory_lst_c'),'coverage',c.get('exploratory_coverage'),'mean dates',c.get('exploratory_dates'),'mean months',c.get('exploratory_months'),flush=True)
    for prod in (r.get('context') or {}).get('modis_products',[]):
        print('MODIS',prod['sensor'],prod['phase'],'product days',prod.get('scene_days'),'profiles',[(x.get('max_reported_error_k'),x.get('status'),x.get('reason'),x.get('coverage')) for x in prod.get('profiles',[])],'research', (prod.get('research_profile') or {}).get('observed_subset_lst_c'),flush=True)
    for x in [r['county'],*r['zones']]:print(x['name'],x['quality_status'],'LST',x['lst'],'coverage',x['coverage'],'dates',x['observations'],'missing emissivity area km2',x['no_emissivity_km2'],flush=True)
    if a.sensitivity:
        print('Sensitivity audit: 4 K uncertainty, 0.5 km cloud distance; not substituted into strict results.',flush=True)
        report['sensitivity']=snapshot(a.city,a.start,a.end,a.grid,SENSITIVITY,False,extras=False)
        print('Sensitivity county:',report['sensitivity']['county']['quality_status'], 'LST',report['sensitivity']['county']['lst'],'coverage',report['sensitivity']['county']['coverage'],flush=True)
        report['comparison']=[{'name':x['name'],'strict_lst':x['lst'],'strict_coverage':x['coverage'],'sensitivity_lst':y['lst'],'sensitivity_coverage':y['coverage'],'difference_c':y['lst']-x['lst'] if x['lst'] is not None and y['lst'] is not None else None} for x,y in zip([r['county'],*r['zones']],[report['sensitivity']['county'],*report['sensitivity']['zones']])]
    save(report)
    if a.threshold_sweep:
        report['threshold_sweep']=[]
        for k in (2,3,4,5):
            for dist in (.5,1.):
                if k==3 and dist==1.: x=r
                elif k==4 and dist==.5 and 'sensitivity' in report: x=report['sensitivity']
                else:
                    print(f'Sweep: {k} K, {dist} km',flush=True)
                    x=snapshot(a.city,a.start,a.end,False,replace(STRICT,max_st_uncertainty_k=k,min_cloud_distance_km=dist),False,extras=False)
                report['threshold_sweep'].append({'max_k':k,'distance_km':dist,'county':x['county'],'zones':x['zones'],'interpretation':'diagnostic only; not approved policy'})
                save(report)
                print('Sweep result:',k,dist,x['county']['quality_status'],x['county']['lst'],x['county']['coverage'],flush=True)
    if a.acquisitions:
        ee=initialize();region=county(ee,a.city)
        raw=ee.ImageCollection(SOURCES[0]).merge(ee.ImageCollection(SOURCES[1])).filterBounds(region).filterDate(a.start,a.end).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
        report['acquisition_diagnostics']=acquisition_audit(ee,region,raw,land_mask(ee),CRS,SCALE)
    report['complete']=True;save(report);print('Audit saved:',path,flush=True)
if __name__=='__main__':main()
