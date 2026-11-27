"""A2UI 1.0 wire messages, custom catalog and offline validation against upstream schemas."""
import json,uuid
from functools import lru_cache
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from .config import ROOT
CATALOG='org.devfest-pwani:mombasa-heat:1.0'
BINDINGS={'EvidencePanel':'thermalEvidence','MetricCards':'metrics','GeoHeatMap':'map','RankingChart':'ranking','ComparisonPanel':'comparison','TimeSeriesChart':'series','ScatterChart':'scatter','DataTable':'table','InsightPanel':'insights','QualityPanel':'metadata'}
LAYOUTS={'overview':['MetricCards','GeoHeatMap','RankingChart','InsightPanel','QualityPanel'],'hotspots':['MetricCards','GeoHeatMap','RankingChart','DataTable','InsightPanel','QualityPanel'],'threshold':['MetricCards','GeoHeatMap','RankingChart','DataTable','InsightPanel','QualityPanel'],'compare':['ComparisonPanel','GeoHeatMap','InsightPanel','QualityPanel'],'trend':['TimeSeriesChart','MetricCards','GeoHeatMap','InsightPanel','QualityPanel'],'relationship':['ScatterChart','GeoHeatMap','InsightPanel','QualityPanel'],'persistence':['GeoHeatMap','DataTable','InsightPanel','QualityPanel'],'change':['GeoHeatMap','DataTable','InsightPanel','QualityPanel']}

# Evidence is always the first deterministic component, regardless of agent ordering.
LAYOUTS={k:['EvidencePanel',*v] for k,v in LAYOUTS.items()}

def default_layout(intent):return list(LAYOUTS[intent])
def validate_layout(items,intent):
    if not items or len(items)>9 or len(set(items))!=len(items) or not set(items)<=BINDINGS.keys():raise ValueError('Use unique approved component types only.')
    if not set(default_layout(intent))<=set(items):raise ValueError('Missing required components for '+intent)
    return ['EvidencePanel',*[i for i in items if i!='EvidencePanel']]

def catalog():
    comps={'HeatDashboard':{'type':'object','properties':{'component':{'const':'HeatDashboard'},'children':{'type':'array','minItems':1,'maxItems':9,'uniqueItems':True,'items':{'type':'string'}},'title':{'const':{'@path':'/title'}}},'required':['component','children','title'],'allowedParents':['Surface']}}
    for component,key in BINDINGS.items():
        comps[component]={'type':'object','properties':{'component':{'const':component},'data':{'const':{'@path':'/'+key}}},'required':['component','data'],'allowedParents':['HeatDashboard']}
    return {'$schema':'https://json-schema.org/draft/2020-12/schema','$id':'https://a2ui.org/specification/v1_0/catalog.json','protocolVersion':'1.0','title':'Mombasa Heat Catalog','catalogId':CATALOG,'components':comps,'functions':{},'$defs':{'anyComponent':{'oneOf':[{'$ref':'#/components/'+k} for k in comps]},'anyFunction':{'not':{}}}}
@lru_cache(maxsize=1)
def validator():
    files={name:json.loads((ROOT/'schemas'/name).read_text()) for name in ('agent_to_renderer.json','common_types.json','catalog_definition.json')}
    reg=Registry()
    for name,s in files.items():reg=reg.with_resource(s['$id'],Resource.from_contents(s))
    c=catalog();reg=reg.with_resource(c['$id'],Resource.from_contents(c))
    return Draft202012Validator(files['agent_to_renderer.json'],registry=reg)

def messages(result,layout,previous_id=None,previous_layout=None):
    layout=validate_layout(layout,result['plan']['intent']); sid='heat-'+uuid.uuid4().hex
    components=[{'id':'root','component':'HeatDashboard','title':{'@path':'/title'},'children':['view-'+str(i) for i in range(len(layout))]}]+[{'id':'view-'+str(i),'component':c,'data':{'@path':'/'+BINDINGS[c]}} for i,c in enumerate(layout)]
    msgs=[{'version':'1.0','createSurface':{'surfaceId':sid,'catalogId':CATALOG}},{'version':'1.0','updateComponents':{'surfaceId':sid,'components':components}},{'version':'1.0','updateDataModel':{'surfaceId':sid,'path':'/','value':result}}]
    if previous_id and previous_layout==layout:
        msgs=[{'version':'1.0','updateDataModel':{'surfaceId':previous_id,'path':'/','value':result}}]
    elif previous_id:
        msgs.insert(0,{'version':'1.0','deleteSurface':{'surfaceId':previous_id}})
    for m in msgs:validator().validate(m)
    return msgs
