#!/bin/bash
# start.sh
# Starts both the Flask API and the Celery worker together.
# Use this for local development. On your server, systemd manages them separately.
#
# Usage:
#   chmod +x start.sh
#   ./start.sh

set -e

echo "Starting Redis check..."
if ! redis-cli ping > /dev/null 2>&1; then
    echo "ERROR: Redis is not running."
    echo "Start it with:  docker run -d -p 6379:6379 redis:alpine"
    echo "Or:             sudo systemctl start redis"
    exit 1
fi
echo "Redis is running."

echo "Running database migrations..."
python -c "from core.database import run_migrations; run_migrations()"
echo "Migrations complete."

echo ""
echo "Starting Celery worker (analysis queue)..."
celery -A core.worker worker \
    --loglevel=info \
    --queues=analysis,celery \
    --concurrency=2 &
CELERY_PID=$!
echo "Celery PID: $CELERY_PID"

echo ""
echo "Starting Flask API..."
flask --app app run --host=0.0.0.0 --port=5000 --debug &
FLASK_PID=$!
echo "Flask PID: $FLASK_PID"

echo ""
echo "Both services running."
echo "  API:    http://localhost:5000"
echo "  Health: http://localhost:5000/health"
echo ""
echo "Press Ctrl+C to stop both."

# Wait for either process to exit, then kill the other
trap "kill $CELERY_PID $FLASK_PID 2>/dev/null; exit" SIGINT SIGTERM
wait $FLASK_PID $CELERY_PID
