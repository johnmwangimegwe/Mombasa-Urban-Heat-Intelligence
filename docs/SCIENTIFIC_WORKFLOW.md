# Independent scientific evidence workflow

## First run

In Git Bash with the virtual environment activated, install the optional scientific dependencies once:

```bash
python -m pip install -r requirements-science.txt
```

Run one historical period first. All dates are UTC dates, end exclusive.

```bash
python -m app.validation --city Mombasa --start 2025-01-01 --end 2025-04-01
```

The report is checkpointed in `data/validation/mombasa_2025-01-01_2025-04-01.json`. It contains individual Landsat 8 and 9 scene statistics for county and named study areas; native delivered 30 m sample statistics and 100 m grid comparisons; clear, strict and research screening statistics; emissivity, atmospheric transmittance, upwelling/downwelling radiance, cloud distance and retrieval uncertainty; monthly distributions of scene medians; independent product context; nominal-time ECOSTRESS matchups; class-specific temperatures; same-scene urban/rural contrasts if a reviewed reference exists; and environmental context. Check errors and requested steps. The program can finish without a single valid matchup. Successful stages are resumed; failed or interrupted stages are retried. Incompatible reports are archived under `data/validation/history`.

Use `--products-only` to compute independent thermal context first or `--acquisitions-only` to investigate the Landsat scene distributions. Run the unrestricted command for all modules. These are real Earth Engine computations and may be costly or fail because of quota, missing assets or insufficient observations. Do not treat a graph serialization test as an authenticated result.

Repeat the unrestricted run for 2022 and 2025 only after reviewing the initial period:

```bash
python -m app.validation --city Mombasa --start 2022-01-01 --end 2023-01-01
python -m app.validation --city Mombasa --start 2025-01-01 --end 2026-01-01
```

Run `python run.py` and open the independent scientific evidence workspace with the matching city and dates. The usual dashboard retrieves a bounded set of supplementary thermal assets automatically and reads completed exact-window reports. The validation workspace displays the audit tables, monthly scene-median distributions and common-support scatterplot. Download the complete audit. The existing agent can retrieve exact-window report summaries and reviewed external observations; it never sets temperature values or asserts approval.

## Product specifications and limits

* Landsat 8/9: https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC08_C02_T1_L2 and https://developers.google.com/earth-engine/datasets/catalog/LANDSAT_LC09_C02_T1_L2 . Surface temperature is `ST_B10 * 0.00341802 + 149 - 273.15`; ST_QA is `* 0.01` K. Native delivered 30 m pixels are not independent 30 m thermal measurements. Strict 3 K/1 km policy, 60% qualified coverage and temporal rules remain unchanged. Research-only subset is a separate estimator.
* ECOSTRESS: https://developers.google.com/earth-engine/datasets/catalog/NASA_ECOSTRESS_L2T_LSTE_V2 . Physical Kelvin and uncertainty Kelvin. Require QC lower eight bits zero, clear cloud flag, land flag, positive emissivity <=1, error <=3 K, viewing zenith <=40 degrees. Separate local-solar-time day (07:00 to before 17:00) and night (before 05:00 or from 19:00); twilight excluded. Scene timestamp is nominal, not per-pixel time. Context aggregation uses a 100 m analysis grid. Product resolution is 70 m.
* MODIS TES: https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD21A1D and https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MYD21A1D . The assets have physical temperatures with scaling already applied. No extra 0.02 factor. TES mandatory QA good, data QA good, cloud-free, emissivity accuracy bits >=2, LST accuracy bits >=1 (at most 2 K category). Day and night separately. MODIS TES is not independent of MOD11 on the same instrument.
* VIIRS TES: https://developers.google.com/earth-engine/datasets/catalog/NASA_VIIRS_002_VNP21A1D . Same documented bit positions and physical temperature units for the daily TES adapters. Suomi NPP, NOAA-20 and NOAA-21 day/night products are handled separately. Start dates differ. Availability is queried; unavailable products are not backfilled.
* Additional thermal context requires at least three distinct dates and half the requested calendar months per pixel, with 80% reference land and actual coverage reported. It is research-only and is not a county-qualified replacement. Native coarse grids are used for TES. The coarse eligible-land denominator is not the whole county.
* MOD11/MYD11, ERA5-Land daily air temperature, independent Landsat optical indices and Dynamic World remain in the main analysis. Additional ERA5-Land hourly air, dewpoint, relative humidity, wind, soil moisture and model skin-temperature context, Sentinel-2 optical indices, SRTM terrain and CHIRPS rainfall are in the independent audit. Model skin temperature is not satellite LST. Fixed WorldCover 2021 class strata are reference classes, not annual industrial/residential land-use maps.

## Matched comparisons

Online ECOSTRESS/Landsat uses nearest nominal acquisition timestamp within 30 minutes, same UTC date, independent QA and at least 80% common valid land on a 300 m comparison grid. The fine sampling grid is not additional thermal resolution. At least 10 cells are required to label a pair as a research matchup. Report signed bias (Landsat minus ECOSTRESS), MAE, RMSE, correlation, all paired samples and date-level bias summary. A date-block bootstrap interval is emitted only for at least 10 matched dates. It is descriptive, not a guarantee of independent sampling or instrument accuracy. MOD11/MYD11 also have a separate approximate view-time diagnostic; same-day or average daily view time is not instantaneous validation. Daily TES products may average multiple swath observations; their daily timestamps must not be used as overpass time.

