"""Import reviewed, QA-screened observation rasters from external providers.
No generic interpretation of provider-specific raw NetCDF/HDF flags. See docs.
"""
import argparse, hashlib, json, shutil, math
from pathlib import Path
from datetime import datetime, timezone
from .config import ROOT
from .validation import agreement, save

STORE=ROOT/'data'/'observations'
REQUIRED={'sensor','instrument_family','product_id','source_url','time_utc','time_precision_minutes','phase','effective_resolution_m','unit','qa_protocol','reviewer','kind','city'}
def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()
def stamp(value):
    d=datetime.fromisoformat(value.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Timezone-aware acquisition time required.')
    return d.astimezone(timezone.utc)
def check_meta(m):
    if REQUIRED-set(m):raise ValueError('Missing metadata: '+', '.join(sorted(REQUIRED-set(m))))
    if m['city'] not in ('Mombasa','Nairobi') or m['kind'] not in ('satellite_observation','model_context') or m['phase'] not in ('day','night') or m['unit'] not in ('K','C'):raise ValueError('Invalid city, measurement kind, phase or unit.')
    for k in ('sensor','instrument_family','product_id','qa_protocol','reviewer'):
        if not isinstance(m[k],str) or not m[k].strip():raise ValueError('Missing reviewed provenance: '+k)
    if not m['source_url'].startswith('https://'):raise ValueError('Provide authoritative HTTPS product source.')
    stamp(m['time_utc'])
    if not 30<=float(m['effective_resolution_m'])<=50000 or not 0<=float(m['time_precision_minutes'])<=1440:raise ValueError('Invalid resolution or time precision.')
    m['effective_resolution_m']=float(m['effective_resolution_m']);m['time_precision_minutes']=float(m['time_precision_minutes'])
    return m

def import_raster(meta_path,raster_path):
    import rasterio
    import numpy as np
    m=check_meta(json.loads(Path(meta_path).read_text(encoding='utf-8')));p=Path(raster_path)
    with rasterio.open(p) as src:
        if src.driver!='GTiff' or src.count!=3 or src.crs is None or src.transform.is_identity:raise ValueError('Supply georeferenced three-band GeoTIFF: physical LST, binary accepted land QA, uncertainty K.')
        if src.width*src.height>100_000_000:raise ValueError('Subset product to the study area first (100 million pixel maximum).')
        n=0;total=0;tsum=0.;usum=0.
        for _,win in src.block_windows(1):
            t,q,u=src.read(window=win,masked=True);valid=(q.filled(0)==1)&~np.ma.getmaskarray(t)&~np.ma.getmaskarray(u)
            c=t.data-273.15 if m['unit']=='K' else t.data
            if np.any(valid & (~np.isfinite(c)|~np.isfinite(u.data)|(c<-60)|(c>90)|(u.data<0))):raise ValueError('QA-accepted pixels have invalid temperature or uncertainty.')
            if np.any(~np.ma.getmaskarray(q)&~np.isin(q.data,[0,1])):raise ValueError('QA band must be binary accepted land mask, not provider raw flags.')
            valid &= (u.data<=3)
            n+=int(valid.sum());total+=valid.size;tsum+=float(c[valid].sum(dtype='float64'));usum+=float(u.data[valid].sum(dtype='float64'))
        if not n:raise ValueError('No reviewed valid pixel observations in raster.')
    h=digest(p);key=hashlib.sha256((h+json.dumps(m,sort_keys=True)).encode()).hexdigest(); dest=STORE/key;dest.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest/'observation.tif');m.update(id=key,sha256=h,accepted_native_samples=n,reviewed_raster_mean_c=tsum/n,reviewed_raster_mean_error_k=usum/n,accepted_sample_fraction=n/total,registered_at=datetime.now(timezone.utc).isoformat());save(dest/'metadata.json',m);return m

def inventory(city,start,end):
    rows=[]
    for p in STORE.glob('*/metadata.json'):
        try:
            m=check_meta(json.loads(p.read_text(encoding='utf-8')));d=stamp(m['time_utc']).date().isoformat()
            if m['city']==city and start<=d<end and m.get('id')==p.parent.name and (p.parent/'observation.tif').is_file():rows.append(m)
        except (ValueError,KeyError,OSError):continue
    return sorted(rows,key=lambda m:m['time_utc'])

def compatible(a,b,max_minutes=30):
    if a['city']!=b['city'] or a['kind']!='satellite_observation' or b['kind']!='satellite_observation' or a['phase']!=b['phase'] or a['instrument_family']==b['instrument_family']:return False
    ta,tb=stamp(a['time_utc']),stamp(b['time_utc']);return ta.date()==tb.date() and abs((ta-tb).total_seconds())/60+float(a['time_precision_minutes'])+float(b['time_precision_minutes'])<=max_minutes

