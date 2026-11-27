# Software verification record

## Reviewed inputs

The latest uploaded project archive, current code, three historical quality audit JSONs, and three stored analytical snapshots were inspected. The supplied high-temperature January to March 2025 research results are retained as historical observations, not new validated estimates. The shared archive contains a populated `.env`; revoke the exposed API key and replace it locally. Credentials, virtual environments, private databases and historical user data are excluded from the replacement package. No credentials were used here.

## Tests executed

- 46 pytest tests passed with the Earth Engine Python SDK 1.7.53 available through the local test environment. The tests cover prior regressions, A2UI schema validation, separate strict and research values, graph serialization, matched-statistic calculation, temporal and instrument-family restrictions, local raster import and matchup, report scoping, screening-shift diagnostics and metadata checks.
- Chromium browser smoke passed against the actual frontend and FastAPI test client: eight named analytical scenarios, incremental rendering, missing-value presentation, research-only map, comparison coverage, reversed dates, CSV/JSON downloads and opening the independent evidence workspace without a report.
- Python source compilation and JavaScript syntax checks passed, including the independent Code Editor script.
- The tests use isolated fixtures and mock API responses, not production satellite measurements. The Earth Engine tests verify graph construction and serialization, not live server reductions. The browser smoke test does not verify live ADK/Gemini or the remote computations of each new product.

## Unverified and outstanding

No authenticated Earth Engine, Gemini, ADK, external download, cloud deployment or PostgreSQL integration was run in this environment. No actual new thermal estimates, matched observations, SUHII, independently validated field error or sensor accuracy have been established. The online and local comparison algorithms are screening and research tools, not a certified instrument validation method. Raw provider-specific external preprocessing requires reviewer input. No official administrative geometry, reviewed rural reference, field measurements, or actual external observation files were supplied. Automated fusion, gap filling and several ancillary datasets remain outside the implemented scope, as detailed in IMPLEMENTATION_SCOPE.md. Complete live tests, independent field validation and scientific/policy sign-off before use in binding decisions.

## Evidence-first replacement verification (local)

- 55 Python tests passed using the Earth Engine Python SDK 1.7.53 client-side test API, including new evidence selection, whole-month withholding, no remote work in saved mode, diagnostic scene-selection calculations, local matchup cell count gating and expression serialization for the new source aggregation, ECOSTRESS, MODIS view-time and acquisition graphs.
- Python compilation, JavaScript syntax checks and Chromium browser scenarios passed. Browser API uses isolated test fixtures, not authenticated satellite computation. The browser checks coverage-first default, explicit research layers, comparison details, invalid dates, A2UI rendering and audit/CSV export.
- Actual archive replay (historical saved snapshot and native root-cause audit, not the revised estimator): Terra daytime 32.716724 C, Aqua daytime 37.734086 C, Terra nighttime 25.434331 C and Aqua nighttime 24.252531 C were kept separate. Likoni 46.691835 C and Nyali 42.901684 C remained research-only; both strict headlines were absent. Missing February and the +2.103542 C/+1.681944 C date-selection shifts were recovered directly from the stored native records. The incomplete validation report was not treated as current-method validation. No real observations from the user are included in the deliverable.
- No new authenticated Earth Engine reductions or absolute field validation were performed here. The live estimator, supplementary sensor availability and actual matchups still need execution in the user's authorized environment. See EVIDENCE_FIRST.md.
