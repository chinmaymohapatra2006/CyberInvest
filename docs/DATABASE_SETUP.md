# Database Setup Guide (`backend/alembic/`)

CyberInvest AI uses local **PostgreSQL 18.x** (`127.0.0.1`) via SQLAlchemy 2.0 and Alembic migrations.

## Foundation Scope

In Prompt 2, only the reusable `DatabaseManager` and a baseline Alembic revision (`0001_foundation_baseline` creating `foundation_metadata`) are implemented. Business tables (`users`, `cases`, `evidence_files`, `investigation_tasks`, `audit_logs`) are intentionally deferred to their dedicated phases.

## Local PostgreSQL Provisioning Example

1. Ensure PostgreSQL is running locally on `127.0.0.1:5432`.
2. Create the local database and least-privilege runtime account using `psql`:

```sql
CREATE ROLE cyberinvest_app WITH LOGIN PASSWORD 'YOUR_LOCAL_DEV_PASSWORD';
CREATE DATABASE cyberinvest_dev OWNER cyberinvest_app;
```

3. Set `CYBERINVEST_DB_HOST=127.0.0.1`, `CYBERINVEST_DB_NAME=cyberinvest_dev`, `CYBERINVEST_DB_USER=cyberinvest_app`, and `CYBERINVEST_DB_PASSWORD` in `.env`.
4. Run migrations from `backend/`:

```powershell
alembic upgrade head
```
