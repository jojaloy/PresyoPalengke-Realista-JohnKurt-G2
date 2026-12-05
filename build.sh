#!/usr/bin/env bash
# Render build script: install packages, collect static files, migrate the hosted DB.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
