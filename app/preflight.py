"""Verify real service access without printing credentials. No synthetic analytical data."""
import argparse, asyncio, json
from .earth import initialize,county
from .agent import guided_flow,gemini_flow
from .config import setting

def main():
    p=argparse.ArgumentParser();p.add_argument('--gemini',action='store_true');p.add_argument('--warm',action='store_true');p.add_argument('--live',action='store_true');p.add_argument('--models',action='store_true');args=p.parse_args()
    if args.models:
        from google import genai
        from google.genai import types
        c=genai.Client(http_options=types.HttpOptions(timeout=20000,retry_options=types.HttpRetryOptions(attempts=1)))
        for m in c.models.list():
            if 'flash' in (m.name or ''):print(m.name)
        return
    ee=initialize();print('Earth Engine authenticated:',setting('GEE_PROJECT'),flush=True)
    for city in ['Mombasa','Nairobi']:
        g=county(ee,city);print(city,'boundary area km²:',round(g.area(10).getInfo()/1e6,2),flush=True)
    if args.gemini:
        from google import genai
        from google.genai import types
        print('Checking Gemini connectivity:',setting('GEMINI_MODEL'),flush=True)
        with genai.Client(http_options=types.HttpOptions(timeout=20000,retry_options=types.HttpRetryOptions(attempts=1))) as c:
            answer=c.models.generate_content(model=setting('GEMINI_MODEL'),contents='Respond with OK.');print('Gemini response received:',bool(answer.text),flush=True)
        print('Gemini direct request passed. Use --live with --gemini to test the complete ADK workflow.',flush=True)
    if args.live:
        print('Running a real Landsat analysis; this may require several Earth Engine reductions.',flush=True)
        r,l,e=asyncio.run(gemini_flow('Which parts of Mombasa are hottest?',None,'live')) if args.gemini else guided_flow('Which parts of Mombasa are hottest?',None,'live')
        print('Live workflow returned. Strict qualification is separate from successful execution.',flush=True)
        print(json.dumps({'engine':e,'layout':l,'metrics':r['metrics'],'thermal_evidence':[{k:v for k,v in a.items() if k not in ('native_acquisitions','daily_area_series','all_thermal_products')} for a in r.get('thermalEvidence',[])],'area_quality':r['metadata']['area_quality'],'method_version':r['metadata']['method_version'],'product_context':[{'city':x['city'],'context':x.get('context')} for x in r['metadata']['audits']]},indent=2),flush=True)
    if args.warm:
        for q in ['Which parts of Mombasa are hottest?','Compare Mombasa and Nairobi','How does vegetation relate to temperature?']:
            print('Processing:',q,flush=True);r,l,e=guided_flow(q,None,'live');print(json.dumps({'query':q,'source':r['source'],'metrics':r['metrics']},indent=2),flush=True)
if __name__=='__main__':main()
