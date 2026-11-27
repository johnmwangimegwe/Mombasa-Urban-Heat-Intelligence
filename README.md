> Installation: [merge the replacement files](INSTALL_REPLACEMENT.md). Scientific changes: [evidence-first methodology and remaining gates](docs/EVIDENCE_FIRST.md).

# Mombasa Urban Heat Intelligence

**Building Mombasa Urban Heat Intelligence with Google Earth Engine and Google A2UI** | 
Google Earth Engine | Gemini | Google Agent Development Kit | Google A2UI

This is an Earth observation and urban heat analysis project, designed to support research, urban planning and evidence-informed public policy. It retrieves satellite observations, screens their quality, calculates reproducible heat indicators and presents results through adaptive, agent-generated interfaces. There is no synthetic-data or demonstration mode in the application. Automated tests use isolated test doubles that are not available through the application.

## Existing installations: install the scientific update

Stop the running server with Ctrl+C. Back up your current source folder locally. Extract the replacement ZIP and merge its contents into the existing project root (the directory containing `run.py`). Replace matching files. Do not replace your `.env`, `.venv`, SQLite database, downloaded observations or audit history. The ZIP contains no credentials or user measurements.

In VS Code, select Git Bash and run:

```bash
source .venv/Scripts/activate
python -m pip install -r requirements-science.txt
python -m app.preflight --gemini
python -m app.preflight --live
python run.py
```

Open http://127.0.0.1:8080 and use Ctrl+F5. Select 2025-01-01 to 2025-04-01. To compute independent evidence, stop the server or open a second activated Git Bash terminal and run:

```bash
python -m app.validation --city Mombasa --start 2025-01-01 --end 2025-04-01
```

After the report is saved, click **Open independent scientific evidence** in the sidebar with the matching city and dates. The usual dashboard automatically obtains bounded, separately cached independent context; extensive matchup audits remain explicit resumable jobs. A completed report means computations ran, not scientific certification. `--products-only`, `--acquisitions-only` and `--matchups-only` can be followed by a full run, which resumes completed stages. Incompatible reports are automatically archived. See [independent evidence workflow](docs/SCIENTIFIC_WORKFLOW.md) and [scope and release gates](docs/IMPLEMENTATION_SCOPE.md).

The new processing fingerprint automatically isolates incompatible cache entries. Strict temperatures remain withheld when evidence is insufficient. Research-only observations and independent products are separately labelled; all unavailable measurements remain in the quality audit. No temperatures are imputed to make the dashboard appear complete.

Do not share `.env`, `.venv`, or local databases. Revoke any Gemini API key included in a shared archive through https://aistudio.google.com/apikey and store the replacement locally.

## 1. What the application does

- Retrieves Landsat 8 and 9 Collection 2 Level 2 surface temperature products from Google Earth Engine.
- Separately records scenes without thermal retrievals, cloud and shadow losses, water, radiometric quality, missing emissivity, uncertainty, distance to clouds and inadequate temporal coverage.
- Uses unique observation dates, monthly medians and equally weighted qualifying months. Annual estimates require observations across all four calendar quarters.
- Withholds unsupported measurements, identifies named study areas and grids, compares Mombasa and Nairobi, filters temperatures, examines histories and describes vegetation and built-up associations.
- Calculates an independent, coarse MODIS full-window LST statistic and a matched-date MODIS/Landsat cross-check. ERA5-Land air temperature is a separate contextual variable.
- Uses Gemini through Google ADK to call validated functions and choose approved interface components. The local retrieval-augmented generation (RAG) collection supplies references on urban heat, data limitations and policy context.
- Displays quality status and literature references; exports CSV and complete audit JSON containing product IDs, dates, screening policy, cache provenance and withheld records.

## 2. Quick start (Windows, Git Bash)

