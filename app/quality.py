"""Versioned, conservative screening rules, not regulatory or clinical thresholds."""
from datetime import date
from math import ceil, isfinite
from dataclasses import dataclass, asdict

# Internal content fingerprint prevents mixing incompatible processing outputs.
from pathlib import Path
import hashlib
VERSION = hashlib.sha256(b''.join((Path(__file__).parent/n).read_bytes() for n in ('quality.py','earth.py','diagnostics.py','validation.py','rural_reference.py','environment.py','offline_observations.py','evidence_first.py'))).hexdigest()[:20]
MIN_COVERAGE = .60
MIN_RELATION_COVERAGE = .60
MIN_PERSISTENCE_PERIODS = 3
MIN_MODIS_LAND = .80
@dataclass(frozen=True)
class Policy:
    max_st_uncertainty_k: float = 3.0
    min_cloud_distance_km: float = 1.0
    min_coverage: float = MIN_COVERAGE
    min_month_fraction: float = .75
    min_days_per_month: int = 1
    physical_min_c: float = -60.0
    physical_max_c: float = 90.0

STRICT = Policy()
SENSITIVITY = Policy(max_st_uncertainty_k=4.0,min_cloud_distance_km=.5)

def month_windows(start, end):
    a,b=date.fromisoformat(str(start)),date.fromisoformat(str(end))
    out=[]
    while a<b:
        nxt=min(b,date(a.year+(a.month==12),a.month%12+1,1))
        out.append((a.isoformat(),nxt.isoformat()));a=nxt
    return out

def requirements(start,end,policy=STRICT):
    days=(date.fromisoformat(str(end))-date.fromisoformat(str(start))).days
    months=len(month_windows(start,end))
    if not 28<=days<=366: raise ValueError('An analysis window must be 28 to 366 days. Use trend for multiple years.')
    # Each represented month must have at least one date; overall minimum is stronger.
    minimum_months=ceil(months*policy.min_month_fraction)
    minimum_days=max(2 if days<45 else 3, ceil(months*1.5))
    return {'requested_days':days,'requested_months':months,'min_months':minimum_months,'min_days':minimum_days,'policy':asdict(policy),'method_version':VERSION}

def finite(v): return isinstance(v,(int,float)) and not isinstance(v,bool) and isfinite(v)

def qualify(row,req):
    """Reject unreliable summaries rather than fill or clip them."""
    out=dict(row); reasons=[]
    if not out.get('land_km2',0): reasons.append('no_land_support')
    if not out.get('candidate_km2',0): reasons.append('no_quality_screened_thermal_pixels')
    if out.get('coverage',0)<req['policy']['min_coverage']: reasons.append('insufficient_spatial_or_temporal_coverage')
    if any(finite(m.get('coverage')) and m['coverage']==0 for m in out.get('monthly_strict_availability',[])): reasons.append('whole_month_without_accepted_land')
    if not finite(out.get('lst')): reasons.append('no_qualified_temperature')
    if not finite(out.get('observations')) or out['observations']<req['min_days']: reasons.append('insufficient_unique_dates')
    if not finite(out.get('months')) or out['months']<req['min_months']: reasons.append('insufficient_months')
    if not finite(out.get('uncertainty_k')): reasons.append('uncertainty_statistic_unavailable')
    elif out['uncertainty_k']>req['policy']['max_st_uncertainty_k']+1e-6: reasons.append('retrieval_uncertainty')
    out['quality_status']='qualified' if not reasons else 'withheld'
    out['quality_reasons']=reasons
    out['min_dates_required']=req['min_days'];out['min_months_required']=req['min_months']
    out['method_version']=VERSION
    # QA-approved but unusually warm values are visible for review, never silently adjusted.
    out['review_flags']=['high_surface_temperature_review'] if finite(out.get('lst')) and out['lst']>=45 else []
    if reasons:
        for k in ('lst','min_lst','max_lst','ndvi','ndbi','built_up','paired_ndvi_lst','paired_built_lst'):out[k]=None
    return out
