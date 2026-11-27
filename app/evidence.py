"""Local, reviewable retrieval of source-grounded paraphrases. No invented URLs or unrestricted ingestion."""
import json,re,math
from functools import lru_cache
from collections import Counter
from .config import ROOT, setting

def tokens(text):return re.findall(r'[a-z0-9]+',text.lower())
def corpus():
    data=json.loads((ROOT/'evidence/sources.json').read_text(encoding='utf-8'))
    for p in (ROOT/'knowledge'/'index').glob('*.json'):
        data.extend(json.loads(p.read_text(encoding='utf-8')))
    if len({d['id'] for d in data})!=len(data):raise ValueError('Duplicate evidence ID')
    return data

def retrieve(query,limit=5):
    docs=corpus(); q=set(tokens(query));bags=[Counter(tokens(d['title']+' '+d['text'])) for d in docs];avg=sum(sum(b.values()) for b in bags)/len(bags)
    def score(b):
        return sum(math.log(1+(len(bags)-sum(w in c for c in bags)+.5)/(sum(w in c for c in bags)+.5))*b[w]*2.2/(b[w]+1.2*(.25+.75*sum(b.values())/avg)) for w in q if b[w])
    lexical={d['id']:score(b) for d,b in zip(docs,bags)}
    semantic={};model=setting('EMBEDDING_MODEL')
    if model and any(d.get('embedding_model')==model for d in docs):
        try:
            from google import genai
            from google.genai import types
            with genai.Client(http_options=types.HttpOptions(timeout=10000,retry_options=types.HttpRetryOptions(attempts=1))) as c:
                qv=c.models.embed_content(model=model,contents=query).embeddings[0].values
            for d in docs:
                v=d.get('embedding',[])
                if d.get('embedding_model')==model and len(v)==len(qv):
                    den=math.sqrt(sum(x*x for x in v)*sum(x*x for x in qv));semantic[d['id']]=sum(x*y for x,y in zip(v,qv))/den if den else 0
        except Exception:
            # Literature retrieval degrades to BM25; never degrade numerical science.
            semantic={}
    lr={k:i+1 for i,k in enumerate(sorted((k for k in lexical if lexical[k]>0),key=lambda k:-lexical[k]))}
    sr={k:i+1 for i,k in enumerate(sorted((k for k in semantic if semantic[k]>.3),key=lambda k:-semantic[k]))}
    def rank(d):return (1/(60+lr[d['id']]) if d['id'] in lr else 0)+(1/(60+sr[d['id']]) if d['id'] in sr else 0)
    ranked=sorted(docs,key=lambda d:(-rank(d),d['id']))
    return [{k:v for k,v in d.items() if k not in ('embedding','embedding_model')} for d in ranked[:max(0,min(limit,8))] if rank(d)>0]