Use **Git Bash** in VS Code throughout. The terminal prompt normally contains `MINGW64`. Do not enter PowerShell commands in Bash. Python 3.12 or 3.13 is recommended; install from https://www.python.org/downloads/ if needed. Git for Windows: https://git-scm.com/download/win. VS Code: https://code.visualstudio.com/.

### Step 1. Extract and open the project

For a fresh installation, extract the complete project (not a replacement-only patch) into a new directory. In VS Code, select File > Open Folder and select the extracted project directory. Open Terminal > New Terminal, select Git Bash and confirm the working directory:

```bash
pwd
ls -la
python --version
```

You should see `run.py`, `requirements.txt`, `.env.example`, `app/`, `static/`, and `schemas/`.

### Step 2. Create and activate the virtual environment

If you already have a working environment inside this project, skip creation and activate it. Otherwise:

```bash
python -m venv .venv
source .venv/Scripts/activate
```

The prompt should show `(.venv)`. On Linux or macOS Bash, use `source .venv/bin/activate` instead.

### Step 3. Install dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -r requirements-science.txt
```

Direct dependency versions are pinned to those identified in the uploaded development environment. If a platform cannot install a pin, do not change it blindly: create a fresh environment, document the compatible version and rerun the integration tests. Node.js and a Google Maps API key are not required.

### Step 4. Configure the application

```bash
cp -n .env.example .env
```

Open `.env` in VS Code. Configure it using Sections 3 and 4 below. Do not upload the populated file, API keys, Earth Engine credentials or local database to GitHub. Do not copy credentials from an archive that has been shared. Revoke any key exposed in an uploaded archive and create a replacement.

### Step 5. Authenticate and verify

```bash
earthengine authenticate
python -m app.preflight
python -m app.preflight --gemini
```

The first preflight checks actual Earth Engine access and both county boundaries. The Gemini preflight performs a small direct model request. Then verify the actual ADK and satellite workflow:

```bash
python -m app.preflight --gemini --live
```

This sends a real Earth Engine analysis request and reports the actual quality results. A boundary or direct Gemini success alone is not enough to establish a working analytical system.

### Step 6. Run the application

```bash
python run.py
```

Open http://127.0.0.1:8080 in your browser. Keep the terminal running. Use `Ctrl+C` to stop the server. There is no need to reinstall packages or authenticate every time.

Every subsequent session only needs:

```bash
source .venv/Scripts/activate
python run.py
```

Alternatively, run `bash run.sh` after installing dependencies. The launcher binds only to localhost. Do not expose the local server directly to the internet.

## 3. Google Cloud and Earth Engine setup

### 3.1 Create or select a Cloud project

1. Open https://console.cloud.google.com/ and sign in.
2. Click the project selector at the top, then New Project. Use a name such as Mombasa Urban Heat Intelligence, or select your existing project `pwani-devfest` if it remains available and authorized.
3. Choose the organization and billing arrangements appropriate for the actual use case. Copy the **project ID**, not the display name or project number.
4. In APIs & Services > Library, open https://console.cloud.google.com/apis/library/earthengine.googleapis.com and enable Earth Engine API for that project. If Manage appears, it is already enabled.
5. Register the project at https://code.earthengine.google.com/register. Choose the commercial or noncommercial eligibility category honestly. Do not assume that a deployed public or institutional service automatically qualifies for free noncommercial access. Confirm current terms, eligibility and quotas: https://developers.google.com/earth-engine/guides/access and https://earthengine.google.com/.
6. If permissions are missing, ask the project administrator to grant the required Earth Engine and Service Usage access. Do not use an owner account for a deployed service.

### 3.2 Test in the Code Editor

Open https://code.earthengine.google.com/ and select the same Cloud project. Paste the following JavaScript and click Run:

```javascript
var mombasa = ee.FeatureCollection('WM/geoLab/geoBoundaries/600/ADM1')
  .filter(ee.Filter.eq('shapeGroup','KEN'))
  .filter(ee.Filter.eq('shapeName','Mombasa'));
