import argparse
import sys
import time
import duckdb


def parse_args():
    p = argparse.ArgumentParser(description="Run DuckDB intersection benchmark")
    p.add_argument("--db", choices=["mysql", "postgres", "both"], default="both",
                   help="Target database(s) to benchmark")
    p.add_argument("--size", choices=["small", "large"], default="large",
                   help="Dataset size to load for the benchmark")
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
                "Driver={MariaDB ODBC 3.1 Driver};"
                "Server=mysql;"
                "Port=3306;"
                "User=root;"
                "Password=password;"
                "Database=duckdb_demo;"
            ),
        ]
    raise ValueError(f"Unsupported db target: {db}")


def build_native_query(db):
    if db == "postgres":
        return (
            "SELECT community_id, COUNT(*) AS intersection_size "
            "FROM postgres_db.communities "
            "GROUP BY community_id "
            "ORDER BY intersection_size DESC "
            "LIMIT 20"
        )
    return (
        "SELECT community_id, COUNT(*) AS intersection_size "
        "FROM mysql_db.communities "
        "GROUP BY community_id "
        "ORDER BY intersection_size DESC "
        "LIMIT 20"
    )


def build_odbc_query():
    return (
        "SELECT * FROM odbc_query(getvariable('conn'), "
        "'SELECT community_id, COUNT(user_id) AS intersection_size "
        "FROM communities "
        "GROUP BY community_id "
        "ORDER BY intersection_size DESC "
        "LIMIT 20')"
    )


def print_access_paths(target_db, odbc_driver):
    print("\nBenchmark access paths")
    print("-" * 80)
    print(f"ODBC path: DuckDB -> ODBC driver {odbc_driver} -> {target_db.upper()} database via ODBC")
    print(f"Native path: DuckDB -> native {target_db.upper()} scanner extension -> {target_db.upper()} database")
    print("-" * 80)


def run_query(conn, query):
    start = time.time()
    result = conn.execute(query).fetchall()
    elapsed = time.time() - start
    return elapsed, result


def print_comparison(results):
    if not results:
        print("\nNo benchmark results to compare.")
        return

    print("\n" + "=" * 80)
    print("BENCHMARK COMPARISON")
    print("=" * 80)
    print(f"{'Method':<20}{'Time (s)':>10}{'Rows':>10}{'Speedup':>12}  Chart")
    print("-" * 80)

    base_time = None
    for entry in results:
        if entry['method'] == 'ODBC':
            base_time = entry['time']
            break
    if base_time is None:
        base_time = max(entry['time'] for entry in results)

    max_time = max(entry['time'] for entry in results)
    chart_width = 30

    for entry in results:
        speedup = ''
        if entry['method'] != 'ODBC' and base_time:
            speedup = f"{base_time / entry['time']:.2f}x"
        elif entry['method'] == 'ODBC':
            speedup = "1.00x"

        bar_len = int((entry['time'] / max_time) * chart_width) if max_time > 0 else 0
        bar = '█' * max(1, bar_len)
        driver_info = f" ({entry['driver']})" if 'driver' in entry else ''
        print(f"{entry['method']:<20}{entry['time']:>10.3f}{entry['rows']:>10}{speedup:>12}  {bar}{driver_info}")

    print("\nLegend: Longer bars = slower execution. Speedup is relative to ODBC.")


def run_benchmark(target_db, size):
    if target_db == "both":
        return_code = 0
        for db in ["mysql", "postgres"]:
            print("\n" + "#" * 80)
            print(f"Running benchmark against {db.upper()}")
            db_code = run_benchmark(db, size)
            if db_code != 0:
                return_code = db_code
        return return_code

    conn = duckdb.connect(database=":memory:")
    print(f"Connecting DuckDB for benchmark against {target_db} (size={size})")

    odbc_result = None
    native_result = None
    results = []

    print("\nSetting up ODBC connection...")
    conn.execute("INSTALL odbc")
    conn.execute("LOAD odbc")
    odbc_strings = get_odbc_connection_strings(target_db)
    odbc_connected = False
    odbc_driver = None

    for cs in odbc_strings:
        try:
            driver_name = cs.split(';')[0]
            print(f"Trying ODBC driver string: {driver_name}...")
            conn.execute(f"SET VARIABLE conn = odbc_connect('{cs}')")
            odbc_connected = True
            odbc_driver = driver_name
            break
        except Exception as e:
            print(f"  ODBC connect failed: {e}")

    if odbc_connected:
        print_access_paths(target_db, odbc_driver)
        try:
            odbc_query = build_odbc_query()
            print(f"Running ODBC benchmark on {target_db.upper()}...")
            elapsed, rows = run_query(conn, odbc_query)
            print(f"ODBC complete in {elapsed:.3f}s ({len(rows)} rows)")
            odbc_result = {'method': 'ODBC', 'time': elapsed, 'rows': len(rows), 'rows_sample': rows[:20], 'driver': odbc_driver}
            results.append(odbc_result)
        except Exception as e:
            print(f"ODBC benchmark failed: {e}")
    else:
        print("ODBC benchmark skipped: no available ODBC driver found")

    print(f"\nSetting up native {target_db.upper()} connection...")
    if target_db == "mysql":
        conn.execute("INSTALL mysql")
        conn.execute("LOAD mysql")
        conn.execute("ATTACH 'mysql://root:password@mysql:3306/duckdb_demo' AS mysql_db (TYPE mysql)")
    else:
        conn.execute("INSTALL postgres")
        conn.execute("LOAD postgres")
        conn.execute("ATTACH 'postgresql://postgres:password@postgres-db:5432/duckdb_demo' AS postgres_db (TYPE postgres)")

    try:
        native_query = build_native_query(target_db)
        print(f"Running native benchmark on {target_db.upper()}...")
        elapsed, rows = run_query(conn, native_query)
        print(f"Native complete in {elapsed:.3f}s ({len(rows)} rows)")
        native_result = {'method': 'Native', 'time': elapsed, 'rows': len(rows), 'rows_sample': rows[:20]}
        results.append(native_result)
    except Exception as e:
        print(f"Native benchmark failed: {e}")

    if results:
        print_comparison(results)

        if odbc_result and native_result:
            print("\nTop 20 rows from native result:")
            for community_id, count in native_result['rows_sample']:
                print(f"  community_id={community_id} intersection_size={count}")
    else:
        print("\nNo benchmark completed successfully.")

    return 0


def main():
    args = parse_args()
    return_code = run_benchmark(args.db, args.size)
    sys.exit(return_code)


if __name__ == "__main__":
    main()
