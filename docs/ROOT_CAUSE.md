# Scientific root-cause investigation

The supplied latest project archive contains the original three audit JSON reports and three cached snapshots. The measurements below were checked directly in those records. The uploaded archive also contains credentials and the local virtual environment; neither is included in the replacement package.

## Root cause 1: strict Landsat qualification

| Window | Unique acquisition dates | Strict land coverage | 4 K sensitivity coverage |
|---|---:|---:|---:|
| 2022 calendar year | 43 | 0% | 0.413% |
| January to March 2025 | 12 | 0% | 2.079% |
| 2025 calendar year | 38 | 0% | 1.304% |

All are below the configured 60% minimum. These are qualified pixel coverage figures, not the fraction of scenes acquired. The 4 K sensitivity also uses a 0.5 km cloud-distance cutoff, whereas strict uses 1 km. This combination is not a controlled one-parameter experiment. The threshold sweep remains available.

For January to March 2025, 1,112.53 km2-days passed the clear-land and saturation screen; 131.75 km2-days passed the 3 K screen. Approximately 88.2% of the previously screened observations were rejected at that step. This is the main measured bottleneck, not a failure to authenticate or retrieve the satellite collections. About 26.04 km2 had no usable thermal retrieval/emissivity in this window. In 2022 this area was 25.53 km2. Persistent gaps need independent thermal context, not arbitrary filling.

The official Landsat Collection 2 Level 2 scaling is ST_B10 * 0.00341802 + 149 - 273.15 for degrees Celsius; ST_QA * 0.01 is the uncertainty in kelvin. Source: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2. No scaling error was found in the reviewed implementation. The thresholds are project choices, not a validated Mombasa-specific standard. There is no independent field dataset to justify lowering strict requirements. A high clear-sky observed-subset temperature is neither a whole-county average nor a weather-station air temperature.

## Root cause 2: why MODIS shows no data

The saved daily-product counts and accepted-pixel statistics distinguish product availability from observation quality. In January to March 2025, both Terra and Aqua have 90 of 90 daily products. Yet Terra daytime averages only 2.24 accepted dates per eligible pixel and 0.01 qualifying months; its qualified coverage is zero. Aqua daytime averages 8.54 accepted dates and 1.48 qualifying months, with 29.06% qualified coverage. The strict profile requires three valid days per qualifying month, three of three months and 60% eligible-land coverage. Terra and Aqua night qualified on 97.61% and 90.80% of eligible land respectively. The paired Terra/Landsat result is separately withheld because sufficient same-date, same-coarse-cell support is lacking.

For 1 January to 25 November 2026 (end exclusive), Terra had 327 of 328 daily products and Aqua had 326. Terra day qualified coverage was 0%; Aqua day 28.31%; Aqua night 16.59%; Terra night 92.96%. Thus the calendar gate did not cause the Aqua missing values. They did not meet the combined monthly and spatial gate. The 1 K and 2 K profiles happen to give identical results in these saved runs. This does not prove that their quality flags are identical everywhere; both profiles also require mandatory QA code 0, which can restrict the benefit of the wider error code.

The revised code adds a separate research-only profile that permits produced mandatory QA code 1 with detailed checks, no cloud/non-produced flags, at most 2 K reported error, minimum three total dates and half-month representation. It also records the actual available calendar and the produced-pixel support before detailed QA. Sources: https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD11A1 and https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MYD11A1. New research observations may become available; this is not guaranteed and they cannot enter strict rankings.

## Root cause 3: presentation and comparison

The old renderer displayed every null metric as a large "No data" or "Withheld" card. The backend also supplied the same sensor/phase twice for 1 K and 2 K and a duplicate Terra full-window card. In the revised renderer, the summary contains finite available metrics only. An explicit note explains strict LST unavailability, and Data quality retains the full inventory and reasons. CSV and JSON exports retain the technical records. When a research-only map is available, overview/hotspot/comparison requests may open it by default with a research-only label; threshold and change requests do not use it as a replacement. Zero is retained when it is a legitimate measurement.

Actual observed-subset estimates in the saved results are 44.60 C for Q1 2025 with 48.58% land coverage, 3.22 valid dates and 2.02 represented months on supported pixels, and 38.86 C for the 2026 partial year with 21.27% coverage, 10.91 valid dates and 7.36 represented months. These are not comparable seasonal windows or equal spatial support; no trend is established. In the 2026 partial-year query, Likoni is 42.24 C on 72.00% coverage and Nyali is 39.54 C on 98.50% coverage, with different valid observation dates and month representation. Their difference is not reported as a qualified comparison. The comparison cards now display each available value with its own coverage, dates, months, uncertainty and boundary source.

The Dynamic World modal built class share is not a building-footprint measure. The 99.9% Likoni result refers to the specified 1 km study buffer, not the whole subcounty. Verify classifications and use approved boundaries for policy. Source: https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_DYNAMICWORLD_V1.

## Root cause 4: field validation and reversed dates

The original field CSV did not exist, then the user copied a header-only template. Both errors are correct refusals to validate without reference observations. The CLI now prints actionable messages and exits with status 2, without a traceback or false report. Field validation is optional for launching the dashboard but necessary for independent accuracy assessment. Real calibrated radiometric surface temperatures are required; weather-station air temperatures cannot be substituted.

The previously reversed date selection is now checked before requests, and API validation errors return readable text instead of raw validation JSON.

## Remaining validation

The patch fixes code-level availability classification, presentation, and diagnostic gaps. It cannot create real thermal measurements where there is no retrieval. No authenticated calculations of the revised pipeline were performed here. Run live preflight, inspect each new dataset result, perform acquisition-level threshold sweeps, collect independent measurements, and obtain scientific review before approving any policy use. Strict thresholds have not been reduced to manufacture results.


## High-temperature audit target

The saved January to March 2025 research-only results are 46.6918 C in Likoni (23.546% coverage), 42.9017 C in Nyali (41.900% coverage) and 44.6013 C for the county subset (48.581% coverage). The numerical conversion is not a demonstrated cause of the high values. The actual root cause of elevated readings remains unresolved until the acquisition distributions, screening shifts, common-support independent observations and field measurements are reviewed.