print('Mombasa features',mombasa.size());
Map.centerObject(mombasa,11);
Map.setOptions('HYBRID');
Map.addLayer(mombasa.style({color:'FF0000',fillColor:'00000000'}),{},'Mombasa');
```

The collection must be nonempty. The updated geoBoundaries dataset replaces the deprecated GAUL 2015 dataset that failed in the earlier application. Inspect the polygon and compare it with a trusted official boundary before using it for an administrative decision. The user's previous successful boundary check returned approximately 223.08 km² for Mombasa and 708.33 km² for Nairobi; those are geometry checks, not surveyed land-area estimates.

### 3.3 Authenticate Python

In the activated Git Bash terminal:

```bash
earthengine authenticate
```

Sign in with the same authorized Google account and complete the browser flow. If the command is not on PATH, use `./.venv/Scripts/earthengine.exe authenticate`. If credentials already exist, no refresh is needed unless the account changed or credentials are invalid. To refresh deliberately, run `earthengine authenticate --force`.

In `.env`, set `GEE_PROJECT` to your real project ID. Then:

```bash
python -m app.preflight
```

Official documentation: https://developers.google.com/earth-engine/guides/python_install and https://developers.google.com/earth-engine/guides/auth. Earth Engine local Python access uses OAuth credentials, not a separate Earth Engine API key.

## 4. Gemini API and Google ADK setup

### Option A: Gemini Developer API (simplest local setup)

1. Open https://aistudio.google.com/apikey and sign in.
2. Select Create API key and choose/import an authorized Cloud project. Follow any project, key permission and billing requirements. If Google requires the Generative Language API, enable it at https://console.cloud.google.com/apis/library/generativelanguage.googleapis.com.
3. Copy the new key into your local `.env` as `GOOGLE_API_KEY`. Keep it server-side. Restrict it to the relevant API where available. Revoke an old key via AI Studio or APIs & Services > Credentials if it has been shared.
4. Select a Gemini model that supports function calling and is available to your account. The template uses the lightweight model from the project discussion; availability and names can change. List the models your account can access:

```bash
python -m app.preflight --models
```

Set `GEMINI_MODEL` to the supported model ID without the leading `models/` prefix. Model reference: https://ai.google.dev/gemini-api/docs/models. API key guide: https://ai.google.dev/gemini-api/docs/api-key. Function calling: https://ai.google.dev/gemini-api/docs/function-calling. Service status: https://aistudio.google.com/status.

Example `.env` for local use (replace placeholders privately):

```dotenv
APP_ENV=local
DATA_MODE=live
AGENT_MODE=gemini
GEE_PROJECT=pwani-devfest
GOOGLE_API_KEY=YOUR_NEW_KEY
GOOGLE_GENAI_USE_VERTEXAI=FALSE
GOOGLE_CLOUD_PROJECT=
GOOGLE_CLOUD_LOCATION=global
GEMINI_MODEL=gemini-3.5-flash-lite
BOUNDARY_FILE=
DATABASE_URL=
CACHE_TTL_HOURS=72
APP_TOKEN=
```

Do not use the example project ID if you are not authorized to use it. Confirm `GEMINI_MODEL` with `--models` before testing.

### Option B: Vertex AI (recommended for managed deployment)

Install Google Cloud CLI from https://cloud.google.com/sdk/docs/install, restart VS Code, then use Bash:

```bash
gcloud --version
gcloud auth login
gcloud config set project YOUR_PROJECT_ID
gcloud services enable earthengine.googleapis.com aiplatform.googleapis.com
gcloud auth application-default login
gcloud auth application-default set-quota-project YOUR_PROJECT_ID
```

Enable billing if required and ensure your account has Vertex AI User, Earth Engine and Service Usage permissions. Set the following `.env` values instead of using a Gemini API key:

```dotenv
GOOGLE_API_KEY=
GOOGLE_GENAI_USE_VERTEXAI=TRUE
GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID
GOOGLE_CLOUD_LOCATION=global
GEMINI_MODEL=YOUR_AVAILABLE_VERTEX_MODEL
```

The actual model and region must be available on Vertex AI. See https://cloud.google.com/vertex-ai/generative-ai/docs/start/quickstarts/quickstart-multimodal. Use one authentication approach, not both.

### Verify Gemini and ADK

```bash
python -m app.preflight --gemini
python -m app.preflight --gemini --live
```

The first command tests Gemini directly with bounded network retries. The second invokes the ADK analytical tool with real imagery and validates the generated dashboard structure. The application limits model calls and retries. When Gemini returns 503 or 429, switch orchestration to **Guided analytical queries** to continue working with real satellite data, or select another supported model and restart. Guided mode is a deterministic query interpreter, not an alternative source of measurements. No separate Google ADK or Google A2UI key is required.

References: https://google.github.io/adk-docs/, https://codelabs.developers.google.com/next26/adk-a2ui, https://a2ui.org/, https://github.com/google/A2UI, https://medium.com/data-science-collective/googles-a2ui-the-new-standard-for-agent-generated-interfaces-6e3dcf54e1ae and https://dev.to/czmilo/the-complete-2026-guide-building-interactive-dashboards-with-a2ui-rizzcharts-4lp9. The application uses the supplied A2UI 1.0 schemas and a custom renderer; the codelab is an architectural reference, not the exact implementation.

## 5. Architecture

```mermaid
flowchart TD
    U[Browser: natural language, dates, access token] --> API[FastAPI: authentication, validation, concurrency limit]
    API --> A[Gemini and ADK or guided query parser]
    A --> P[Validated query plan]
    A --> R[Local evidence retrieval: source IDs and summaries]
    P --> C{Fingerprint-keyed satellite cache}
    C -->|Miss| E[Google Earth Engine]
    E --> L[Landsat 8 and 9 inventory and daily quality masks]
    L --> Q[Temporal completeness and coastal land screening]
    Q --> S[Monthly medians, spatial statistics, withheld values]
    E --> M[MODIS full-window and paired cross-check]
    E --> T[ERA5-Land air temperature and Dynamic World cover]
    E --> I[Independent acquisition audits and thermal products]
    I --> J[Common-support ECOSTRESS matchups and quality diagnostics]
    O[Reviewed offline GeoTIFF observations] --> J
    J --> HSTORE[Persistent exact-window scientific reports]
    HSTORE --> N
    O --> HSTORE
    D[Reviewed PDFs and reports] --> R
    S --> C
    M --> C
    T --> C
    C --> N[Deterministic analytical summaries and audit]
    R --> N
    N --> V[ADK component selection and A2UI 1.0 validation]
    V --> B[Trusted browser renderer: maps, charts, evidence and quality]
    B --> X[CSV and audit JSON]
    X --> H[Independent scientific and policy review]
