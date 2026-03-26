"""
_explore_sequence.py  (v2)
Explore the internal structure of iMovie sequence/project folders to find
where title and subtitle text data is stored.
"""
import os, sqlite3, plistlib, glob, sys

LIBS_ROOT = '/Volumes/BACK1/imovie/imovie-libraries'

test_libs = [
    '/Volumes/BACK1/imovie/imovie-libraries/2018-08-17-dji.imovielibrary',
    '/Volumes/BACK1/imovie/imovie-libraries/2019-07-09-zh.imovielibrary',
]

SKIP_DIRS = {'Original Media', 'Thumbnails', 'Render Files', 'Proxy Media'}

for test_lib in test_libs:
    if not os.path.exists(test_lib):
        print(f'NOT FOUND: {test_lib}', flush=True)
        continue

    print(f'\n{"="*70}', flush=True)
    print(f'Exploring: {os.path.basename(test_lib)}', flush=True)
    print(f'{"="*70}', flush=True)

    for root, dirs, files in os.walk(test_lib):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        level = root.replace(test_lib, '').count(os.sep)
        indent = '  ' * level
        print(f'{indent}{os.path.basename(root) or test_lib}/', flush=True)

        for fname in sorted(files):
            fpath = os.path.join(root, fname)
            try:
                size = os.path.getsize(fpath)
            except OSError:
                size = 0
            print(f'{indent}  {fname}  ({size:,} bytes)', flush=True)
            if size < 32:
                continue

            # Try as SQLite
            try:
                with sqlite3.connect(f'file:{fpath}?mode=ro', uri=True) as conn:
                    cur = conn.cursor()
                    cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
                    tables = [r[0] for r in cur.fetchall()]
                    if tables:
                        print(f'{indent}    [SQLite] tables: {tables}', flush=True)
                        for t in tables:
                            try:
                                cur.execute(f"PRAGMA table_info({t});")
                                cols = [r[1] for r in cur.fetchall()]
                                cur.execute(f"SELECT COUNT(*) FROM {t};")
                                cnt = cur.fetchone()[0]
                                print(f'{indent}      {t}: cols={cols}  rows={cnt}', flush=True)
                            except Exception as te:
                                print(f'{indent}      {t}: error={te}', flush=True)
            except Exception:
                pass

            # Try as plist
            try:
                with open(fpath, 'rb') as fp:
                    header = fp.read(8)
                if header[:6] == b'bplist' or header[:5] == b'<?xml':
                    with open(fpath, 'rb') as fp:
                        pl = plistlib.load(fp)
                    keys = list(pl.keys())[:8] if isinstance(pl, dict) else 'N/A'
                    print(f'{indent}    [plist/{type(pl).__name__}] keys={keys}', flush=True)
            except Exception:
                pass

            # Check for XML
            try:
                with open(fpath, 'rb') as fp:
                    header = fp.read(200)
                if b'<?xml' in header or b'<fcpxml' in header or b'imovie' in header.lower():
                    print(f'{indent}    [XML detected]', flush=True)
                    with open(fpath, 'r', errors='replace') as fp:
                        print(f'{indent}    {fp.read(300)!r}', flush=True)
            except Exception:
                pass
