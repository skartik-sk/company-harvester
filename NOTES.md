# NOTES

## 2026-11-18 — pulling data from the EC2 box (13.53.45.89)
- Couldn't reach the box: ports 22/80/443/8000 all time out. My network works (github:22 connects).
- The local AWS CLI credentials are invalid (InvalidClientTokenId), so I couldn't check instance state.
- Local copy: data/companies.db (23 Oct): 98,564 companies, 46,142 with contacts, 2,447 with founders.
- The server should have: services harvester / contact-agent / enrich-agent, plus ~/backups/ (12h snapshots from harvester-backup.timer).
- Before running pull.sh, back up data/companies.db, because the script overwrites it.
