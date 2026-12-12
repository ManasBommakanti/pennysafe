# Database

`schema.sql` creates a new database (schema version 1); later changes are numbered files in `migrations/`,
starting at `V002`, applied automatically on backend start. Your data lives in `finance.db` (git-ignored).
`demo.db` and `demo_files/` are created by `backend/scripts/seed_demo.py` and are safe to delete.
`backups/` holds copies saved before migrations (git-ignored, readable by you only).
