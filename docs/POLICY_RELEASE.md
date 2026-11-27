# Policy release checklist

The application supports evidence-informed planning, not automatic policy adoption. This release is a controlled software baseline. The following checks require local data and named human reviewers. Do not describe the results as validated policy evidence until these checks have been completed and recorded.

| Gate | Required evidence | Status on delivery |
|---|---|---|
| Cloud integration | Authenticated Landsat, MODIS, ERA5-Land and Gemini/ADK requests; real output audit JSON | Pending |
| Geographic authority | Approved county, ward and subcounty geometries, source dates and overlap checks | Pending |
| Scientific audit | Strict 2020 to 2024 reruns, scene inventory, mask attrition, missingness and monthly coverage | Pending |
| Independent reproduction | Code Editor or independent GIS reproduction of selected scenes and full monthly estimator | Pending |
| Sensor agreement | Matched Terra coarse-grid comparison and investigation of large differences | Pending |
| Field validation | Calibrated surface radiometer matchups across representative places and seasons; agreed error tolerance and evaluation report | Pending |
| Temporal comparability | Season, observation availability, exact common spatial support and sensitivity checks for change/trend decisions | Pending |
| Exposure evidence | Meteorology, humidity, population, vulnerability and health indicators where relevant | Pending |
| Governance | Scientific, planning and public health reviewers approve intended use, uncertainty language and decision constraints | Pending |
| Operations | IAM, secret rotation, durable database, quota/budget alarms, load and failure testing, backup and restore, incident response | Pending |

Suggested report structure: release date, code/method version, geographic source, analysis period, snapshot IDs, qualification rates, area exclusions, independent matchups, errors, sensitivity, known bias, recommended limited use and reviewer sign-off. A missing result is a request for better evidence, not an instruction to relax QA. Do not use a neighbourhood surface-temperature threshold as a heat-health warning without a separate public health framework. Use the audit outputs to prioritize further investigation rather than automatically allocate services or impose planning restrictions.