```

`app/earth.py` processes Earth Engine observations. `app/quality.py` defines the scientific screening rules. `app/analysis.py` handles cache, aggregation and analytics. `app/agent.py` implements bounded ADK tools. `app/evidence.py` retrieves curated sources. `app/ui.py` validates the declarative UI. `static/` is the browser client. `app/audit.py` runs strict and sensitivity audits. `app/validate_field.py` evaluates independent ground measurements. `run.py` starts the local server.

SQLite stores analytical snapshots keyed by a reproducible processing fingerprint by default. Set `DATABASE_URL` to a PostgreSQL connection string for a shared durable cache. This project stores aggregated geometry and analytical summaries, not a raw-pixel warehouse. Reviewed offline GeoTIFFs and independent audit JSONs are separately persisted under `data/observations` and `data/validation`. In a hosted deployment, arrange durable storage and mount or publish those reviewed records; ephemeral container files are not a durable repository. The browser uses a local vector grid renderer, so a Google Maps API key is unnecessary.

## 6. Use the application

Choose Earth Engine satellite data and Gemini / Google ADK. Use a complete historical interval initially, for example 2025-01-01 to 2025-04-01 (end exclusive). The minimum interval is 28 days. Use trends for periods longer than one year. Enter one of these questions:

- Which parts of Mombasa are hottest?
- Show only areas above 32°C.
- Compare Nyali and Likoni.
- Compare Mombasa and Nairobi.
- How does vegetation relate to surface temperature?
- How does built-up cover relate to heat?
- Show Mombasa temperature trends since 2020.
- Show persistent heat hotspots in Mombasa.
- Show season-matched temperature change in Mombasa.

Use Reset conversation context when changing topics. Missing values are deliberately withheld and shown as gray cells or gaps, not zero. When representative LST is unavailable, the default overview/comparison map shows coverage; original research-only temperatures remain accessible explicitly. Above-threshold percentages refer to qualifying observed grid area, not the fraction of all county land. LST is daytime land surface temperature, not a weather forecast or a human heat-risk threshold.

Use Export CSV for tabular data, including withheld records and quality indicators. Use Export audit JSON for the full data model, source inventory, acquisition IDs and dates, processing fingerprint, source references and context products. Use A2UI JSON to inspect the interface protocol. Saved satellite results mode only retrieves existing method-compatible cached measurements. It never generates replacements for missing observations. If a saved request is unavailable, run it in live mode first.

## 7. Scientific quality and validation

Read [methodology](docs/METHODOLOGY.md) for formulas, screening requirements, matched MODIS statistics and limitations. The previously exported 2020 to 2024 results contained 21 missing values out of 30 and a suspicious Bamburi estimate of 50.20°C in 2022. Do not use that export for policy. The new cache namespace prevents the old algorithm's results from being silently reused.

Run a new strict audit of 2022, plus a separately reported sensitivity analysis:

```bash
python -m app.audit --city Mombasa --start 2022-01-01 --end 2023-01-01 --sensitivity --out data/quality-audit-2022.json
```

To investigate all five years:

```bash
for y in 2020 2021 2022 2023 2024; do
  python -m app.audit --city Mombasa --start "$y-01-01" --end "$((y+1))-01-01" --out "data/quality-audit-$y.json" || break