def compare(a,b):
    """Local matchup on explicit joint land-QA support, no fine-to-coarse sharpening.
    Effective resolution is supplied from provider docs, not inferred from delivery grid.
    """
    import numpy as np, rasterio
    from rasterio.warp import reproject,transform_bounds,Resampling
    from rasterio.transform import from_origin
    if not compatible(a,b):raise ValueError('Require distinct instruments, matching phase, and UTC acquisition times with combined precision within 30 minutes.')
    crs='EPSG:32737';scale=math.ceil(max(a['effective_resolution_m'],b['effective_resolution_m'])/30)*30;fine=scale/10
    paths=[STORE/m['id']/'observation.tif' for m in (a,b)];bounds=[]
    for m,p in zip((a,b),paths):
        if digest(p)!=m['sha256']:raise ValueError('Observation checksum mismatch.')
        with rasterio.open(p) as s:bounds.append(transform_bounds(s.crs,crs,*s.bounds,densify_pts=21))
    x0=math.ceil(max(v[0] for v in bounds)/scale)*scale;x1=math.floor(min(v[2] for v in bounds)/scale)*scale;y0=math.ceil(max(v[1] for v in bounds)/scale)*scale;y1=math.floor(min(v[3] for v in bounds)/scale)*scale
    w,h=round((x1-x0)/scale),round((y1-y0)/scale)
    if w<=0 or h<=0:return {'status':'no_common_footprint','metrics':agreement([],[]),'pairs':[]}
    if w*h>200000:raise ValueError('Subset rasters to a smaller common study region first.')
    transform=from_origin(x0,y1,fine,fine);shape=(h*10,w*10);arr=[]
    for m,p in zip((a,b),paths):
        with rasterio.open(p) as s:
            t,q,u=s.read(masked=True);v=t.filled(np.nan).astype('float32') if np.issubdtype(t.dtype,np.floating) else t.astype('float32').filled(np.nan)
            if m['unit']=='K':v-=273.15
            v[(q.filled(0)!=1)|np.ma.getmaskarray(u)|~np.isfinite(v)|~np.isfinite(u.data)|(u.astype('float32').filled(999)>3)|(u.astype('float32').filled(-1)<0)]=np.nan
            target=np.full(shape,np.nan,dtype='float32');reproject(v,target,src_transform=s.transform,src_crs=s.crs,src_nodata=np.nan,dst_transform=transform,dst_crs=crs,dst_nodata=np.nan,resampling=Resampling.nearest);arr.append(target)
    joint=np.isfinite(arr[0])&np.isfinite(arr[1]);mask=joint.reshape(h,10,w,10);counts=mask.sum(axis=(1,3));good=counts>=80;values=[]
    for v in arr:
        z=np.where(joint,v,0).reshape(h,10,w,10).sum(axis=(1,3));values.append(np.divide(z,counts,out=np.zeros_like(z),where=counts>0))
    pairs=[{'x_m':x0+(int(j)+.5)*scale,'y_m':y1-(int(i)+.5)*scale,'a':float(values[0][i,j]),'b':float(values[1][i,j]),'common_fraction':float(counts[i,j]/100)} for i,j in zip(*np.where(good))]
    result={'status':'matched_research' if len(pairs)>=10 else 'insufficient_common_cells','source_a':a['id'],'source_b':b['id'],'product_a':a['product_id'],'product_b':b['product_id'],'time_a':a['time_utc'],'time_b':b['time_utc'],'grid_m':scale,'crs':crs,'common_cells':len(pairs),'candidate_cells':w*h,'metrics':agreement([r['a'] for r in pairs],[r['b'] for r in pairs]),'pairs':pairs,'limitations':'Common raster extent, not official county coverage. Binary land QA and timing supplied by reviewed import metadata; consistency only.'}
    return result

def local_match_path(city,start,end):return ROOT/'data'/'validation'/f'local_{city.lower()}_{start}_{end}.json'
def compare_all(city,start,end):
    from .validation import check_window
    check_window(city,start,end);items=inventory(city,start,end);rows=[];used=set()
    for a in items:
        # Closest time per instrument family; no favourable-temperature selection.
        candidates={}
        for b in items:
            if not compatible(a,b):continue
            delta=abs((stamp(a['time_utc'])-stamp(b['time_utc'])).total_seconds())
            k=b['instrument_family']
            if k not in candidates or delta<candidates[k][0]:candidates[k]=(delta,b)
        for _,b in candidates.values():
            k=tuple(sorted((a['id'],b['id'])))
            if k in used:continue
            used.add(k)
            try:r=compare(a,b)
            except (ValueError,OSError) as exc:r={'status':'request_failed','reason':str(exc),'source_a':a['id'],'source_b':b['id']}
            rows.append(r)
    result={'city':city,'start':start,'end':end,'created_at':datetime.now(timezone.utc).isoformat(),'matchups':rows,'policy_status':'Research consistency only; imported provenance must be reviewed.'};save(local_match_path(city,start,end),result);return result

def local_matches(city,start,end):
    p=local_match_path(city,start,end)
    if not p.exists():return []
    try:
        x=json.loads(p.read_text(encoding='utf-8'));ids={m['id'] for m in inventory(city,start,end)}
        return [r for r in x['matchups'] if r.get('source_a') in ids and r.get('source_b') in ids]
    except (ValueError,KeyError,OSError):return []

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='action',required=True);i=s.add_parser('import');i.add_argument('metadata');i.add_argument('raster');allp=s.add_parser('compare-all');allp.add_argument('--city',default='Mombasa');allp.add_argument('--start',required=True);allp.add_argument('--end',required=True);c=s.add_parser('compare');c.add_argument('id_a');c.add_argument('id_b');c.add_argument('--out',default='data/validation/local-match.json');a=p.parse_args()
    if a.action=='import':print(json.dumps(import_raster(a.metadata,a.raster),indent=2));return
    if a.action=='compare-all':
        r=compare_all(a.city,a.start,a.end);print('Saved',local_match_path(a.city,a.start,a.end),'pair attempts',len(r['matchups']));return
    def get(i):
        if len(i)!=64 or any(c not in '0123456789abcdef' for c in i):raise ValueError('Invalid observation identifier.')
        return check_meta(json.loads((STORE/i/'metadata.json').read_text()))
    r=compare(get(a.id_a),get(a.id_b));save(Path(a.out),r);print(json.dumps(r['metrics'],indent=2))
if __name__=='__main__':main()
