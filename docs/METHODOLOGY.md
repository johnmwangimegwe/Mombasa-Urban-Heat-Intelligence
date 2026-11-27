# Current estimator note

The evidence-first estimator supersedes any earlier nearest-neighbour sampling descriptions: explicitly aggregate accepted source samples by overlap onto 100 m cells before monthly compositing, require 80% accepted source-land support, and withhold areas with any wholly unsupported strict month. See [EVIDENCE_FIRST.md](EVIDENCE_FIRST.md) for authoritative current rules. Original QA and minimum coverage remain.

# Scientific methodology and quality controls

The internal processing fingerprint is derived from the scientific source files. Dates are UTC acquisition dates and the end date is exclusive. This methodology is an explicit screening policy chosen for this application, not an internationally certified standard. Validate the thresholds against local conditions before using outputs for policy.

## Sources and spatial support

Landsat 8 and 9 Collection 2 Tier 1 Level 2, `LANDSAT/LC08/C02/T1_L2` and `LANDSAT/LC09/C02/T1_L2`, are the primary thermal sources. The inventory retains product IDs, satellite, date and processing level. Only L2SP has usable ST retrievals; L2SR scenes remain in the audit inventory. Sources: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2 and https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2.

Use geoBoundaries v6 ADM1 or a locally approved GeoJSON. Analysis CRS is EPSG:32737 (UTM 37S), nominal 100 m sampling and 1 km grid. Landsat thermal data have a coarser native footprint than the distributed 30 m product. A fixed 2021 ESA WorldCover water classification and JRC surface-water occurrence >=90% exclude permanent water. At least 80% reference land within a 100 m cell is required; mangroves are retained when land support qualifies. Scene-level water flags exclude additional water on the acquisition date. Tidal and mixed-pixel effects remain limitations. The denominator is eligible analysis land, not official total county area. Fixed land cover is used for consistent comparison, not to infer historical coastline changes.

## Thermal scaling and screening

`LST_C = ST_B10 * 0.00341802 + 149 - 273.15`. Values are not clipped to an expected local climate range. The broad physical screen is -60 to 90°C. A qualified area mean >=45°C receives an explicit review flag; it is not automatically changed or declared erroneous.

| Stage | Requirement and interpretation |
|---|---|
| Acquisition inventory | Tier 1 Landsat 8/9 scenes and processing level. L2SR has no usable thermal band. |
| Footprint | Non-fill QA_PIXEL. |
| Emissivity | ST_EMIS exists and is positive; reported as a separate availability diagnostic. |
| Thermal availability | ST_B10 exists and is positive. |
| Clear land | QA_PIXEL bits 0 to 5 clear (fill, dilated cloud, cirrus, cloud, shadow, snow); water bit 7 clear; cloud confidence below medium; valid emissivity. |
| Radiometric quality | QA_RADSAT == 0. Conservative combined filter also excludes flagged optical saturation and terrain occlusion. |
| Retrieval uncertainty | ST_QA * 0.01 <= 3 K. |
| Distance from clouds | ST_CDIST * 0.01 >= 1 km. |
| Physical values | Temperature between -60 and 90°C. |
| Coastal land | >=80% reference land at 100 m and scene water flag clear. |
| Temporal adequacy | Unique valid dates and qualifying months, as below. |
| Spatial adequacy | At least 60% of eligible land has temporally qualified pixels. Otherwise LST is withheld. |

QA stages are recorded as area-weighted square kilometres summed over unique acquisition dates (pixel-day km²), not independent error probabilities. `missing_thermal_pixel_day_km2 = footprint_pixel_day_km2 - thermal_pixel_day_km2`. `no_emissivity_km2` and `never_thermal_km2` identify eligible land observed by at least one thermal-product footprint but never having the indicated retrieval. Missing emissivity is consistent with ASTER GED gaps; it does not establish the cause of every missing pixel. USGS explains the persistent emissivity problem at https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature-data-gaps-due-missing-aster-ged and cloud-related caveats at https://www.usgs.gov/landsat-missions/landsat-collection-2-known-issues. A real missing measurement is never replaced by an invented Landsat value, another sensor's temperature or an interpolation.

## Temporal aggregation

Scenes overlapping on the same date contribute a single per-pixel daily median. Each requested calendar month contributes its median of available quality-screened dates, if at least one date is valid. The period pixel estimate is the equally weighted mean of qualifying monthly medians. This reduces imbalance caused by more acquisitions in some months. The minimum number of unique dates is max(2 for intervals below 45 days or 3 otherwise, ceil(1.5 × intersected months)); minimum qualifying months is ceil(0.75 × intersected months). For intervals >=330 days, every calendar quarter must be represented. An annual window therefore requires at least 18 distinct dates and nine qualifying months; a January to March window requires at least five dates and three months. Missing seasons are not silently averaged as zero. Minimum and mean valid date/month counts are recorded over qualified pixels. Annual estimates remain clear-sky estimates, not all-weather temperature averages. Persistent cloud-related selection bias can remain even after screening.

