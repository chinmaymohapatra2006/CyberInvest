# Configuration Reference (`app/config/settings.py`)

Configuration is loaded via `load_settings()` using `CYBERINVEST_*` environment variables (and optional `.env` file).

## Environment Modes

- `development`: Loopback binding enforced; Swagger `/docs` enabled locally; DB optional or local PostgreSQL.
- `test`: Supports isolated in-memory or temp test databases; never shares production state.
- `production`: Disables `/docs` and `/redoc`; requires `db_enabled=true`, non-placeholder DB credentials, and a >=32-character non-placeholder `CYBERINVEST_APP_SECRET`.

## Key Variables (see `.env.example`)

| Variable | Default | Validation Rule |
| :--- | :--- | :--- |
| `CYBERINVEST_ENV` | `development` | `development`, `test`, or `production` |
| `CYBERINVEST_HOST` | `127.0.0.1` | Loopback only (`127.0.0.1`, `::1`, `localhost`) |
| `CYBERINVEST_PORT` | `8000` | `1024..65535` |
| `CYBERINVEST_ALLOWED_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | No `*`; local/Tauri origins only |
| `CYBERINVEST_DB_ENABLED` | `true` | Boolean |
| `CYBERINVEST_DB_HOST` | `127.0.0.1` | Loopback only |
| `CYBERINVEST_DB_PASSWORD` | `None` | Stored in `SecretStr`; placeholders ignored/rejected |
| `CYBERINVEST_APP_SECRET` | `None` | Required >=32 chars in `production` |
