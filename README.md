# Physics Checker — Backend

A Flask backend for the Physics Checker mobile app.
Analyses videos for physical plausibility — gravity violations, impossible
accelerations, shadow inconsistencies, and fluid anomalies.

## Stack

| Layer | Technology |
|---|---|
| API | Flask 3 |
| Job queue | Celery + Redis |
| Database | SQLite (dev) → PostgreSQL (prod) |
| Payments | Google Play Billing |
| CI/CD | GitHub Actions |
| Deployment | systemd on a Linux VPS |

## Project structure

```
physics_checker/
├── app.py                      # Flask app factory + payment classes
├── billing.py                  # Kivy app-side billing helper
├── start.sh                    # Dev startup script (Flask + Celery)
├── requirements.txt
├── pytest.ini
├── .env.example
│
├── core/
│   ├── database.py             # SQLite connection + migrations
│   ├── stores.py               # Persistent store implementations
│   ├── worker.py               # Celery worker + task definitions
│   └── physics/
│       ├── detector.py         # Scene + object detection (YOLOv8)
│       ├── forces.py           # Physical force baseline builder
│       └── checker.py          # Frame-by-frame anomaly checker
│
├── routes/
│   ├── analysis.py             # POST /analysis/upload, GET /status, /result
│   └── subscription.py         # POST /subscription/verify, GET /status
│
├── services/
│   ├── analysis_service.py     # Job lifecycle orchestration
│   └── subscription_service.py # Google Play verification logic
│
├── tests/
│   ├── conftest.py
│   ├── test_unit.py            # Unit tests (no HTTP, no DB)
│   ├── test_api.py             # HTTP route tests (Flask test client)
│   └── test_scaling.py         # SQLite store + Celery job tests
│
└── .github/
    └── workflows/
        ├── ci.yml              # Run tests on every push
        └── deploy.yml          # Deploy to server on push to main
```

## Quick start

### 1. Clone and install

```bash
git clone https://github.com/yourname/physics_checker.git
cd physics_checker
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Edit .env and fill in your values
```

### 3. Start Redis

```bash
# Docker (easiest)
docker run -d -p 6379:6379 redis:alpine

# Or install locally
sudo apt install redis-server && sudo systemctl start redis
```

### 4. Start the app

```bash
chmod +x start.sh
./start.sh
```

This starts both Flask (port 5000) and the Celery worker together.

### 5. Run tests

```bash
pytest tests/ -v
```

## API endpoints

### Analysis

| Method | Endpoint | Description |
|---|---|---|
| POST | `/analysis/upload` | Upload video, returns `job_id` immediately |
| GET | `/analysis/status/:id` | Poll for job progress |
| GET | `/analysis/result/:id` | Get full result when done |
| GET | `/analysis/history` | List past jobs |

### Subscription

| Method | Endpoint | Description |
|---|---|---|
| POST | `/subscription/verify` | Verify a Google Play purchase |
| GET | `/subscription/status` | Check if user is premium |
| POST | `/webhook/google-play` | Google Play real-time notifications |

### System

| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Health check |

## Scaling path

| Stage | What to do |
|---|---|
| Now | Single VPS, SQLite, systemd |
| More analysis capacity | Add more Celery workers (just run the worker on another server) |
| More API traffic | Switch `DB_URL` to PostgreSQL, put a load balancer in front |
| Full scale | Kubernetes (only when you have a team + real multi-region traffic) |

## CI/CD

Every push to any branch runs the full test suite via GitHub Actions.
Every push to `main` also deploys to your server via SSH.

See the [CI/CD Guide](CICD_Guide.docx) for full setup instructions.

## Environment variables

See `.env.example` for all required variables.