Spatial mean, minimum and maximum are calculated for the qualified composite. Retrieval uncertainty is the mean of monthly ST_QA summaries over qualified pixels; the maximum field describes the maximum pixel-level composite uncertainty. It is not a standard error or confidence interval. The average per-pixel daily temperature standard deviation describes observed temporal variability, not sensor uncertainty. Candidate coverage and qualified coverage are distinct. Missing or failed qualifications preserve diagnostic fields and set scientific values to null.

## Context and independent checks

MODIS Terra `MODIS/061/MOD11A1` uses `LST_Day_1km * 0.02 - 273.15`. The QC mandatory and data-quality fields must be good; emissivity error code <=1 and LST error code 0 (<=1 K). Require >=80% reference land within MODIS cells. Full-window MODIS is independently aggregated from monthly medians with >=3 valid days per month, >=75% months and >=60% coarse eligible land coverage. It is coarse context when Landsat has gaps, not a replacement. A separate cross-check matches Landsat candidate UTC dates to Terra, aggregates Landsat to the MODIS projection, requires >=60% fine support, applies both masks and requires at least three and half of matching dates per coarse cell and 60% coarse land coverage. The resulting paired period-mean cells report signed bias, spatial MAE and spatial RMSE. Overpass times, emissivity algorithms and footprints differ. These statistics are not ground-truth accuracy. If the dataset is unavailable for a requested period, the value is withheld. https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD11A1.

ERA5-Land `ECMWF/ERA5_LAND/DAILY_AGGR` supplies daily mean 2 m air temperature, converted from K to °C, with at least 80% daily temporal coverage. At approximately 11 km resolution this is coarse modeled context, not a local meteorological observation or direct comparison for thermal surface validation. Contains modified Copernicus Climate Change Service information; cite ECMWF/Copernicus according to dataset terms. https://developers.google.com/earth-engine/datasets/catalog/ECMWF_ERA5_LAND_DAILY_AGGR.

NDVI = (NIR - red)/(NIR + red); NDBI = (SWIR - NIR)/(SWIR + NIR), using scaled Landsat reflectances, valid denominators and nonnegative input reflectances. NDVI/temperature association uses jointly screened observation support and at least 60% paired land coverage. Dynamic World `GOOGLE/DYNAMICWORLD/V1` supplies modal built-up class over the window, requiring at least two valid observations and 60% optical support at the analysis grid. Its class fraction is calculated over valid 10 m classifications aggregated to 100 m. Different optical dates can differ from thermal dates. Require at least 60% paired spatial coverage. These are descriptive associations, not causal effects. https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1.

## Analytics and interpretation

- Anomaly = area LST minus qualified county LST, using the same window. This is a relative county anomaly, not a formally rural-referenced urban heat island intensity.
- Threshold = qualifying grid means strictly above a requested temperature. Percentage uses qualified observed grid area. Withheld cells remain gray.
- Comparison = same window, subject to both areas qualifying. Acquisition dates and exact support may differ; do not interpret as a causal or matched-surface comparison.
- Trend = complete calendar months for short histories, complete calendar years for long histories. Partial periods are retained as null. The map represents the latest complete period. No interpolation or trend significance is claimed.
- Change = endpoints of up to five season-matched windows, both qualified and area coverage within 15 percentage points. Exact common pixels are not required, so changes are exploratory until matched common-pixel verification.
- Persistence = fraction of qualified season-matched periods where the grid anomaly is >=2°C, requiring at least three and at least 75% of requested periods. This is not a clinical threshold.
- Correlation = Pearson r of paired grid means. Spatial autocorrelation, elevation, humidity, urban materials and confounders are not modeled. No p-value or causal effect is claimed.

## Sensitivity and provenance

`python -m app.audit --sensitivity` runs an independent alternative profile (4 K uncertainty, 0.5 km distance), with the same temporal and coverage gates. Strict and alternative results are reported separately. No automatic quality relaxation. The cache key includes method version, policy, sources, geometry-file hash, named zones, period and resolution. Reports include product IDs, dates, retrieval timestamp, review flags and evidence IDs. The method fingerprint is refreshed automatically when scientific modules change. Archive reviewed audit exports for reproducibility.

Independent Code Editor diagnostics and a real radiometric surface-temperature matchup tool are included. Neither an internal numerical check nor agreement with MODIS alone certifies a policy-ready dataset. Read `POLICY_RELEASE.md` before decision use.


## Independent observations and diagnostic maps

The strict 3 K uncertainty and 1 km cloud distance profile, minimum unique dates, monthly distribution and 60% spatial coverage remain unchanged. Explicit default projections are attached to daily and monthly composites. The equal-metre analysis grid is a 100 m sampling grid, not a claim of 100 m independent thermal measurements. The 1 km display cells summarize supported samples. A missing-emissivity area denotes no usable emissivity at any intersecting observation in the selected period. It is consistent with possible ASTER GED gaps but is not proof of cause or permanence.

