import json, hashlib, time, sqlite3
from contextlib import contextmanager
from .config import ROOT,setting
class Cache:
    def __init__(self):
        self.url=setting('DATABASE_URL'); self.path=ROOT/'data'/'heat.sqlite3'; self.path.parent.mkdir(exist_ok=True)
    @contextmanager
    def connect(self):
        if self.url:
            import psycopg
            conn=psycopg.connect(self.url)
        else: conn=sqlite3.connect(self.path,timeout=20)
        try:
            with conn: yield conn
        finally: conn.close()
    def key(self,params): return hashlib.sha256(json.dumps(params,sort_keys=True).encode()).hexdigest()
    def get(self,key,stale=False):
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS heat_cache (key TEXT PRIMARY KEY, created DOUBLE PRECISION NOT NULL, payload TEXT NOT NULL)')
            r=c.execute('SELECT created,payload FROM heat_cache WHERE key='+('%s' if self.url else '?'),(key,)).fetchone()
            if r and (stale or time.time()-r[0]<float(setting('CACHE_TTL_HOURS','72'))*3600): return json.loads(r[1])
    def put(self,key,value):
        p='%s' if self.url else '?'
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS heat_cache (key TEXT PRIMARY KEY, created DOUBLE PRECISION NOT NULL, payload TEXT NOT NULL)')
            c.execute(f'INSERT INTO heat_cache VALUES ({p},{p},{p}) ON CONFLICT(key) DO UPDATE SET created=excluded.created,payload=excluded.payload',(key,time.time(),json.dumps(value,allow_nan=False)))
