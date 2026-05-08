# Edge-AI Health Monitor

Real-time health anomaly detection system with a Django backend and modern web frontend.

## Features

- **Real-time anomaly detection** using Isolation Forest (ML) + rule-based checks
- **Vital signs monitoring**: Heart rate, blood pressure, SpO2, temperature, respiratory rate
- **REST API** with JWT authentication
- **Interactive dashboard** with live charts and alerts
- **Demo data generator** for testing

## Quick Start

### 1. Create virtual environment (recommended)

```bash
cd backend
python -m venv venv

# Windows
venv\Scripts\activate

# macOS/Linux
source venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Run migrations

```bash
python manage.py migrate
```

### 4. Start the server

```bash
python manage.py runserver
```

### 5. Open the app

Visit **http://127.0.0.1:8000** in your browser.

1. Register a new account
2. Sign in
3. Click **Generate Demo Data** to populate sample readings
4. Or **Add Reading** to manually enter vital signs

## API Endpoints

| Endpoint | Method | Description |
|----------|--------|-------------|
| `/api/auth/register/` | POST | Register user |
| `/api/auth/login/` | POST | Login (JWT) |
| `/api/readings/` | GET, POST | List/create health readings |
| `/api/readings/demo/` | GET | Generate demo data |
| `/api/alerts/` | GET | List anomaly alerts |
| `/api/dashboard/stats/` | GET | Dashboard statistics |

## Normal Vital Ranges (for anomaly detection)

- **Heart rate**: 60–100 BPM
- **Blood pressure**: 90–120 / 60–80 mmHg
- **SpO2**: 95–100%
- **Body temp**: 36.1–37.2°C
- **Respiratory rate**: 12–20 /min

## Tech Stack

- **Backend**: Django 5, Django REST Framework, JWT, scikit-learn
- **Frontend**: Vanilla JS, Chart.js
- **Anomaly detection**: Isolation Forest + rule-based thresholds
