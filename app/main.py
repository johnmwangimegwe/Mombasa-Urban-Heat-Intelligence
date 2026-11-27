from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.concurrency import run_in_threadpool
import asyncio, secrets, logging, time
from .models import Ask, ZONES
from .config import ROOT,setting
from .agent import guided_flow, gemini_flow
from .ui import messages,catalog
from .quality import VERSION
app=FastAPI(title='Mombasa Urban Heat Intelligence',docs_url=None if setting('APP_ENV')=='production' else '/docs',redoc_url=None if setting('APP_ENV')=='production' else '/redoc',openapi_url=None if setting('APP_ENV')=='production' else '/openapi.json')
log=logging.getLogger(__name__);semaphore=asyncio.Semaphore(2)
# Fail closed if public deployment has no application token. Cloud Run IAM remains the outer boundary.
if setting('APP_ENV')=='production' and len(setting('APP_TOKEN'))<32:raise RuntimeError('Production requires APP_TOKEN of at least 32 characters.')
@app.exception_handler(RequestValidationError)
async def validation_error(request,exc):
    # Never echo raw input or internal Pydantic context into the browser.
    errors=exc.errors(); messages=[]
    for e in errors:
        msg=e.get('msg','Invalid request').removeprefix('Value error, ')
        if msg not in messages:messages.append(msg)
    return JSONResponse({'detail':'; '.join(messages)[:600]},status_code=422)
@app.middleware('http')
async def protect(request:Request,call_next):
    if request.method=='POST':
        try:
            if int(request.headers.get('content-length','0'))>16384:return JSONResponse({'detail':'Request too large.'},status_code=413)
        except ValueError:return JSONResponse({'detail':'Invalid request size.'},status_code=400)
        # All supported clients send Content-Length. Reject unbounded chunked requests.
        if 'content-length' not in request.headers:return JSONResponse({'detail':'Content-Length required.'},status_code=411)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff';response.headers['X-Frame-Options']='DENY';response.headers['Referrer-Policy']='no-referrer'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'self'"
    if request.url.path.startswith('/api/'):response.headers['Cache-Control']='no-store'
    return response
async def auth(request:Request):
    token=setting('APP_TOKEN')
    if token and not secrets.compare_digest(request.headers.get('X-App-Token',''),token):raise HTTPException(401,'Enter the application access token.')
@app.get('/api/health')
def health():return {'status':'ok','data_mode':setting('DATA_MODE','live'),'agent_mode':setting('AGENT_MODE','gemini'),'live_configured':bool(setting('GEE_PROJECT')),'protocol':'1.0','method_version':VERSION,'policy_status':'scientific review required'}
@app.get('/api/locations')
def locations():return {c:list(z) for c,z in ZONES.items()}
@app.get('/api/catalog')
def get_catalog():return catalog()
@app.post('/api/ask',dependencies=[Depends(auth)])
async def ask(body:Ask):
    if body.mode=='live' and not setting('GEE_PROJECT'):raise HTTPException(400,'Set GEE_PROJECT in .env, authenticate and restart.')
    if body.agent=='gemini' and not (setting('GOOGLE_API_KEY') or setting('GOOGLE_GENAI_USE_VERTEXAI').lower()=='true' or setting('GOOGLE_GENAI_USE_ENTERPRISE').lower()=='true'):raise HTTPException(400,'Configure Gemini API key or Vertex AI credentials in .env.')
    if semaphore.locked():raise HTTPException(429,'Server busy. Retry shortly.')
    started=time.monotonic()
    try:
        async with semaphore:
            if body.agent=='gemini':result,layout,engine=await gemini_flow(body.question,body.previous,body.mode)
            else:result,layout,engine=await run_in_threadpool(guided_flow,body.question,body.previous,body.mode)
            log.info('Analysis completed intent=%s mode=%s elapsed=%.2f',result['plan']['intent'],body.mode,time.monotonic()-started)
            return {'messages':messages(result,layout,body.surface_id,body.previous_layout),'engine':engine,'plan':result['plan'],'layout':layout}
    except ValueError as e:raise HTTPException(422,str(e)[:600]) from e
    except Exception as e:
        log.exception('Analysis request failed')
        raise HTTPException(502,'Analysis failed. Check server logs, API access, data availability and quotas. No replacement data was used.') from e

@app.get('/api/scientific-evidence',dependencies=[Depends(auth)])
def scientific_evidence(city:str,start:str,end:str):
    from .validation import check_window,load_report
    from .offline_observations import inventory,local_matches
    try:
        check_window(city,start,end)
        return {'report':load_report(city,start,end),'offline_inventory':inventory(city,start,end),'offline_matches':local_matches(city,start,end),'policy_status':'Independent scientific review required.'}
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc

@app.get('/')
def index():return FileResponse(ROOT/'static/index.html')
app.mount('/static',StaticFiles(directory=ROOT/'static'),name='static')