Research-only Landsat estimates use 5 K uncertainty, 1 km cloud distance, the same physical, cloud, water and saturation masks, at least two unique dates per pixel, and at least half of the requested months. Monthly medians are equally weighted; area means are over the qualifying research subset, not the full geographic area. Coverage, mean observation count, months and uncertainty accompany every estimate. No research-only temperature can be promoted into the strict result, even at high coverage. Monthly availability maps show the proportion of reference land with at least one accepted date in a month, independently for strict and research screens. `--threshold-sweep` recomputes eight strict-style qualification diagnostics for 2, 3, 4 and 5 K crossed with 0.5 and 1 km; results are diagnostic only. `--acquisitions` reports percentile distributions of ST_QA (K), cloud distance (km), and screened temperature (C), plus retained areas for all eight combinations (square metres per scene, not unique-day area). No missing value is imputed.

Independent optical NDVI/NDBI are computed from QA-screened Landsat surface reflectance including L2SR images; at least two distinct dates and half of requested months per pixel, followed by 60% spatial coverage. Dynamic World built-up uses its own classification support, not thermal availability. The previous paired fields are retained specifically for descriptive temperature relationships. Neither independent optical product implies a qualified LST estimate.

Independent MODIS context now includes Terra MOD11A1 and Aqua MYD11A1 day and night, each with separate 1 K and 2 K reported-error QC profiles. Both retain mandatory good quality, data-quality code 0, emissivity error code <=1, 80% minimum coarse reference land, three days per qualifying month, 75% months and 60% eligible reference land coverage. At least 75% of the requested calendar dates must be available in the collection. Eligible and qualified coarse reference land areas use pixel area times reference land fraction; report eligibility separately from coverage. An observed subset can be shown only as such if overall coverage fails. These coarse estimates must never be interpreted as neighbourhood temperature or Landsat gap-filling. Sources: https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD11A1 and https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MYD11A1. The existing matched Terra daytime comparison stays separate from full-window context.

Sampling diagnostics compare ERA5-Land daily 2 m air on Landsat candidate dates and on QA-accepted pixel-dates (minimum two per fine sample) against all available daily air, including the latter on identical spatial support. These are diagnostic indicators of temporal sampling, not an all-sky LST estimate, an atmospheric correction, or a measure of sensor bias. ERA5-Land is coarse model-based context. A direct clear-sky versus all-sky LST assessment needs appropriate additional thermal data or field observations.

All policies require real independent validation, explicit handling of coverage and common spatial support, and documented scientific approval. No field observations are bundled. See SCIENTIFIC_WORKFLOW.md for run commands and limitations.

## Availability and evidence classification

Strict Landsat screening and the 60% area requirement are unchanged. The extra date-count and month-count bands are reduced over all eligible land, including zeros, and over candidate pixels separately. This distinguishes a failed area qualification from the total absence of observations. The strict uncertainty-stage retention is the ratio of uncertainty-passing to unsaturated pixel-day area. Counts and areas are diagnostics, not temperatures. The 5 K research profile remains independent, with at least two dates and half the requested months; research LST at or above 45 C carries a review flag.

The MODIS research profile accepts mandatory QA codes 0 and 1 only (both indicate a produced retrieval), data quality code 0, emissivity error code 0 or 1, and LST error code 0 or 1 (reported error category at most 2 K). It rejects non-produced and cloud-related mandatory flags. Each supported coarse pixel must have at least three days in total and at least one day in each of at least half the requested months. Mean monthly medians are computed only on that support; weighted aggregation uses eligible reference land area. Report actual product calendar, candidate coverage, mean produced days, represented months, supported valid days and coverage on both eligible and reference land. Research values never populate the strict `lst_c` field and never replace Landsat. Strict MODIS profiles retain three days per month, 75% months, 75% product-calendar coverage and 60% eligible land coverage. The matched-date check uses the same strict QC decoder.

One available MODIS card per sensor and phase is selected deterministically: prefer a qualified 1 K strict profile, then a qualified 2 K strict profile, then a separately labelled research-only observed subset if one exists. This is a presentation choice, not automatic scientific calibration. All profiles, including nulls, remain in CSV and audit JSON. The available-measurements cards omit nulls, not zero-valued measurements. The strict map remains available, and threshold queries never switch to a research temperature map automatically. Comparisons show each observed subset with its own coverage and do not calculate a research-only temperature difference.

Dynamic World built-up fraction describes the share of supported classified reference land with modal built class (which includes roads and urban open spaces), not building footprint coverage. Named zones are study buffers unless approved geometries are configured.


## Independent scientific evidence

See [scientific workflow](SCIENTIFIC_WORKFLOW.md) for separate product masks, acquisition distributions, common-time and common-footprint ECOSTRESS and local raster matchups, observed subset support, rural reference conditions and optional literature embeddings. These results are research evidence, not automatic calibration or policy approval. The 3 K strict screen is unchanged. No fusion or imputation is automatically applied.
