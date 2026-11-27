"""Local arithmetic and missing-value tests; no satellite measurements are fabricated."""
from app.temperature_root_cause import native_summary, grid_summary, summarize, ratio


def test_missing_and_zero():
    assert ratio(0,10)==0
    assert ratio(None,10) is None
    assert ratio(1,0) is None
    assert native_summary({})['stages']['strict']['mean_c'] is None


def test_support_and_temperature():
    s=native_summary({'land_m2_sum':10000,'physical_m2_sum':8000,'physical_weighted_sum':320000,'research_m2_sum':4000,'research_weighted_sum':180000})
    assert s['stages']['physical']['mean_c']==40
    assert s['stages']['research']['mean_c']==45
    assert s['stages']['research']['coverage']==.4
    assert s['stages']['strict']['mean_c'] is None


def test_common_grid_and_month_summary():
    p={'land_m2':10000,'research_sampled_joint_m2':5000,'research_sampled_joint_weighted':225000,'research_aggregated_joint_m2':5000,'research_aggregated_joint_weighted':215000}
    g=grid_summary(p)
    assert g['research']['sampling_minus_aggregation_c']==2
    s=native_summary({'land_m2_sum':10000,'physical_m2_sum':8000,'physical_weighted_sum':320000,'research_m2_sum':4000,'research_weighted_sum':180000})
    r=summarize([{'status':'processed','area':'Likoni','time_utc':'2025-01-02T08:00:00+00:00','native':s,'grid':g}])
    assert r[0]['median_research_minus_clear_c']==5
    assert r[0]['median_sampled_minus_aggregated_common_cells_c']==2
    assert r[0]['strict_scenes_with_support']==0
