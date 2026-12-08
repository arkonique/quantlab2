"""Run a query over explicitly staged datasets, without installing extensions."""
import json
from pathlib import Path

import duckdb
import pandas as pd

manifest = json.loads(Path('/data/manifest.json').read_text(encoding='utf-8'))
connection = duckdb.connect(config={
    'threads': '2', 'memory_limit': '1GB', 'temp_directory': '/work/duckdb',
    'autoinstall_known_extensions': 'false', 'autoload_known_extensions': 'false',
    'allow_unsigned_extensions': 'false',
})
for dataset in manifest['datasets']:
    records = json.loads(Path(dataset['records_path']).read_text(encoding='utf-8'))
    frame = pd.DataFrame(records)
    if not len(frame.columns):
        raise ValueError('SQL input must have at least one record column')
    connection.register(dataset['sql_table'], frame)
query = Path('/data/script.sql').read_text(encoding='utf-8')
result = connection.execute(query)
if result.description:
    result.fetch_df().to_csv('/outputs/result.csv', index=False)
