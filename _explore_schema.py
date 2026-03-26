"""
_explore_schema.py
Dump ALL tables / columns in the library DB, show row counts and sample
text from every non-blob column.  Also walk the sequence folder for
additional SQLite files and plist/XML files.
"""
import os, sqlite3, plistlib, glob, sys

LIBS_ROOT = '/Volumes/BACK1/imovie/imovie-libraries'
SKIP_DIRS = {'Original Media', 'Thumbnails', 'Render Files', 'Proxy Media'}

# pick the first library that has a DB
lib = None
for entry in sorted(os.listdir(LIBS_ROOT)):
    if entry.endswith('.imovielibrary'):
        candidate = os.path.join(LIBS_ROOT, entry)
        db = os.path.join(candidate, 'CurrentVersion.flexolibrary')
        if os.path.isfile(db):
            lib = candidate
            break

if not lib:
    sys.exit('No library found')

db = os.path.join(lib, 'CurrentVersion.flexolibrary')
print(f'Library : {os.path.basename(lib)}')
print(f'DB path : {db}')
print()

# ── 1. Dump all tables in the main DB ────────────────────────────────────────
with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as conn:
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")
    tables = [r[0] for r in cur.fetchall()]
    print(f'ALL TABLES ({len(tables)}): {tables}')
    print()

    for t in tables:
        cur.execute(f'PRAGMA table_info("{t}")')
        cols = [(r[1], r[2]) for r in cur.fetchall()]   # (name, type)
        cur.execute(f'SELECT COUNT(*) FROM "{t}"')
        cnt = cur.fetchone()[0]
        print(f'  {t}  ({cnt} rows)  cols: {[c[0] for c in cols]}')

        # Sample text from non-blob columns
        text_cols = [c[0] for c in cols
                     if 'BLOB' not in c[1].upper() and 'INT' not in c[1].upper()
                     and c[0] not in ('Z_PK', 'Z_ENT', 'Z_OPT')]
        if text_cols and cnt > 0:
            sel = ', '.join(f'"{c}"' for c in text_cols[:6])
            try:
                cur.execute(f'SELECT {sel} FROM "{t}" LIMIT 3')
                for row in cur.fetchall():
                    print(f'    sample: {dict(zip(text_cols[:6], row))}')
            except Exception as e:
                print(f'    (sample error: {e})')
        print()

# ── 2. Walk the sequence folder ───────────────────────────────────────────────
# Find the first FFSequenceRecord
with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as conn:
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute("""
        SELECT c.Z_PK, c.ZTYPE, c.ZIDENTIFIER,
               m.ZDICTIONARYDATA
        FROM ZCOLLECTION c
        LEFT JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
        WHERE c.ZTYPE = 'FFSequenceRecord'
        LIMIT 1
    """)
    seq_row = cur.fetchone()

if not seq_row:
    print('No FFSequenceRecord found')
    sys.exit(0)

# decode relative path from metadata blob
rel_path = ''
if seq_row['ZDICTIONARYDATA']:
    try:
        import plistlib
        blob = seq_row['ZDICTIONARYDATA']
        pl = plistlib.loads(blob)
        objects = pl.get('$objects', [])

        def resolve(uid):
            v = objects[uid.data]
            if isinstance(v, plistlib.UID):
                return resolve(v)
            return v

        root = resolve(pl['$top']['root'])
        if isinstance(root, dict):
            for ku, vu in zip(root.get('NS.keys', []), root.get('NS.objects', [])):
                k = resolve(ku)
                v = resolve(vu)
                if k == 'relativePath' and isinstance(v, str):
                    rel_path = v
    except Exception as e:
        print(f'metadata decode error: {e}')

seq_folder = os.path.join(lib, rel_path) if rel_path else ''
print(f'\n── Sequence folder: {seq_folder}')
print(f'   exists: {os.path.isdir(seq_folder)}')
print()

if not os.path.isdir(seq_folder):
    sys.exit(0)

# List all files in the sequence folder (recursively, skipping heavy dirs)
for root, dirs, files in os.walk(seq_folder):
    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
    for fname in sorted(files):
        if fname.startswith('.'):
            continue
        fpath = os.path.join(root, fname)
        size = os.path.getsize(fpath)
        rel = os.path.relpath(fpath, seq_folder)
        print(f'  {rel}  ({size:,} bytes)')

        # Try as SQLite
        if size >= 32:
            try:
                with sqlite3.connect(f'file:{fpath}?mode=ro', uri=True) as conn2:
                    cur2 = conn2.cursor()
                    cur2.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;")
                    tbls = [r[0] for r in cur2.fetchall()]
                    if tbls:
                        print(f'    [SQLite] tables: {tbls}')
                        for t in tbls:
                            cur2.execute(f'PRAGMA table_info("{t}")')
                            tcols = [(r[1], r[2]) for r in cur2.fetchall()]
                            cur2.execute(f'SELECT COUNT(*) FROM "{t}"')
                            tcnt = cur2.fetchone()[0]
                            print(f'      {t}: {tcnt} rows  cols={[c[0] for c in tcols]}')
                            # Sample text
                            txt_cols = [c[0] for c in tcols if 'BLOB' not in c[1].upper() and 'INT' not in c[1].upper()]
                            if txt_cols and tcnt > 0:
                                sel = ', '.join(f'"{c}"' for c in txt_cols[:5])
                                try:
                                    cur2.execute(f'SELECT {sel} FROM "{t}" LIMIT 2')
                                    for row in cur2.fetchall():
                                        print(f'        sample: {dict(zip(txt_cols[:5], row))}')
                                except Exception as e2:
                                    print(f'        (error: {e2})')
            except Exception:
                pass

        # Try as plist
        if size >= 8:
            try:
                with open(fpath, 'rb') as fp:
                    hdr = fp.read(8)
                if hdr[:6] == b'bplist' or b'<?xml' in hdr:
                    with open(fpath, 'rb') as fp:
                        pl = plistlib.load(fp)
                    keys = list(pl.keys())[:10] if isinstance(pl, dict) else type(pl).__name__
                    print(f'    [plist] type={type(pl).__name__}  keys/len={keys}')
            except Exception:
                pass

