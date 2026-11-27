"""Administrator-only ingestion of licensed, reviewed PDFs and text files.
Pages and hashes are preserved. Optional embeddings are computed through a configured Gemini embedding model.
"""
import argparse, hashlib, json, re
from pathlib import Path
from .config import ROOT,setting
from .validation import save
STORE=ROOT/'knowledge'/'index'
def ingest(path,metadata,embed=False):
    p=Path(path);m=json.loads(Path(metadata).read_text(encoding='utf-8'));required={'title','publisher','url','kind','reviewer','license','year'}
    if not required<=m.keys() or not all(str(m[k]).strip() for k in required) or not m['url'].startswith('https://'):raise ValueError('Supply title, publisher, URL, kind, reviewer, licence and year.')
    if p.stat().st_size>100_000_000:raise ValueError('Document too large.')
    h=hashlib.sha256(p.read_bytes()).hexdigest()
    if p.suffix.lower()=='.pdf':
        from pypdf import PdfReader
        pages=[page.extract_text() or '' for page in PdfReader(p).pages]
    elif p.suffix.lower() in ('.txt','.md'):pages=[p.read_text(encoding='utf-8')]
    else:raise ValueError('Use a text PDF, TXT or Markdown document.')
    docs=[]
    for n,page in enumerate(pages,1):
        words=re.sub(r'\s+',' ',page).split()
        for offset in range(0,len(words),220):
            text=' '.join(words[max(0,offset-30):offset+220]);docs.append({**m,'id':h[:16]+f'-p{n}-{offset}','text':text,'page':n,'document_sha256':h})
    if not docs:raise ValueError('No extractable document text; use reviewed text transcription.')
    if embed:
        model=setting('EMBEDDING_MODEL')
        if not model:raise ValueError('Set EMBEDDING_MODEL to a supported Gemini embedding model.')
        from google import genai
        with genai.Client() as c:
            for d in docs:
                e=c.models.embed_content(model=model,contents=d['title']+' '+d['text']);d['embedding']=list(e.embeddings[0].values);d['embedding_model']=model
    save(STORE/(h+'.json'),docs);return len(docs)
def main():
    p=argparse.ArgumentParser();p.add_argument('document');p.add_argument('metadata');p.add_argument('--embed',action='store_true');a=p.parse_args();print('Indexed chunks:',ingest(a.document,a.metadata,a.embed))
if __name__=='__main__':main()
