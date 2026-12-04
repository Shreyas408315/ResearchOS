# Run Stage A locally

Use the existing backend Python virtual environment with `psycopg` and `pytest`, and provide the directory containing PostgreSQL 16 `initdb` and `pg_ctl`. The verified Windows run used the portable PostgreSQL 16.16 x64 binaries. Keep the extracted package outside the checkout. [Official portable binaries](https://www.enterprisedb.com/download-postgresql-binaries?lang=en) · [Archive checksum](https://get.enterprisedb.com/postgresql/postgresql-16.16-2-windows-x64-binaries.zip.sha256)

Run from the repository root in PowerShell.

```powershell
$pgBin = Join-Path $env:TEMP 'researchos-stagea-pg16-16.16/pgsql/bin'
Set-Location backend
..\.venv\Scripts\python.exe -B -m stage_a.lab --pg-bin $pgBin -- --tb=short --show-capture=no
```

Set `$pgBin` to the local binary directory if it differs. Open a clean shell if libpq `PG*` defaults are set. The harness provisions the lab itself and opts in to its tests. Ordinary application test discovery leaves Stage A out. No `.env`, application database URL, containers, application service, external credentials or model provider is needed.

## What the lab creates

Each invocation allocates a random high port on `127.0.0.1`, a new `researchos-stage-a-<nonce>` directory under the OS temp directory and a correspondingly named `stage_a_<nonce>` database. Initialization uses SCRAM with random, short-lived credentials. The harness applies the one isolated SQL migration and creates three owner/project bindings with distinct scoped logins. The test process receives only those disposable endpoints and an allowlisted OS environment. The worker process receives only its scoped endpoint through stdin.

The endpoint checks the literal loopback address, high port, database and login naming, and the path, PID, start time and port in the private postmaster file. It then verifies its database, role, cluster name and server address in PostgreSQL. Production dotenv and Alembic files are outside this path.

## Teardown

The runner stops its verified postmaster and removes only its temporary cluster whether tests pass or fail. It prints a cleanup acknowledgement after successful removal. The portable binary directory remains available for the next run.

If the operating system forcibly terminates the harness before cleanup, identify the exact `researchos-stage-a-<nonce>/data` directory from that run. Confirm that `postmaster.pid` points to that directory and its recorded high loopback port. Stop only that instance with `pg_ctl -D <verified-stage-a-data-directory> -m fast -w stop`. After it stops, remove only the verified Stage A scratch directory. Leave other PostgreSQL processes, Compose projects and volumes untouched.