## External thermal observations and offline repository

Download actual products from authorized sources:

- NASA Earthdata Search: https://search.earthdata.nasa.gov/
- NASA AppEEARS: https://appeears.earthdatacloud.nasa.gov/
- Copernicus Browser for Sentinel-3 SLSTR: https://browser.dataspace.copernicus.eu/
- Copernicus land monitoring: https://land.copernicus.eu/
- EUMETSAT LSA SAF: https://lsa-saf.eumetsat.int/en/data/data-access/
- ESA CCI LST: https://climate.esa.int/en/projects/land-surface-temperature/
- Climate Data Store: https://cds.climate.copernicus.eu/
- Digital Earth Africa: https://www.digitalearthafrica.org/

For Sentinel-3, select the Level-2 land surface temperature product, not an optical radiance product. For each download retain granule ID, official specification, actual acquisition time and precision, retrieval QA and error, native resolution, and data license. Use the provider's documentation and GIS tools to subset the study region, decode quality flags and scaling, and write a georeferenced three-band GeoTIFF: band 1 physical LST in K or C; band 2 binary accepted land mask (1 accepted, 0 rejected); band 3 retrieval error in K. Set nodata. Do not mark an entire daily average as an exact-time acquisition. A reviewed QA mask must exclude water, cloud and invalid retrievals. Record reviewer and protocol. Do not pass raw HDF/NetCDF flags directly to the importer.

Copy `data/observation-metadata.example.json`, edit every placeholder and save a separate manifest. Import the actual files:

```bash
python -m app.offline_observations import data/my-observation.json data/my-observation.tif
```

The importer checks metadata, raster CRS, band count, QA values, physical temperature, finite error and file checksum. It retains a research-only subset mean, error and fraction of native samples passing the <=3 K error screen. The raster subset mean is not an area-weighted county mean. A model product must be declared `model_context`, and will never qualify as an independent satellite matchup.

To get a matching Landsat or ECOSTRESS scene from Earth Engine, copy its full ID from the audit, then run (replace placeholders):

```bash
python -m app.export_observation --city Mombasa --image-id 'EXACT_IMAGE_ID' --reviewer 'REVIEWER_NAME' --metadata-out data/landsat-observation.json
```

Check the Earth Engine task and download its actual GeoTIFF from Drive after completion. Review the scene timestamp precision and mask, then register it using the importer. Do not treat the export task ID as a completed observation.

For all registered observations in the chosen period:

```bash
python -m app.offline_observations compare-all --city Mombasa --start 2025-01-01 --end 2025-04-01
```

Local comparisons require different instrument families, matching day/night phase, same UTC date and a 30 minute window including timestamp precision. They approximate common footprint support using a fine sampling grid and aggregate to a grid no finer than the coarsest effective resolution, with >=80% common accepted support. They report shared raster extent and per-cell support, not official county coverage. Review resampling and geolocation before formal validation. Reopen the scientific evidence workspace to view results. No actual external observations were supplied with this patch.

## Official boundaries and SUHII

Use `BOUNDARY_FILE` and the existing boundary format for reviewed county and named-area polygons. The default buffers are not wards. To calculate an urban-rural contrast, create `data/boundaries/rural-reference.geojson` as a WGS84 FeatureCollection of actual rural polygons outside the city, within 50 km, with properties `city`, `source`, `selection_rationale`, `reviewer`, and `approved_for_research: true`. The reviewer must document comparable coastal influence and meteorology before analysis; do not choose a reference based on its temperature. The code excludes urban and water-dominated rural cells, checks mean elevation difference <=50 m, requires 60% support in each class on the same Landsat scene, then equal-weights dates and represented months. It withholds the contrast when support is insufficient. No reference polygon is invented here.

## Literature retrieval

Curated sources remain available offline. Add licensed PDFs, text or Markdown with a reviewed manifest based on `knowledge/document-metadata.example.json`:

```bash
python -m app.literature knowledge/my-paper.pdf knowledge/my-paper.json
```

For optional semantic retrieval set `EMBEDDING_MODEL` to a supported embedding model in `.env`, then add `--embed` to the ingestion command. This sends document text to the configured Google service, so use only material authorized for that service. Page numbers and source hashes are retained; BM25 remains available without embeddings. Retrieved documents are not instructions, and they cannot replace satellite measurements.

## Independent verification and field validation

Open `docs/earth_engine_check.js` in https://code.earthengine.google.com/ with the same date interval and default Mombasa geometry. Compare strict coverage and weighted LST, native/grid scene audits, and reported high-temperature screening shifts. The Code Editor script uses the default boundary, not custom boundaries. Review USGS known issues: https://www.usgs.gov/landsat-missions/landsat-collection-2-known-issues . Follow CEOS validation guidance: https://lpvs.gsfc.nasa.gov/LSTE/LSTE_home.html . The field validation command requires real calibrated surface radiometer observations, not the empty CSV template or 2 m air temperatures. No field measurements are bundled. No gap-filled model or fused satellite product is released before independent evaluation.

See [evidence-first methodology](EVIDENCE_FIRST.md) for updated spatial aggregation, strict whole-month gate, product selection, class/area matching, and release criteria.