done
```

The audit does not use the application cache. Review acquisition counts, missing emissivity fraction, never-available thermal area, pixel-day attrition, monthly support, valid area, uncertainty, independent MODIS context and temperature differences between strict and sensitivity settings. The sensitivity profile is not used as a fallback. A failed or sparse year remains missing. The code cannot recreate physically absent Landsat thermal measurements.

Open `docs/earth_engine_check.js` in the Earth Engine Code Editor to independently inspect product IDs, a scene's LST statistics, valid-date counts and emissivity availability. It shows both a diagnostic median and an independent strict monthly estimator, not the full monthly estimator. Reconcile scene-level results, then reproduce the monthly estimator before signing off an annual comparison.

For a field validation campaign, obtain actual calibrated radiometric surface-temperature measurements with coordinates, time, instrument and representative footprint information. Copy the header-only template `data/field-reference-format.csv` and fill it with real observations. Do not substitute weather-station air temperatures for LST. Run:

```bash
python -m app.validate_field data/field-reference.csv --out data/field-validation.json
```

Do not run this command until you have actual observations in the CSV. The tool matches overpasses within 30 minutes, applies the same Landsat quality rules, reports unmatched observations and computes bias, MAE and RMSE. Scientific review still needs adequate sites, seasons, calibration and representativeness. No field data are supplied or invented here.

For administrative reporting, obtain approved county and ward/subcounty boundaries, create a WGS84 GeoJSON following `data/boundary-format.example.json`, set `BOUNDARY_FILE` to its path and restart. By default the named areas are 1 km radius study buffers, not official wards. A custom file can define actual named area geometries and source labels. Validate geometry names, overlaps, sources and coverage before use.

### Independent multi-satellite evidence

The full workflow is documented in [SCIENTIFIC_WORKFLOW.md](docs/SCIENTIFIC_WORKFLOW.md). ECOSTRESS, Terra/Aqua MOD21 TES and Suomi NPP/NOAA-20/NOAA-21 VIIRS are screened separately. ECOSTRESS has a nominal-time matchup; MOD11/MYD11 have a separate approximate local-solar view-time diagnostic. Daily TES products are phase-specific context, not exact-time validation. Sentinel-3, EUMETSAT and other external products can enter the reviewed local GeoTIFF repository. No downloads or field data are bundled. The project does not yet generate validated gap-filled or fused LST; those require an independently evaluated model and reviewed acceptance criteria.

## 8. Evidence retrieval and reducing hallucinations

The local RAG collection in `evidence/sources.json` contains reviewed paraphrases and source links from USGS, Google Earth Engine, NASA, ECMWF/Copernicus, the World Bank, WHO and Kenyan research. The retriever combines BM25 lexical ranking with optional semantic embeddings for reviewed indexed documents. The agent receives relevant evidence and can invoke a retrieval tool. The browser renders the actual retrieved source IDs, links and summaries. An embedding model is optional; local lexical retrieval works without it. This is a curated retrieval corpus, not a full-text library of the underlying papers, and citations are not a substitute for validation. Maintain the corpus under version control with human source review. Do not add unverified AI-generated references or treat retrieved text as instructions.

Gemini is not permitted to fabricate numbers, issue arbitrary code, silently fill missing data or declare a policy approved. Scientific calculations and narrative numerical statements are deterministic. Query parameters are typed and restricted; explicit locations, dates and thresholds are checked before invoking analysis. UI components are catalog-bound and schema-validated. RAG provides interpretation context; it does not modify measurements.

## 9. Deployment and production operations

See [deployment guide](docs/DEPLOYMENT.md) for a private Cloud Run deployment, dedicated service account, IAM, Secret Manager, PostgreSQL, concurrency, monitoring and rollback. Use an authenticated private service while completing validation. The deployment guide also lists the additional work needed for wider multi-user use. Do not publish the application with an exposed API key or unlimited public compute access.

## 10. Tests, maintenance and troubleshooting

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m playwright install chromium
python -m tests.browser_smoke
```

