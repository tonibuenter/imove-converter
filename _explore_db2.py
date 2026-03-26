"""
Deep decode of ZCOLLECTIONMD NSKeyedArchiver blobs to extract relativePath and names.
"""
import sqlite3, plistlib, os, glob

DB = '/Volumes/BACK1/imovie/imovie-libraries/2019-07-09-zh.imovielibrary/CurrentVersion.flexolibrary'
LIB_BUNDLE = '/Volumes/BACK1/imovie/imovie-libraries/2019-07-09-zh.imovielibrary'


# ── simple NSKeyedArchiver resolver ─────────────────────────────────────────

def resolve(uid, objects):
    """Follow a UID reference through the $objects list."""
    val = objects[uid.data]
    if isinstance(val, plistlib.UID):
        return resolve(val, objects)
    return val


def decode_nskeyedarchiver(blob):
    """Return a plain dict of the top-level root object in an NSKeyedArchiver blob."""
    pl = plistlib.loads(blob)
    objects = pl['$objects']
    top_uid = pl['$top']['root']
    root = resolve(top_uid, objects)
    if not isinstance(root, dict):
        return {}

    # Extract NS.keys / NS.objects pairs
    keys_uids = root.get('NS.keys', [])
    vals_uids = root.get('NS.objects', [])
    result = {}
    for k_uid, v_uid in zip(keys_uids, vals_uids):
        k = resolve(k_uid, objects)
        v = resolve(v_uid, objects)
        # Recurse one level into nested dicts
        if isinstance(v, dict) and 'NS.keys' in v:
            nested_keys = v.get('NS.keys', [])
            nested_vals = v.get('NS.objects', [])
            sub = {}
            for nk_uid, nv_uid in zip(nested_keys, nested_vals):
                nk = resolve(nk_uid, objects)
                nv = resolve(nv_uid, objects)
                if isinstance(nk, str):
                    sub[nk] = nv
            result[k] = sub
        elif isinstance(v, plistlib.UID):
            result[k] = resolve(v, objects)
        else:
            result[k] = v
    # Also pick up any plain string values stored directly (non-NS.keys dicts)
    for k, v in root.items():
        if k in ('NS.keys', 'NS.objects', '$class'):
            continue
        rk = resolve(plistlib.UID(0), objects) if isinstance(k, plistlib.UID) else k
        result[rk] = v
    return result


# ── query ────────────────────────────────────────────────────────────────────

with sqlite3.connect(DB) as conn:
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # Join collection with its metadata
    cur.execute("""
        SELECT c.Z_PK, c.ZTYPE, c.ZIDENTIFIER, c.ZFLAGS,
               m.ZDICTIONARYDATA
        FROM   ZCOLLECTION c
        LEFT JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
        WHERE  c.ZTYPE IN ('FFEventRecord', 'FFSequenceRecord', 'FFLibrary', 'FFLibraryFolderPrivate')
        ORDER  BY c.Z_PK;
    """)
    rows = cur.fetchall()

print(f"\n{'PK':>4}  {'TYPE':<28}  {'relativePath':<40}  {'name / extra'}")
print('-' * 110)

for row in rows:
    meta = {}
    if row['ZDICTIONARYDATA']:
        try:
            meta = decode_nskeyedarchiver(row['ZDICTIONARYDATA'])
        except Exception as e:
            meta = {'_decode_error': str(e)}

    # Debug: show all decoded keys/values
    print(f"\n  [debug Z_PK={row['Z_PK']} {row['ZTYPE']}]")
    for k, v in meta.items():
        print(f"    {k!r}: {type(v).__name__} = {str(v)[:120]}")

    rel_path_raw = meta.get('relativePath', '')
    rel_path = rel_path_raw if isinstance(rel_path_raw, str) else ''

    # Scan all string values for anything that looks like a name / path
    extra_strings = {k: v for k, v in meta.items()
                     if isinstance(v, str) and k not in ('relativePath',)}

    fs_path = os.path.join(LIB_BUNDLE, rel_path) if rel_path else ''
    exists  = '✓' if fs_path and os.path.exists(fs_path) else ('?' if not fs_path else '✗')

    print(f"{row['Z_PK']:>4}  {row['ZTYPE']:<28}  {rel_path or '—':<40}  {exists}  {extra_strings}")

    # List media files when a valid path is found
    if fs_path and os.path.isdir(fs_path):
        media = (glob.glob(os.path.join(fs_path, 'Original Media', '*')) or
                 glob.glob(os.path.join(fs_path, '**', 'Original Media', '*'), recursive=True))
        for f in media[:5]:
            print(f"        📎 {os.path.basename(f)}")
        if len(media) > 5:
            print(f"        … and {len(media)-5} more")

