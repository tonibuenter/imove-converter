"""
_explore_titles.py
Deep dive: open the CurrentVersion.imovieevent in the sequence folder,
list all ZCOLLECTION ZTYPE values, then decode ZCOLLECTIONMD blobs
for any that look like title/generator clips.
"""
import os, sqlite3, plistlib, json, sys, re

LIBS_ROOT = '/Volumes/BACK1/imovie/imovie-libraries'
SKIP_DIRS = {'Original Media', 'Thumbnails', 'Render Files', 'Proxy Media', 'Analysis Files', 'Shared Items'}

# ── NSKeyedArchiver helpers ───────────────────────────────────────────────────

def resolve(uid, objects):
    v = objects[uid.data]
    if isinstance(v, plistlib.UID):
        return resolve(v, objects)
    return v


def deep_extract_strings(blob: bytes):
    """Return all strings from an NSKeyedArchiver blob, tagged with context."""
    results = []
    try:
        pl = plistlib.loads(blob)
        if not isinstance(pl, dict) or '$objects' not in pl:
            return results
        objects = pl['$objects']

        def walk(obj, path=''):
            if isinstance(obj, str):
                results.append((path, obj))
            elif isinstance(obj, dict):
                for k, v in obj.items():
                    walk(v, f'{path}.{k}' if path else str(k))
            elif isinstance(obj, list):
                for i, item in enumerate(obj):
                    walk(item, f'{path}[{i}]')
            elif isinstance(obj, plistlib.UID):
                walk(resolve(obj, objects), path)

        root = resolve(pl['$top']['root'], objects)
        walk(root, 'root')
    except Exception as e:
        results.append(('__error__', str(e)))
    return results


def flat_decode(blob: bytes) -> dict:
    """Decode a NSKeyedArchiver root dict one level deep."""
    result = {}
    try:
        pl = plistlib.loads(blob)
        objects = pl['$objects']
        root = resolve(pl['$top']['root'], objects)
        if not isinstance(root, dict):
            return {'_raw': str(root)[:200]}
        for ku, vu in zip(root.get('NS.keys', []), root.get('NS.objects', [])):
            k = resolve(ku, objects)
            v = resolve(vu, objects)
            if isinstance(v, dict) and 'NS.keys' in v:
                sub = {}
                for nk, nv in zip(v.get('NS.keys', []), v.get('NS.objects', [])):
                    sub[resolve(nk, objects)] = resolve(nv, objects)
                result[k] = sub
            elif isinstance(v, plistlib.UID):
                result[k] = resolve(v, objects)
            else:
                result[k] = v
    except Exception as e:
        result['_error'] = str(e)
    return result


# ── find all imovieevent DBs in a library ────────────────────────────────────

def find_event_dbs(lib_bundle):
    dbs = []
    for root, dirs, files in os.walk(lib_bundle):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in files:
            if f.endswith('.imovieevent'):
                dbs.append(os.path.join(root, f))
    return sorted(dbs)


# ── explore one imovieevent DB ────────────────────────────────────────────────

