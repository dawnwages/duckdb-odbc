import argparse
import gzip
import io
import os
import re
import tempfile
from urllib.request import urlretrieve
 
import pandas as pd
 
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
    'large':  'https://snap.stanford.edu/data/bigdata/communities/com-lj.all.cmty.txt.gz',
}
 
TABLE_NAMES = {
    'small': 'communities_small',
    'large':  'communities_large',
}
 
 
def download_dataset(size: str) -> str:
    url = DATASET_URLS[size]
    tmp = tempfile.mkdtemp(prefix='snap_')
    path = os.path.join(tmp, os.path.basename(url))
    print(f'Downloading {url} ...')
    urlretrieve(url, path)
    return path
 
 
def parse_community_file(path: str) -> pd.DataFrame:
    print('Parsing community file ...')
    rows = []
    with gzip.open(path, 'rt') as f:
        for community_idx, line in enumerate(f):
            user_ids = [int(x) for x in line.strip().split() if x]
            rows.extend((community_idx, uid) for uid in user_ids)
    df = pd.DataFrame(rows, columns=['community_id', 'user_id'])
    print(f'  Parsed {len(df):,} rows across {df["community_id"].nunique():,} communities.')
    return df
 
 
def load_postgres(df: pd.DataFrame, pg_uri: str, table: str):
    if psycopg2 is None:
        raise RuntimeError('psycopg2-binary is required: pip install psycopg2-binary')
    conn = psycopg2.connect(pg_uri)
    cur = conn.cursor()
    cur.execute(f'DROP TABLE IF EXISTS {table}')
    cur.execute(
        f'CREATE TABLE {table} ('
        f'  community_id BIGINT NOT NULL,'
        f'  user_id      BIGINT NOT NULL'
        f')'
    )
    print(f'  Copying {len(df):,} rows into postgres:{table} ...')
    buf = io.StringIO()
    for community_id, user_id in df.itertuples(index=False, name=None):
        buf.write(f'{community_id},{user_id}\n')
    buf.seek(0)
    cur.copy_expert(f'COPY {table} (community_id, user_id) FROM STDIN WITH CSV', buf)
    conn.commit()
    cur.close()
    conn.close()
    print(f'  PostgreSQL load complete: {table}')
 
 
def load_mysql(df: pd.DataFrame, mysql_uri: str, table: str):
    if mysql_connector is None:
        raise RuntimeError('mysql-connector-python is required: pip install mysql-connector-python')
    m = re.match(
        r'mysql(?:\+mysqlconnector)?://([^:]+):([^@]+)@([^/:]+)(?::(\d+))?/(\w+)',
        mysql_uri,
    )
    if not m:
        raise RuntimeError('mysql_uri must be mysql://user:pass@host[:port]/dbname')
    user, password, host, port, db = (
        m.group(1), m.group(2), m.group(3), int(m.group(4) or 3306), m.group(5)
    )
    conn = mysql_connector.connect(
        user=user, password=password, host=host, port=port, database=db
    )
    cur = conn.cursor()
    cur.execute(f'DROP TABLE IF EXISTS {table}')
    cur.execute(
        f'CREATE TABLE {table} ('
        f'  community_id BIGINT NOT NULL,'
        f'  user_id      BIGINT NOT NULL'
        f')'
    )
    print(f'  Inserting {len(df):,} rows into mysql:{table} ...')
    chunk_size = 10_000
    batch = []
    for community_id, user_id in df.itertuples(index=False, name=None):
        batch.append((community_id, user_id))
        if len(batch) >= chunk_size:
            cur.executemany(
                f'INSERT INTO {table} (community_id, user_id) VALUES (%s, %s)', batch
            )
            conn.commit()
            batch = []
    if batch:
        cur.executemany(
            f'INSERT INTO {table} (community_id, user_id) VALUES (%s, %s)', batch
        )
        conn.commit()
    cur.close()
    conn.close()
    print(f'  MySQL load complete: {table}')
 
 
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--size', choices=['small', 'large'], default='small',
                   help='small=YouTube (~110K rows), large=LiveJournal (~12M rows)')
    p.add_argument('--db', choices=['postgres', 'mysql', 'both'], default='postgres')
    p.add_argument('--pg-uri',    default='postgresql://postgres:password@postgres-db:5432/duckdb_demo')
    p.add_argument('--mysql-uri', default='mysql://root:password@mysql:3306/duckdb_demo')
    args = p.parse_args()
 
    table = TABLE_NAMES[args.size]
    path  = download_dataset(args.size)
    df    = parse_community_file(path)
 
    if args.db in ('postgres', 'both'):
        print('\nLoading to PostgreSQL ...')
        load_postgres(df, args.pg_uri, table)
 
    if args.db in ('mysql', 'both'):
        print('\nLoading to MySQL ...')
        load_mysql(df, args.mysql_uri, table)
 
    print('\nDone.')
 
 
if __name__ == '__main__':
    main()