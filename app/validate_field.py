"""Independent surface radiometer matchup. Never compare a 2 m weather station value to LST as ground truth."""
import argparse,csv,json,math,statistics
from datetime import datetime,timezone,timedelta
from pathlib import Path
from .earth import aggregate_scene, initialize, prep, land_mask, CRS, SCALE
from .quality import VERSION

def metrics(rows):
    pairs=[r for r in rows if r.get('landsat_c') is not None];errors=[r['landsat_c']-r['surface_temp_c'] for r in pairs]
    return {'matched_count':len(pairs),'site_count':len({r['site_id'] for r in pairs}),'date_count':len({r['observed_at_utc'][:10] for r in pairs}),'bias_c':statistics.mean(errors) if errors else None,'mae_c':statistics.mean(abs(x) for x in errors) if errors else None,'rmse_c':math.sqrt(statistics.mean(x*x for x in errors)) if errors else None}

def main():
    p=argparse.ArgumentParser();p.add_argument('csv_path');p.add_argument('--out',default='data/field-validation.json');a=p.parse_args()
    path=Path(a.csv_path)
    if not path.is_file():
        p.exit(2,'Field validation not run: input CSV does not exist. Use data/field-reference-format.csv as a template and add genuine measured surface temperatures.\n')
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        required={'site_id','observed_at_utc','longitude','latitude','surface_temp_c','measurement_type','instrument'}
        if not required.issubset(reader.fieldnames or []):p.exit(2,'Field validation not run: required CSV columns are missing. See data/field-reference-format.csv.\n')
        data=[row for row in reader if any(str(v or '').strip() for v in row.values())]
    if not data:
        p.exit(2,'Field validation not run: the CSV contains only a header or blank rows. Collect independent radiometric surface measurements first. The application can run without field validation.\n')
    ee=initialize();rows=[]
    for r in data:
        # Require an instrument and explicit surface measurement, not weather air temperature.
        if r['measurement_type']!='radiometric_surface_temperature' or not r['instrument'].strip() or not r['site_id'].strip():raise ValueError('Each reference must be a documented radiometric surface temperature observation.')
        timestamp=datetime.fromisoformat(r['observed_at_utc'].replace('Z','+00:00'))
        if timestamp.tzinfo is None:raise ValueError('Timezone-aware UTC timestamps required.')
        timestamp=timestamp.astimezone(timezone.utc);lon,lat=float(r['longitude']),float(r['latitude']);temp=float(r['surface_temp_c'])
        if not (-180<=lon<=180 and -90<=lat<=90 and math.isfinite(temp) and -60<=temp<=90):raise ValueError('Invalid coordinate or reference temperature.')
        pt=ee.Geometry.Point([lon,lat]);start=timestamp-timedelta(minutes=30);end=timestamp+timedelta(minutes=30)
        col=ee.ImageCollection('LANDSAT/LC08/C02/T1_L2').merge(ee.ImageCollection('LANDSAT/LC09/C02/T1_L2')).filterBounds(pt).filterDate(start.isoformat(),end.isoformat()).filter(ee.Filter.eq('PROCESSING_LEVEL','L2SP'))
        def diff(i):return i.set('match_delta',ee.Number(i.get('system:time_start')).subtract(timestamp.timestamp()*1000).abs())
        col=col.map(diff).sort('match_delta');out={**r,'observed_at_utc':timestamp.isoformat(),'surface_temp_c':temp,'landsat_c':None,'status':'no_overpass_within_30_minutes'}
        if col.size().getInfo():
            i=ee.Image(col.first());land=land_mask(ee).reduceResolution(reducer=ee.Reducer.mean(),maxPixels=1024).reproject(CRS,None,SCALE).gte(.8)
            values=aggregate_scene(ee,i).select(['lst','uncertainty']).updateMask(land).reduceRegion(reducer=ee.Reducer.first(),geometry=pt,scale=SCALE,crs=CRS).getInfo()
            out.update(landsat_c=values.get('lst'),uncertainty_k=values.get('uncertainty'),product_id=i.get('LANDSAT_PRODUCT_ID').getInfo(),overpass_offset_minutes=i.get('match_delta').getInfo()/60000,status='matched' if values.get('lst') is not None else 'quality_withheld')
        rows.append(out);print(r['site_id'],out['status'],flush=True)
    report={'method_version':VERSION,'created_at':datetime.now(timezone.utc).isoformat(),'metrics':metrics(rows),'rows':rows,'limitations':'Point radiometer and 100 m satellite footprint may differ. Assess instrument calibration, emissivity, representativeness and time matching. No automatic policy approval.'}
    path=Path(a.out);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8');print(json.dumps(report['metrics'],indent=2));print('Saved',path)
if __name__=='__main__':
    try:main()
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit('Field validation not completed: '+str(exc)) from None