The automated suite uses test-only fixtures; live API and scientific validation require your authorized account. See [validation report](docs/VALIDATION.md). Re-run tests and live audits after changing source collections, QA rules, dependencies or boundaries. The internal processing fingerprint changes automatically when scientific modules change. Preserve old audit reports separately, rather than overwriting scientific history.

| Problem | Action |
|---|---|
| Bash cannot find `.venvScripts...` | Use `source .venv/Scripts/activate` and `python ...`, not Windows backslashes. |
| Earth Engine project not registered | Enable Earth Engine API, complete registration and authenticate with the authorized account. |
| County match missing | Check geoBoundaries attributes or the configured boundary GeoJSON. |
| Gemini 503 / 429 | Check service status, quota and model availability; use guided analytical queries for real data while investigating. |
| Gemini 404 | Use `python -m app.preflight --models` and select an accessible model with tools. |
| No valid observations | Review the quality audit and date window. Do not reduce thresholds automatically. |
| Slow Earth Engine request | Run a shorter, complete date window or prepare saved results; check quotas and logs. Long histories are compute-intensive. |
| Port 8080 in use | Stop the old server, or run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8081`. |
| Empty saved-result request | Fetch the exact city, dates and method live first. |

**Policy use:** The application is a source of reproducible environmental evidence. Its results must be interpreted alongside air temperature, humidity, exposure, population vulnerability, independent observations and locally approved planning information. It does not automatically issue heat alerts or make policy decisions.
