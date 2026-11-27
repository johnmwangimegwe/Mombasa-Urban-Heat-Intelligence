from datetime import date, timedelta
from typing import Literal
from pydantic import BaseModel, Field, model_validator, ConfigDict
City=Literal['Mombasa','Nairobi']
Intent=Literal['overview','hotspots','threshold','compare','trend','relationship','persistence','change']
ZONES={
'Mombasa': {'Likoni':(39.66,-4.09),'Nyali':(39.71,-4.03),'Kisauni':(39.70,-4.00),'Bamburi':(39.71,-3.98),'Changamwe':(39.63,-4.03),'Jomvu':(39.60,-4.01),'Mvita':(39.67,-4.05)},
'Nairobi': {'Westlands':(36.80,-1.26),'Karen':(36.71,-1.32),'Embakasi':(36.91,-1.31),'CBD':(36.82,-1.28)} }
# Optional approved local geometry file defines the supported named zones.
from .config import setting
import json
from pathlib import Path
if setting('BOUNDARY_FILE'):
    from shapely.geometry import shape
    definitions=json.loads(Path(setting('BOUNDARY_FILE')).read_text(encoding='utf-8'))
    for city in list(ZONES):
        custom={}
        for f in definitions['features']:
            p=f['properties']
            if p.get('city')==city and p.get('type') in ('ward','zone','subcounty'):
                name=p.get('name','').strip();g=shape(f['geometry'])
                if not name or name in custom or not g.is_valid or g.is_empty or g.geom_type not in ('Polygon','MultiPolygon') or not p.get('source'):
                    raise ValueError('Invalid or duplicate local named boundary; require name, source and valid polygon.')
                centroid=g.representative_point();custom[name]=(centroid.x,centroid.y)
        if custom:ZONES[city]=custom
class QueryPlan(BaseModel):
    model_config=ConfigDict(extra='forbid')
    intent:Intent='overview'
    cities:list[City]=Field(default_factory=lambda:['Mombasa'],min_length=1,max_length=2)
    locations:list[str]=Field(default_factory=list,max_length=6)
    start:date=date(2025,1,1)
    end:date=date(2025,4,1)
    threshold:float=Field(default=32,ge=0,le=70,allow_inf_nan=False)
    limit:int=Field(default=10,ge=1,le=30)
    relationship:Literal['ndvi','built_up']='ndvi'
    @model_validator(mode='after')
    def validate_plan(self):
        if self.end<=self.start or self.start<date(2013,4,1) or self.end>date.today()+timedelta(days=1) or (self.end-self.start).days>366*12:
            raise ValueError('Use an increasing date interval between April 2013 and today, at most 12 years.')
        if (self.end-self.start).days<28: raise ValueError('Use at least 28 days for a defensible satellite summary.')
        if self.intent!='trend' and (self.end-self.start).days>366: raise ValueError('Use trend for periods longer than one year.')
        if len(set(self.cities))!=len(self.cities) or len(set(self.locations))!=len(self.locations): raise ValueError('Duplicate areas')
        allowed={a for c in self.cities for a in ZONES[c]}
        if not set(self.locations)<=allowed: raise ValueError('Unknown location; choose a supported analysis zone.')
        if self.intent=='compare' and ((self.locations and len(self.locations)<2) or (not self.locations and len(self.cities)<2)): raise ValueError('Choose two cities or at least two named zones for comparison.')
        return self
class Ask(BaseModel):
    model_config=ConfigDict(extra='forbid')
    question:str=Field(min_length=1,max_length=600)
    previous:QueryPlan|None=None
    mode:Literal['live','cached']='live'
    agent:Literal['rules','gemini']='gemini'
    surface_id:str|None=Field(default=None,pattern=r'^heat-[a-f0-9]{32}$')
    previous_layout:list[str]|None=Field(default=None,max_length=9)
