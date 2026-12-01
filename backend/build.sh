#!/usr/bin/env bash
# Render build script: exit on the first error
set -o errexit
pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate
