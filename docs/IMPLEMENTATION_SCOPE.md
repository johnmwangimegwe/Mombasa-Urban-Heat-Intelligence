# Implementation coverage and scientific release gates

This is real Earth observation decision-support software, not a demonstration-data application. This delivery integrates the scientific infrastructure below. It does not certify Mombasa temperature accuracy without live evaluation.

| Concern | Delivered | Remaining evidence or implementation |
|---|---|---|
| High Landsat temperatures | Per-scene clear/research/strict statistics, temperature distributions, emissivity, atmospheric radiance, screening shifts, native/grid comparison, explicit overlap-weighted aggregation, independent Code Editor estimator | Determine cause of high values using authenticated computations and independent data |
| Missing thermal observations | Strict mask and research subset separation, independent thermal products and availability | Physical gaps remain missing, no automatic replacement |
| Independent sensors | ECOSTRESS, MODIS Terra/Aqua TES, VIIRS NPP/NOAA-20/NOAA-21 adapters; original MOD11/MYD11 | Live verification of each source and adequate temporal support |
| Time and spatial matching | Automated nominal-time ECOSTRESS/Landsat, approximate MOD11/MYD11 view-time matching, class and local cell diagnostics, and reviewed offline raster matching; bias, MAE, RMSE, correlation, date-block diagnostic interval | Validate per-pixel timing, point spread functions and common support; no automated exact-time daily TES matchups |
| Offline datasets | Reviewed three-band GeoTIFF intake, checksum, catalogue, scene export, cross-sensor matching | Obtain Sentinel-3, EUMETSAT, Copernicus hourly and ESA CCI; provider-specific raw NetCDF/HDF decoding and automated downloads are not implemented |
| Environmental context | NDVI, NDBI, EVI, NDWI, Dynamic World, WorldCover, ERA5-Land, SRTM, CHIRPS, JRC water | GHSL, WorldPop, Sentinel-1, OSM, albedo and full vulnerability/radiation integration not implemented; dedicated study required |
| Land-cover bias | WorldCover pure-class observed-subset temperatures, coverage, scene screening shifts | Year-specific land use, finer industrial/residential classification, full class-specific percentiles and independent land-cover validation |
| SUHII | Reviewed reference polygons, same-scene urban/rural mask, elevation and coverage checks, temporal aggregation | Acquire and review rural polygons for actual coastal and meteorological comparability |
| Geographic authority | Configurable approved GeoJSON boundaries | Official ward/subcounty files and reviewer approval not supplied |
| Historical repository | Existing SQLite/PostgreSQL analytical cache, exact-window JSON reports and checksummed local GeoTIFF repository | Full historical downloads and processing, STAC/PostGIS/Zarr warehouse and operational retention jobs not implemented |
| Fusion and gap filling | Strictly separated observed and context values, no synthetic filling | Validated fusion model and spatiotemporal gap-filling with independent evaluation not implemented; scientifically unjustified to activate without real training and reference observations |
| RAG | Curated retrieval, licensed document ingestion with pages and hashes, optional semantic retrieval and BM25 | Supply/review full publications; retrieval relevance and claim attribution evaluation |
| ADK and UI | Existing deterministic analytical tools, exact-window evidence retrieval, independent scientific workspace, expanded map legend, monthly distribution and scatterplot | Bounded extra product computation in normal live queries and resumable full audit; costly matchups run explicitly. No general-purpose automatic claim verifier or trained gap estimator |
| Field accuracy | Existing field matchup CLI and missing-input guard | Actual calibrated representative surface measurements and pre-registered error criteria |
| Policy and operations | Existing private deployment guide, audit provenance and scientific release checklist | Authenticated new graphs, deployment, load/security tests, durable shared artifact storage and formal policy approval |

Do not substitute a plausible temperature range for observed data. Do not claim a model or a literature value independently confirms a satellite retrieval. The high Likoni temperature remains research-only until spatial support and independent observations justify a different status.

The current evidence selection and outstanding gates are detailed in [EVIDENCE_FIRST.md](EVIDENCE_FIRST.md).
