"""Unit-test doubles only. Not imported by the application."""
import math, hashlib
from app.models import ZONES
from app.quality import requirements, qualify, VERSION

def polygon(lon,lat,dx=.005,dy=.005):
    return {'type':'Polygon','coordinates':[[[lon-dx,lat-dy],[lon+dx,lat-dy],[lon+dx,lat+dy],[lon-dx,lat+dy],[lon-dx,lat-dy]]]}
def snapshot(city,start,end,grid=True,context=True):
    season=math.sin((int(start[5:7])-1)/12*math.tau); year=int(start[:4]); delta=(year-2020)*.13+season*1.8
    zones=[]; cells=[]
    for i,(name,(lon,lat)) in enumerate(ZONES[city].items()):
        base=(31 if city=='Mombasa' else 27)+((i*7)%9)*.55; ndvi=.18+((i*3)%7)*.055
        def row(n,k,x,y,t,v,area):
            return {'name':n,'city':city,'kind':k,'lst':round(t,3),'max_lst':round(t+2,3),'ndvi':round(v,3),'ndbi':round(.32-v,3),'built_up':round(.85-v,3),'observations':4,'valid_km2':area*.9,'land_km2':area,'coverage':.9,'geometry':polygon(x,y,.009 if k=='zone' else .0044,.009 if k=='zone' else .0044)}
        zones.append(row(name,'zone',lon,lat,base+delta,ndvi,3))
        if grid:
            for j in range(9):
                dx=(j%3-1)*.009; dy=(j//3-1)*.009
                cells.append(row(f'{city}-{i}-{j}','grid',lon+dx,lat+dy,base+delta+(j-4)*.22,ndvi-(j-4)*.012,1))
    vals=zones; mean=lambda k: sum(x[k] for x in vals)/len(vals)
    xs=[p[0] for p in ZONES[city].values()]; ys=[p[1] for p in ZONES[city].values()]
    c={'name':city,'city':city,'kind':'county','lst':mean('lst'),'max_lst':max(x['max_lst'] for x in vals),'ndvi':mean('ndvi'),'ndbi':mean('ndbi'),'built_up':mean('built_up'),'observations':4,'valid_km2':sum(x['valid_km2'] for x in vals),'land_km2':sum(x['land_km2'] for x in vals),'coverage':.9,'geometry':polygon((min(xs)+max(xs))/2,(min(ys)+max(ys))/2,(max(xs)-min(xs))/2+.025,(max(ys)-min(ys))/2+.025)}
    req=requirements(start,end)
    def decorate(r):
        r.update(observations=req['min_days']+1,months=req['min_months'],min_observations=req['min_days'],uncertainty_k=1.5,candidate_km2=r['land_km2'],candidate_coverage=1,paired_ndvi_lst=r['lst'],paired_built_lst=r['lst'],ndvi_coverage=.9,built_up_coverage=.9)
        return qualify(r,req)
    return {'city':city,'start':start,'end':end,'dates':[start],'products':[],'county':decorate(c),'zones':[decorate(x) for x in zones],'cells':[decorate(x) for x in cells],'sources':['TEST DOUBLE'],'scale':100,'grid_m':1000,'quality_policy':req,'context':None,'snapshot_id':'test','retrieved_at':'2025-04-01T00:00:00Z'}
