#!/bin/bash
# Start the File Tools app. Open http://127.0.0.1:5000 in your browser.
cd "$(dirname "$0")"
PYTHONPATH=/home/hatch/.local/lib/python3.12/site-packages exec python3 app.py
