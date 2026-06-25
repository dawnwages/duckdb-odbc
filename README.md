# Connect DuckDB to your Database in Python

This repo demonstrates connecting DuckDB to MySQL and PostgreSQL using both:
- DuckDB native database scanner extensions
- DuckDB ODBC extension

It also includes a benchmark that compares query performance across both access paths.

## Run the Demo / Quick Start

```bash
docker compose up -d --build

# check the running containers
docker compose ps

bash run.sh
```

`run.sh` is interactive and lets you choose:
- data size: `small` or `large`
- target database: `mysql`, `postgres`, or `both`
- whether to run the benchmark after loading data

### Clean start

```bash
docker compose down --volumes --remove-orphans --rmi all
docker rm -f $(docker ps -aq)
```

### Run directly without `run.sh`

```bash
docker compose exec api-duckdb-service python /app/load_snap.py --size [small/large] --db [mysql/postgres/both] --benchmark
```

## Benchmark behavior

The benchmark now compares:
- `ODBC`: DuckDB -> ODBC extension -> external database
- `Native`: DuckDB -> native MySQL/Postgres scanner -> external database

The current implementation:
- loads the DuckDB `odbc` extension
- attempts the best available ODBC driver
- runs an ODBC query via `odbc_query(getvariable('conn'), ...)`
- loads the native scanner extension (`mysql` or `postgres`)
- runs the same aggregation directly against the attached remote database
- prints a comparison table with timings, row counts, speedup, and an ASCII chart

## ODBC usage notes

The repo can try multiple ODBC drivers for MySQL:
- `MySQL ODBC 8.0 Driver`
- `MariaDB ODBC 3.1 Driver`

For PostgreSQL it uses:
- `PostgreSQL Unicode`

If no working ODBC driver is found, ODBC is skipped and the benchmark still runs the native scanner comparison.

## DuckDB CLI example

```bash
docker compose run --rm --build cli-duckdb-service
```

```sql
LOAD odbc;

-- PostgreSQL
SET VARIABLE conn = odbc_connect(
  'Driver={PostgreSQL Unicode};Server=postgres-db;Port=5432;Username=postgres;Password=password;Database=duckdb_demo;'
);

-- MySQL / MariaDB
SET VARIABLE conn = odbc_connect(
  'Driver={MariaDB ODBC 3.1 Driver};Server=mysql;Port=3306;User=root;Password=password;Database=duckdb_demo;'
);
```

```sql
FROM odbc_query(getvariable('conn'), 'SELECT table_name FROM information_schema.tables WHERE table_schema = ''public'';');

FROM odbc_query(getvariable('conn'), 'SELECT community_id, COUNT(user_id) AS total_members FROM communities GROUP BY community_id ORDER BY total_members DESC LIMIT 10');
```

## Files of interest

- `run.sh` - interactive load + benchmark runner
- `load_snap.py` - loads SNAP data into MySQL/Postgres
- `benchmark.py` - compares ODBC vs native access performance

## Dependencies
- [Docker](https://www.docker.com/get-started/)
- DuckDB in Python (installed in container)
- ODBC drivers for MySQL/Postgres if you want ODBC benchmarking

## Notes

- `run.sh` was updated to fix the Docker service name for `api-duckdb-service`.
- benchmark output now shows the access path and labels each method clearly.
- The README content has been updated to reflect the current benchmark implementation and the available run flow.
 