def explore_event_db(db_path):
    print(f'\n{"─"*70}')
    print(f'EVENT DB: {db_path}')
    print(f'{"─"*70}')

    with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # All distinct ZTYPEs
        cur.execute("SELECT ZTYPE, COUNT(*) cnt FROM ZCOLLECTION GROUP BY ZTYPE ORDER BY cnt DESC")
        types = cur.fetchall()
        print('\nZCOLLECTION ZTYPE counts:')
        for row in types:
            print(f'  {row["ZTYPE"]:50s}  {row["cnt"]:5d}')

        # Look for anything with TITLE / GENERATOR / TEXT / OVERLAY in ZTYPE or ZNAME
        cur.execute("""
            SELECT c.Z_PK, c.ZTYPE, c.ZNAME, c.ZIDENTIFIER, m.ZDICTIONARYDATA
            FROM ZCOLLECTION c
            LEFT JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
            WHERE UPPER(COALESCE(c.ZTYPE,'')) LIKE '%TITLE%'
               OR UPPER(COALESCE(c.ZTYPE,'')) LIKE '%GENERATOR%'
               OR UPPER(COALESCE(c.ZTYPE,'')) LIKE '%TEXT%'
               OR UPPER(COALESCE(c.ZTYPE,'')) LIKE '%CAPTION%'
               OR UPPER(COALESCE(c.ZTYPE,'')) LIKE '%OVERLAY%'
               OR UPPER(COALESCE(c.ZNAME,'')) LIKE '%TITLE%'
               OR UPPER(COALESCE(c.ZNAME,'')) LIKE '%TEXT%'
            ORDER BY c.Z_PK
        """)
        title_rows = cur.fetchall()
        print(f'\nRows matching title/generator/text keywords: {len(title_rows)}')
        for row in title_rows[:20]:
            print(f'\n  Z_PK={row["Z_PK"]}  ZTYPE={row["ZTYPE"]}  ZNAME={row["ZNAME"]}')
            if row['ZDICTIONARYDATA']:
                decoded = flat_decode(row['ZDICTIONARYDATA'])
                for k, v in decoded.items():
                    print(f'    {k}: {str(v)[:100]}')

        # Decode ALL ZCOLLECTIONMD blobs and show keys/values
        print('\n\n── First 10 decoded ZCOLLECTIONMD entries ──')
        cur.execute("""
            SELECT c.Z_PK, c.ZTYPE, c.ZNAME, m.ZDICTIONARYDATA
            FROM ZCOLLECTION c
            JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
            WHERE m.ZDICTIONARYDATA IS NOT NULL
            LIMIT 10
        """)
        for row in cur.fetchall():
            print(f'\n  [Z_PK={row["Z_PK"]} ZTYPE={row["ZTYPE"]} ZNAME={row["ZNAME"]}]')
            decoded = flat_decode(row['ZDICTIONARYDATA'])
            for k, v in decoded.items():
                vstr = str(v)[:120]
                print(f'    {k}: {vstr}')

        # Specifically look at sequenceInfo nodes
        print('\n\n── sequenceInfo nodes ──')
        cur.execute("""
            SELECT c.Z_PK, c.ZTYPE, c.ZNAME, m.ZDICTIONARYDATA
            FROM ZCOLLECTION c
            LEFT JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
            WHERE c.ZNAME = 'sequenceInfo'
            LIMIT 5
        """)
        for row in cur.fetchall():
            print(f'\n  sequenceInfo Z_PK={row["Z_PK"]}')
            if row['ZDICTIONARYDATA']:
                strings = deep_extract_strings(row['ZDICTIONARYDATA'])
                for path, val in strings[:30]:
                    print(f'    [{path}] = {val!r}')

        # Look at FFAnchoredClip nodes
        print('\n\n── FFAnchoredClip nodes (first 5) ──')
        cur.execute("""
            SELECT c.Z_PK, c.ZTYPE, c.ZNAME, c.ZIDENTIFIER, m.ZDICTIONARYDATA
            FROM ZCOLLECTION c
            LEFT JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
            WHERE c.ZTYPE = 'FFAnchoredClip'
            LIMIT 5
        """)
        for row in cur.fetchall():
            print(f'\n  FFAnchoredClip Z_PK={row["Z_PK"]} ZNAME={row["ZNAME"]} id={row["ZIDENTIFIER"]}')
            if row['ZDICTIONARYDATA']:
                decoded = flat_decode(row['ZDICTIONARYDATA'])
                for k, v in decoded.items():
                    print(f'    {k}: {str(v)[:100]}')
            else:
                print('    (no metadata blob)')


# ── main ──────────────────────────────────────────────────────────────────────

# Use the library with actual titles (first one with sequences)
libs = sorted([
    os.path.join(LIBS_ROOT, d)
    for d in os.listdir(LIBS_ROOT)
    if d.endswith('.imovielibrary')
])

explored = 0
for lib in libs:
    event_dbs = find_event_dbs(lib)
    if not event_dbs:
        continue

    # Look for the largest event DB (most likely to have sequence data)
    biggest = max(event_dbs, key=lambda p: os.path.getsize(p))
    explore_event_db(biggest)
    explored += 1
    if explored >= 3:
        break

