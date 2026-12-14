# Web version: hosting costs (Google Cloud Run)

Decided 14 Dec 2026. Review before **14 March 2027**, when the Google Cloud free trial ($300 credit) ends.
A reminder is scheduled for 1 March 2027.

## Setup that drives the cost

From `packaging/web/service.yaml`:

- 2 vCPU, 2 GiB memory, CPU kept on while the instance runs (instance-based billing).
  Request-based billing made a first analysis take about 30 minutes, so it is off on purpose.
- At most 1 instance (`maxScale: 1`), none when idle (`minScale: 0`): this caps the bill.
- Shared data (SEC downloads, finished analyses) in a Cloud Storage bucket; the app image in
  Artifact Registry, keeping the 2 newest images.
- A $5/month budget alert e-mails at 50%, 90% and 100% (alerts only; it does not stop the app).

## Prices used (checked 14 Dec 2026)

| Item | Price | Free each month | Source |
|---|---|---|---|
| Cloud Run CPU (instance-based) | $0.000018 / vCPU-second | 240,000 vCPU-seconds | [Cloud Run pricing](https://cloud.google.com/run/pricing) |
| Cloud Run memory (instance-based) | $0.000002 / GiB-second | 450,000 GiB-seconds | same |
| Artifact Registry storage | $0.10 / GB-month | 0.5 GB | [Artifact Registry pricing](https://cloud.google.com/artifact-registry/pricing) |
| Cloud Storage (Standard) | about $0.020 / GB-month | 5 GB-months | [Cloud Storage pricing](https://cloud.google.com/storage/pricing) |

For this service: about **$0.14 per instance-hour**, and the free allowance covers about
**33 instance-hours** a month. An instance stays up for a while (about 15 minutes) after the last visit.

## Estimates

| Traffic | Instance up | Monthly |
|---|---|---|
| Quiet (a few visits a day) | ~30 h | ~$0.25 (images only) |
| Steady | ~4 h/day | ~$12 |
| Busy | ~12 h/day | ~$47 |
| Always on (ceiling, 1 instance) | 24 h/day | ~$100 |

A launch spike (a day near-continuously busy) costs about $3–4 for that day.

## Levers

1. 2 vCPU → 1 vCPU: about half the cost; first-time analyses take about twice as long.
2. Request-based billing: much cheaper, but analyses slow to ~30 minutes. Not recommended.

## Before 14 March 2027

1. Google Cloud → Billing → Reports: check the real hours and cost for the last months.
2. Activate the full billing account (Upgrade), or the service stops when the trial ends.
3. If the run rate heads above ~$10/month, switch to 1 vCPU.
