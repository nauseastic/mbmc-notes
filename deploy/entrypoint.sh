#!/bin/sh
set -e

# Single-instance deployment: apply migrations before serving traffic.
# If you scale to multiple web replicas, move this to a one-shot migrate job.
python manage.py migrate --noinput

exec "$@"
