#!/usr/bin/env python3
import argparse
import gzip
import io
import os
import re
import tempfile
from urllib.parse import urljoin
from urllib.request import urlopen, urlretrieve

import pandas as pd

BASE = "https://snap.stanford.edu/data/"

try:
    import psycopg2
except Exception:
    psycopg2 = None

try:
    import mysql.connector as mysql_connector
except Exception:
    mysql_connector = None


DATASET_URLS = {
    'small': 'https://snap.stanford.edu/data/bigdata/communities/com-youtube.all.cmty.txt.gz',
    'large': 'https://snap.stanford.edu/data/bigdata/communities/com-lj.all.cmty.txt.gz',
}


def find_link(key: str) -> str:
    if key not in DATASET_URLS:
        raise RuntimeError(f"dataset {key} not configured")
    return DATASET_URLS[key]


def load_postgres(df, pg_uri: str):
    if psycopg2 is None:
        raise RuntimeError('Install psycopg2-binary: pip install psycopg2-binary')
    conn = psycopg2.connect(pg_uri)
    cur = conn.cursor()
    cur.execute('CREATE TABLE IF NOT EXISTS communities (community_id BIGINT, user_id BIGINT);')
    buf = io.StringIO()
    for community_id, user_id in df.itertuples(index=False, name=None):
        buf.write(f"{community_id},{user_id}\n")
    buf.seek(0)
    cur.copy_expert("COPY communities (community_id, user_id) FROM STDIN WITH CSV", buf)
    conn.commit()
    cur.close()
    conn.close()


def load_mysql(df, mysql_uri: str):
    if mysql_connector is None:
        raise RuntimeError('Install mysql-connector-python: pip install mysql-connector-python')
    m = re.match(r'mysql(?:\+mysqlconnector)?://([^:]+):([^@]+)@([^/:]+)(?::(\d+))?/(\w+)', mysql_uri)
    if not m:
        raise RuntimeError('mysql_uri must be mysql://user:pass@host[:port]/dbname')
    user, password, host, port, db = m.group(1), m.group(2), m.group(3), m.group(4) or 3306, m.group(5)
    conn = mysql_connector.connect(user=user, password=password, host=host, port=int(port), database=db)
    cur = conn.cursor()
    cur.execute('CREATE TABLE IF NOT EXISTS communities (community_id BIGINT, user_id BIGINT);')
    chunk = 10000
    batch = []
    for community_id, user_id in df.itertuples(index=False, name=None):
        batch.append((community_id, user_id))
        if len(batch) >= chunk:
            cur.executemany('INSERT INTO communities (community_id, user_id) VALUES (%s, %s)', batch)
            conn.commit()
            batch = []
    if batch:
        cur.executemany('INSERT INTO communities (community_id, user_id) VALUES (%s, %s)', batch)
        conn.commit()
    cur.close()
    conn.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--size', choices=['small', 'large'], default='small')
    p.add_argument('--db', choices=['postgres', 'mysql', 'both'], default='postgres')
    p.add_argument('--pg-uri')
    p.add_argument('--mysql-uri')
    args = p.parse_args()

    PG_DEMO_URI = 'postgresql://postgres:password@postgres-db:5432/duckdb_demo'
    MYSQL_DEMO_URI = 'mysql://root:password@mysql:3306/duckdb_demo'

    if not args.pg_uri:
        args.pg_uri = PG_DEMO_URI
    if not args.mysql_uri:
        args.mysql_uri = MYSQL_DEMO_URI

    url = find_link(args.size)
    tmp = tempfile.mkdtemp(prefix='snap_')
    path = os.path.join(tmp, os.path.basename(url))
    print('Downloading', url)
    urlretrieve(url, path)

    print('Reading community file with gzip...')
    rows = []
    with gzip.open(path, 'rt') as f:
        for community_idx, line in enumerate(f):
            user_ids = [int(x) for x in line.strip().split() if x]
            rows.extend((community_idx, uid) for uid in user_ids)
    df = pd.DataFrame(rows, columns=['community_id', 'user_id'])

    if args.db in ('postgres', 'both') and args.pg_uri:
        print('Loading to Postgres...')
        load_postgres(df, args.pg_uri)
    if args.db in ('mysql', 'both') and args.mysql_uri:
        print('Loading to MySQL...')
        load_mysql(df, args.mysql_uri)

    print('Done')


if __name__ == '__main__':
    main()
