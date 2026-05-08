# AI-HMS Project Alignment Notes

This project is aligned with the provided AI-HMS research content using a practical implementation in Django + frontend dashboard.

## Implemented Components

- Continuous vitals ingestion and anomaly monitoring.
- 30-minute hypotension risk prediction endpoint:
  - `GET /api/predict/hypotension/`
- Federated-learning status endpoint:
  - `GET /api/federated/status/`
- Benchmark metrics endpoint (paper-aligned values):
  - `GET /api/benchmarks/results/`
- Model architecture endpoint (hybrid LSTM + Transformer spec):
  - `GET /api/model/architecture/`
- AI care plan endpoint:
  - `POST /api/care-plan/`
- Multi-format report analysis endpoint:
  - `POST /api/reports/analyze/`

## Frontend Dashboard Additions

- Predictive risk card for hypotension lead-time view.
- Federated/edge status card (privacy and rounds).
- Model architecture + benchmark card.
- Existing care-plan and report-analysis sections.

## Research-to-Product Mapping

- The app currently uses a lightweight edge-surrogate predictor for deployment simplicity.
- Paper-level deep model architecture and metrics are exposed as configuration/benchmark APIs.
- Federated-learning is represented with realistic protocol metadata and simulation status.

## Next Upgrade Path

- Train and export real hybrid LSTM-Transformer weights from PhysioNet.
- Replace surrogate predictor with true model inference service.
- Add secure client update upload endpoints for federated training rounds.
