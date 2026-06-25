#!/bin/bash

set -e

BENCH_FLAG=false
for arg in "$@"; do
    case "$arg" in
        --benchmark|-b)
            BENCH_FLAG=true
            ;;
    esac
done

echo "=============================================================="
echo "  Testing DuckDB ODBC Extension with optional Benchmarker   "
echo "=============================================================="

echo "Select Data Size:"
echo "1) Small (1M rows)"
echo "2) Large (10M rows)"
read -p "Enter your choice (1 or 2): " size_choice

if [ "$size_choice" == "1" ]; then
    SIZE="small"
elif [ "$size_choice" == "2" ]; then
    SIZE="large"
else
    echo "❌ Invalid choice. Exiting." && exit 1
fi

# 2. Prompt for Target Database
echo -e "\nSelect Target Database:"
echo "1) MySQL Only"
echo "2) PostgreSQL Only"
echo "3) Both Databases"
read -p "Enter choice [1-3]: " db_choice

if [ "$db_choice" == "1" ]; then
    TARGET="mysql"
elif [ "$db_choice" == "2" ]; then
    TARGET="postgres"
elif [ "$db_choice" == "3" ]; then
    TARGET="both"
else
    echo "❌ Invalid choice. Exiting." && exit 1
fi

if [ "$BENCH_FLAG" = false ]; then
    echo -e "\nRun benchmark after loading?"
    echo "1) No"
    echo "2) Yes"
    read -p "Enter choice [1-2]: " bench_choice

    if [ "$bench_choice" == "2" ]; then
        BENCH_FLAG=true
    fi
else
    echo -e "\nBenchmark mode enabled."
fi

echo -e "\n🔄 Starting up Docker infrastructure background services..."
sleep 5

echo -e "\n⚡ Loading data inside $TARGET..."

docker compose exec api-duckdb-service python /app/load_snap.py --size "$SIZE" --db "$TARGET"

if [ "$BENCH_FLAG" == "true" ]; then
    echo -e "\n⚡ Running benchmark for $TARGET..."
    docker compose exec api-duckdb-service python /app/benchmark.py --db "$TARGET" --size "$SIZE"
fi