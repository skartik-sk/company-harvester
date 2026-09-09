#!/bin/bash
# Pull the live database from your server and export CSV + per-city files locally.
set -e
cd "$(dirname "$0")"
ssh -i ~/dev.pem ubuntu@13.53.45.89 '~/harvester-env/bin/python -c "
import sys; sys.path.insert(0, \"/home/ubuntu/company-harvester\")
from harvester import db
db.get_conn().execute(\"PRAGMA wal_checkpoint(TRUNCATE)\")
"'
scp -i ~/dev.pem -q ubuntu@13.53.45.89:~/company-harvester/data/companies.db data/companies.db
python3 export.py
sqlite3 data/companies.db "SELECT COUNT(*) || ' companies' FROM companies; SELECT COUNT(*) || ' with contacts' FROM companies WHERE notes != ''; SELECT COUNT(*) || ' with founders' FROM companies WHERE founders != '';"
echo "exports are in ./exports/"
