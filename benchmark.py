import argparse
import os
import platform
import statistics
import sys
import time
import duckdb

TRIALS_DEFAULT = 3

# ANSI COLOR CODES
_USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR", "") == ""
 
def _c(code, text):
    return f"\033[{code}m{text}\033[0m" if _USE_COLOR else text
 
def bold(t):        return _c("1",    t)
def dim(t):         return _c("2",    t)
def green(t):       return _c("32",   t)
def yellow(t):      return _c("33",   t)
def cyan(t):        return _c("36",   t)
def red(t):         return _c("31",   t)
def bold_cyan(t):   return _c("1;36", t)
def bold_green(t):  return _c("1;32", t)
def bold_yellow(t): return _c("1;33", t)
def bold_white(t):  return _c("1;97", t)
 
W = 82   # console width for borders

def parse_args():
    p = argparse.ArgumentParser(
        description="Two-phase DuckDB ODBC vs Direct Client Library",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    p.add_argument("--db", choices=["mysql", "postgres", "both"], default="both",
                   help="Target database(s) to benchmark (default: both)")
    p.add_argument("--size", choices=["small", "large"], default="large",
                   help="Dataset size: small=YouTube (~110K rows), large=LiveJournal (~12M rows)")
    p.add_argument("--trials", type=int, default=TRIALS_DEFAULT,
                   help=f"Number of timed trials to average (default: {TRIALS_DEFAULT})")
    return p.parse_args()


def get_odbc_connection_strings(db):
    if db == "postgres":
        return [
            (
                "Driver={PostgreSQL Unicode};"
                "Server=postgres-db;"
                "Port=5432;"
                "Username=postgres;"
                "Password=password;"
                "Database=duckdb_demo;"
            ),
        ]
    elif db == "mysql":
        return [
            (
                "Driver={MySQL ODBC 8.0 Driver};"
                "Server=mysql;"
                "Port=3306;"
                "User=root;"
                "Password=password;"
                "Database=duckdb_demo;"
            ),
            (
                "Driver={MariaDB Unicode};"
                "Server=mysql;"
                "Port=3306;"
                "User=root;"
                "Password=password;"
                "Database=duckdb_demo;"
            ),
        ]
    raise ValueError(f"Unsupported db target: {db}")

def table_name(size):
    """Map --size flag to the table name used in the remote database."""
    return "communities_small" if size == "small" else "communities_large"

def ingest_query_odbc(size):
    tbl = table_name(size)
    return (
        f"CREATE OR REPLACE TEMP TABLE local_communities AS "
        f"SELECT * FROM odbc_query(getvariable('odbc_conn'), "
        f"'SELECT community_id, user_id FROM {tbl}')"
    )
 
def ingest_query_native(db, size):
    tbl = table_name(size)
    schema = f"{db}_db"
    return (
        f"CREATE OR REPLACE TEMP TABLE local_communities AS "
        f"SELECT community_id, user_id FROM {schema}.{tbl}"
    )

INTERSECTION_QUERY = """
SELECT
    a.community_id  AS community_a,
    b.community_id  AS community_b,
    COUNT(*)        AS intersection_size
FROM local_communities a
JOIN local_communities b
  ON a.user_id = b.user_id
 AND a.community_id < b.community_id
GROUP BY a.community_id, b.community_id
ORDER BY intersection_size DESC
LIMIT 20
"""
 
 
def run_timed(conn, query):
    """Execute query and return (elapsed_seconds, row_count)."""
    t0 = time.perf_counter()
    result = conn.execute(query).fetchall()
    return time.perf_counter() - t0, len(result)
 
 
def run_trials(conn, query, n_trials, label):
    """Warm up once (discarded), then run n_trials timed executions."""
    print(f"  {dim('warm-up')} {dim(label)}...")
    conn.execute(query)
 
    times = []
    rows = 0
    for i in range(n_trials):
        elapsed, rows = run_timed(conn, query)
        times.append(elapsed)
        print(f"  trial {i+1}/{n_trials}: {cyan(f'{elapsed:.3f}s')}")
 
    return {
        "mean":  statistics.mean(times),
        "stdev": statistics.stdev(times) if len(times) > 1 else 0.0,
        "min":   min(times),
        "max":   max(times),
        "rows":  rows,
    }
 
 
def print_access_paths(target_db, odbc_driver):
    print("\nBenchmark access paths")
    print("-" * 80)
    print(f"ODBC path:   DuckDB -> unixODBC driver manager -> {odbc_driver} -> {target_db.upper()}")
    print(f"Native path: DuckDB -> native {target_db.upper()} scanner extension -> {target_db.upper()}")
    print("-" * 80)
 
 
def print_comparison(results):
    """Clean comparison table."""
    if not results:
        print("\nNo benchmark results to compare.")
        return
 
    print("\n" + "=" * 80)
    print("BENCHMARK RESULTS")
    print(f"  DuckDB {duckdb.__version__} | Platform: {platform.machine()}")
    print("=" * 80)
    print(f"  {'Phase':<10}{'Method':<26}{'Mean (s)':>9}{'± Stdev':>9}{'Min':>8}{'Max':>8}{'Rows':>10}")
    print("  " + "-" * 80)
 
    for r in results:
        s = r["stats"]
        phase = r["phase"].upper()
        label = r["label"]
        driver = f" [{r['driver']}]" if "driver" in r else ""
 
        mean_str = f"{s['mean']:.3f}".rjust(9)
        mean_col = bold_yellow(mean_str) if "ODBC" in label else bold_green(mean_str)
 
        stdev_str = f"{s['stdev']:9.3f}"
        min_str   = f"{s['min']:8.3f}"
        max_str   = f"{s['max']:8.3f}"
        rows_str  = f"{s['rows']:>10,}"
        print(
            f"  {phase:<10}{label + driver:<26}"
            f"{mean_col}"
            f"{dim(stdev_str)}"
            f"{dim(min_str)}"
            f"{dim(max_str)}"
            f"{rows_str}"
        )
 
    # Speedup callout for ingestion phase
    ingest = [r for r in results if r["phase"] == "ingest"]
    odbc_m = next((r["stats"]["mean"] for r in ingest if "ODBC" in r["label"]), None)
    native_m = next((r["stats"]["mean"] for r in ingest if "Native" in r["label"]), None)
    if odbc_m and native_m and native_m > 0:
        ratio = odbc_m / native_m
        print()
        if ratio >= 1.0:
            print(f"  → Ingestion: native client library is {bold_green(f'{ratio:.2f}x faster')} than ODBC (expected — ODBC adds a translation layer)")
        else:
            print(f"  → Ingestion: ODBC is {bold_yellow(f'{1/ratio:.2f}x faster')} than native on this run")
 
    query = [r for r in results if r["phase"] == "query"]
    if len(query) == 2:
        print(f"  → Query: both methods use identical DuckDB execution — any difference is scheduling noise")
 
    print("=" * 80)


def setup_odbc(conn, target_db):
    """Connect via ODBC. Raises RuntimeError if no driver connects."""
    conn.execute("INSTALL odbc")
    conn.execute("LOAD odbc")
    for cs in get_odbc_connection_strings(target_db):
        driver_label = cs.split(";")[0].replace("Driver=", "").strip("{}")
        print(f"  trying ODBC driver: {driver_label}...")
        try:
            conn.execute(f"SET VARIABLE odbc_conn = odbc_connect('{cs}')")
            print(f"  {green('connected:')} {bold(driver_label)}")
            return driver_label
        except Exception as exc:
            print(f"  {red('failed:')} {dim(str(exc))}")
    raise RuntimeError(
        f"No ODBC driver connected for {target_db.upper()}. "
        "Check that the correct unixODBC driver is installed in the container."
    )
 
 
def setup_native(conn, target_db):
    """Attach via DuckDB's native scanner extension."""
    if target_db == "mysql":
        conn.execute("INSTALL mysql")
        conn.execute("LOAD mysql")
        conn.execute("ATTACH 'mysql://root:password@mysql:3306/duckdb_demo' AS mysql_db (TYPE mysql)")
    else:
        conn.execute("INSTALL postgres")
        conn.execute("LOAD postgres")
        conn.execute("ATTACH 'postgresql://postgres:password@postgres-db:5432/duckdb_demo' AS postgres_db (TYPE postgres)")
    print(f"  {green('attached')} {bold(target_db.upper())} via native scanner extension")
 
 
def run_benchmark(target_db, size, n_trials):
    if target_db == "both":
        return_code = 0
        for db in ["mysql", "postgres"]:
            print("\n" + "#" * 80)
            print(f"# Benchmarking against {db.upper()}")
            print("#" * 80)
            code = run_benchmark(db, size, n_trials)
            if code != 0:
                return_code = code
        return return_code
 
    print(f"\nConnecting DuckDB for benchmark against {bold(target_db.upper())} (size={size}, trials={n_trials})")
    all_results = []
 
    # ── ODBC path ────────────────────────────────────────────────────────────
    print("\n[1/4] Setting up ODBC connection...")
    conn_odbc = duckdb.connect(database=":memory:")
    odbc_driver = setup_odbc(conn_odbc, target_db)
    print_access_paths(target_db, odbc_driver)
 
    print("\n[2/4] ODBC — Phase 1: ingestion (pulling full table into DuckDB)...")
    odbc_ingest = run_trials(conn_odbc, ingest_query_odbc(size), n_trials, "ODBC ingest")
    all_results.append({"phase": "ingest", "label": "ODBC", "driver": odbc_driver, "stats": odbc_ingest})
 
    # populate for query phase
    conn_odbc.execute(ingest_query_odbc(size))
    print("\n      ODBC — Phase 2: self-join query (runs locally in DuckDB)...")
    odbc_query = run_trials(conn_odbc, INTERSECTION_QUERY, n_trials, "ODBC → local query")
    all_results.append({"phase": "query", "label": "ODBC", "driver": odbc_driver, "stats": odbc_query})
 
    # ── Native path ───────────────────────────────────────────────────────────
    print(f"\n[3/4] Setting up native {target_db.upper()} connection...")
    conn_native = duckdb.connect(database=":memory:")
    setup_native(conn_native, target_db)
 
    print("\n[4/4] Native — Phase 1: ingestion (pulling full table into DuckDB)...")
    native_ingest = run_trials(conn_native, ingest_query_native(target_db, size), n_trials, "Native ingest")
    all_results.append({"phase": "ingest", "label": "Native client library", "stats": native_ingest})
 
    conn_native.execute(ingest_query_native(target_db, size))
    print("\n      Native — Phase 2: self-join query (runs locally in DuckDB)...")
    native_query = run_trials(conn_native, INTERSECTION_QUERY, n_trials, "Native → local query")
    all_results.append({"phase": "query", "label": "Native client library", "stats": native_query})
 
    print_comparison(all_results)
 
    conn_odbc.close()
    conn_native.close()
    return 0
 
 
def main():
    args = parse_args()
    sys.exit(run_benchmark(args.db, args.size, args.trials))
 
 
if __name__ == "__main__":
    main()