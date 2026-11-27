# Controlled deployment on Google Cloud

Start locally, verify live data and complete the scientific checklist before wider access. The bundled Dockerfile is for a non-root Cloud Run container. Keep the service private. This guide is a deployment procedure, not evidence of a deployed service.

## 1. Project and IAM

Install Google Cloud CLI, authenticate and set your project. Use Git Bash. Enable required APIs and billing according to actual eligibility and service terms.

```bash
export PROJECT_ID=YOUR_PROJECT_ID
export REGION=africa-south1
export SA=heat-runtime
export SA_EMAIL="$SA@$PROJECT_ID.iam.gserviceaccount.com"
gcloud config set project "$PROJECT_ID"
gcloud services enable earthengine.googleapis.com aiplatform.googleapis.com run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com sqladmin.googleapis.com
gcloud iam service-accounts create "$SA" --display-name="Heat intelligence runtime"
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA_EMAIL" --role="roles/serviceusage.serviceUsageConsumer"
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA_EMAIL" --role="roles/earthengine.viewer"
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA_EMAIL" --role="roles/aiplatform.user"
```

Confirm that your project is registered for Earth Engine. Check current region availability and organization IAM rules; change `REGION` if any required service is unavailable there. See https://developers.google.com/earth-engine/guides/service_account, https://cloud.google.com/run/docs/configuring/services/service-identity and https://cloud.google.com/iam/docs/understanding-roles. Use attached service identity, not a downloaded service-account private key. The deployer needs appropriate Cloud Run, build and service-account user permissions, distinct from the runtime identity.

## 2. Persistent database

Local SQLite is appropriate for local development, not durable Cloud Run storage. Provision Cloud SQL PostgreSQL from https://console.cloud.google.com/sql/instances. Select a supported PostgreSQL version and region, set backups and private networking or use the managed Cloud SQL connection, create an application database and dedicated restricted application user. Give the runtime service account Cloud SQL Client:

```bash
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$SA_EMAIL" --role="roles/cloudsql.client"
```

Set `INSTANCE_CONNECTION_NAME` to the Cloud SQL instance connection name (project:region:instance). Store a psycopg DSN as a Secret Manager secret, for example `dbname=heat user=heat_app password=YOUR_PASSWORD host=/cloudsql/PROJECT:REGION:INSTANCE`. The password must be escaped as a libpq connection string if it contains special characters. Do not put the actual password in command history. Use the console or a protected temporary file to create `heat-database-url` in Secret Manager. Cloud SQL connection guide: https://cloud.google.com/sql/docs/postgres/connect-run.

## 3. Secrets and deployment

Create a strong application access token locally with `python -c "import secrets; print(secrets.token_urlsafe(40))"`. Store it privately in Secret Manager as `heat-app-token`. If using the Gemini Developer API instead of Vertex AI, also store its key as `heat-gemini-key` and use the secret mapping `GOOGLE_API_KEY=heat-gemini-key:latest` with `GOOGLE_GENAI_USE_VERTEXAI=FALSE`.

```bash
for SECRET in heat-app-token heat-database-url; do
  gcloud secrets add-iam-policy-binding "$SECRET" --member="serviceAccount:$SA_EMAIL" --role="roles/secretmanager.secretAccessor"
done
```

Set `MODEL` to a verified Vertex AI model that supports function calls and the chosen location. Replace placeholders. Deployment uses authenticated Cloud Run IAM, an application token, single-instance limit, and at most two concurrent application analyses. Choose a timeout appropriate for the workload and actual quotas.

```bash
export MODEL=YOUR_AVAILABLE_VERTEX_MODEL
export INSTANCE_CONNECTION_NAME=YOUR_PROJECT:YOUR_REGION:YOUR_INSTANCE
gcloud run deploy mombasa-heat-intelligence \
  --source . --region "$REGION" --service-account "$SA_EMAIL" \
  --no-allow-unauthenticated --port 8080 --memory 2Gi --cpu 2 \
  --concurrency 2 --max-instances 1 --timeout 1800 \
  --add-cloudsql-instances "$INSTANCE_CONNECTION_NAME" \
  --set-env-vars "APP_ENV=production,DATA_MODE=live,AGENT_MODE=gemini,GEE_PROJECT=$PROJECT_ID,GOOGLE_GENAI_USE_VERTEXAI=TRUE,GOOGLE_CLOUD_PROJECT=$PROJECT_ID,GOOGLE_CLOUD_LOCATION=global,GEMINI_MODEL=$MODEL" \
  --set-secrets "APP_TOKEN=heat-app-token:latest,DATABASE_URL=heat-database-url:latest"
```

Check billing and IAM before deploying. The Cloud Run build context deliberately excludes credentials, local databases, and test fixtures. The Dockerfile copies only runtime files. For verified boundaries, build a reviewed custom GeoJSON into the image or mount it securely and set `BOUNDARY_FILE`; never deploy an unverified geometry file by mistake.

Grant approved users Cloud Run Invoker, then use an authenticated local proxy for browser testing:

```bash
gcloud run services proxy mombasa-heat-intelligence --region "$REGION" --port 8080
```

Open localhost:8080 and enter the app token under Access settings. See https://cloud.google.com/run/docs/authenticating/developers, https://cloud.google.com/run/docs/configuring/services/secrets and https://cloud.google.com/secret-manager/docs. Do not make the service public just to avoid authentication.

## 4. Operations before broad rollout

Set Cloud Monitoring budget/usage alerts, Earth Engine quotas, Gemini cost limits, database backup retention, secret rotation and error alerts. Review access logs without exposing credentials, prompt content or sensitive reference measurements. Run real endpoint, load, quota, timeout and restoration tests. The current implementation uses synchronous bounded analyses with in-process concurrency limiting; a large deployment needs a durable asynchronous job queue, distributed rate limits, per-user quotas, identity-aware authentication and tested horizontal scaling. Long historical requests may exceed interactive Earth Engine computation limits; precompute approved seasonal snapshots or use batch exports before broad rollout. This build does not claim a deployed high-availability service. Preserve reviewed audit snapshots and report IDs outside the cache. Roll back to a known image revision if validation or monitoring detects a regression. Use versioned cache keys after numerical changes. See `POLICY_RELEASE.md`.
