"""Export a QA-screened individual Landsat or ECOSTRESS scene to Drive for local matchups."""
import argparse, json, re
from pathlib import Path
from datetime import datetime, timezone
from . import earth, validation

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--city',choices=earth.ZONES,default='Mombasa');p.add_argument('--image-id',required=True,help='Exact Earth Engine product ID from a scientific audit');p.add_argument('--reviewer',required=True);p.add_argument('--metadata-out',required=True);p.add_argument('--drive-folder',default='MombasaHeatObservations');a=p.parse_args()
    asset=next((v for v in (*earth.SOURCES[:2],validation.PRODUCTS[0]['asset']) if a.image_id.startswith(v+'/')),None)
    if not asset or not re.fullmatch(r'[A-Za-z0-9_.-]+',a.image_id[len(asset)+1:]):p.error('Use an exact supported Landsat or ECOSTRESS scene ID.')
    ee=earth.initialize();roi=earth.county(ee,a.city);raw=ee.Image(a.image_id);info=raw.get('system:time_start').getInfo();t=datetime.fromtimestamp(info/1000,timezone.utc);eco=asset==validation.PRODUCTS[0]['asset']
    if not eco and raw.get('PROCESSING_LEVEL').getInfo()!='L2SP':p.error('Landsat requires an L2SP thermal product.')
    lon=roi.centroid(100).coordinates().get(0).getInfo();hour=(t.hour+t.minute/60+t.second/3600+lon/15)%24
    if eco and not (7<=hour<17 or hour<5 or hour>=19):p.error('Twilight ECOSTRESS scene: phase not assigned under this protocol.')
    phase='day' if not eco or 7<=hour<17 else 'night';scale=70 if eco else 100;proj=ee.Projection(earth.CRS).atScale(scale)
    image=validation.eco_prep(ee,raw).select(['lst','error']) if eco else earth.prep(ee,raw).select(['lst','uncertainty'])
    land=validation.land_at(ee,earth.land_mask(ee),proj);image=image.updateMask(land);accepted=image.select(0).mask().And(image.select(1).mask()).unmask(0,False)
    output=image.select(0).rename('lst_c').unmask(-9999,False).addBands(accepted.rename('accepted_land')).addBands(image.select(1).rename('error_k').unmask(-9999,False)).toFloat().clip(roi)
    name='heat_'+re.sub(r'[^A-Za-z0-9_-]','_',a.image_id.split('/')[-1])[:75]
    meta={'city':a.city,'sensor':'ECOSTRESS' if eco else 'Landsat '+('8' if 'LC08' in asset else '9'),'instrument_family':'ECOSTRESS' if eco else 'Landsat '+('8' if 'LC08' in asset else '9'),'product_id':a.image_id,'source_url':validation.CATALOG+asset.replace('/','_'),'time_utc':t.isoformat(),'time_precision_minutes':5,'phase':phase,'effective_resolution_m':scale,'unit':'C','qa_protocol':'Project strict scene QA, 80% reference land; nominal scene timestamp; review spatial and temporal support','reviewer':a.reviewer,'kind':'satellite_observation'}
    task=ee.batch.Export.image.toDrive(image=output,description=name,folder=a.drive_folder,fileNamePrefix=name,region=roi,scale=scale,crs=earth.CRS,maxPixels=100000000,fileFormat='GeoTIFF',formatOptions={'noData':-9999});task.start()
    meta['earth_engine_export_task_id']=task.id;validation.save(Path(a.metadata_out),meta);print('Earth Engine task submitted:',task.id);print('Metadata saved:',a.metadata_out);print('Check Earth Engine Tasks and Drive for completion. Import the actual GeoTIFF only after review.')
if __name__=='__main__':main()
