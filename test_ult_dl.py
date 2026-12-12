import importlib.util, os, sqlite3, tempfile
from pathlib import Path
SRC=Path(__file__).with_name('ult_dl.py')
spec=importlib.util.spec_from_file_location('ult_dl',SRC); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

def test_redaction():
 s=m.redact('visit https://example.com/path?token=SECRET and Bearer abcdef')
 assert 'SECRET' not in s and 'https://example.com/[REDACTED]' in s and 'Bearer [REDACTED]' in s

def test_url_validation():
 assert m.valid_url('https://example.com/watch?v=1')
 assert not m.valid_url('javascript:alert(1)')

def test_size_estimates():
 assert m.size_guess({'filesize_approx':2048},'video')==2048
 assert m.size_guess({'duration':60,'abr':128},'audio')==960000

def test_additive_database_migration():
 with tempfile.TemporaryDirectory() as td:
  home=Path(td); os.environ['HOME']=td
  m.APP=home/'.ult-dl';m.APP.mkdir();m.CONFIG=m.APP/'config.json';m.DB=m.APP/'history.sqlite3'
  m.QUEUE=m.APP/'queue';m.FAILED=m.APP/'failed';m.LOGS=m.APP/'logs';m.TMP=m.APP/'tmp'
  with sqlite3.connect(m.DB) as con:
   con.execute('CREATE TABLE downloads(id INTEGER PRIMARY KEY,created_at TEXT NOT NULL,source_host TEXT,media_type TEXT NOT NULL,title TEXT,filepath TEXT,format TEXT,preset TEXT,status TEXT NOT NULL,exit_code INTEGER,bytes INTEGER)')
   con.execute("INSERT INTO downloads(created_at,media_type,status,title) VALUES('2026-01-01','video','completed','old row')")
  m.init()
  with sqlite3.connect(m.DB) as con:
   row=con.execute('SELECT title FROM downloads WHERE id=1').fetchone()
   cols={r[1] for r in con.execute('PRAGMA table_info(downloads)')}
  assert row[0]=='old row' and {'url','quality','thumbnail','uploader','estimated_bytes','destination'}<=cols

def test_progress_parser():
 n=m.progress_line('ULT_PROGRESS:1024|2048|512|2|50.0%')
 assert n==1024

if __name__=='__main__':
 tests=[test_redaction,test_url_validation,test_size_estimates,test_additive_database_migration,test_progress_parser]
 for t in tests:t();print('PASS',t.__name__)
 print(f'{len(tests)} focused tests passed; no network/media download performed.')
