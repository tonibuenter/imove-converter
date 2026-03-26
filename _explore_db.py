import sqlite3, plistlib

db = '/Volumes/BACK1/imovie/imovie-libraries/2019-07-09-zh.imovielibrary/CurrentVersion.flexolibrary'

with sqlite3.connect(db) as conn:
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    print('=== ALL ZCOLLECTION rows ===')
    cur.execute("SELECT * FROM ZCOLLECTION ORDER BY Z_PK;")
    for row in cur.fetchall():
        print(dict(row))

    print('\n=== Z_3CHILDCOLLECTIONS (with type names) ===')
    cur.execute("""
        SELECT p.Z_PK as parent_pk, p.ZTYPE as parent_type, p.ZNAME as parent_name,
               c.Z_PK as child_pk,  c.ZTYPE as child_type,  c.ZNAME as child_name,
               c.ZIDENTIFIER as child_id
        FROM Z_3CHILDCOLLECTIONS rel
        JOIN ZCOLLECTION p ON p.Z_PK = rel.Z_3PARENTCOLLECTIONS
        JOIN ZCOLLECTION c ON c.Z_PK = rel.Z_3CHILDCOLLECTIONS
        ORDER BY parent_pk, child_pk;
    """)
    for row in cur.fetchall():
        print(dict(row))

    print('\n=== ZCOLLECTIONMD decoded ===')
    cur.execute("SELECT Z_PK, ZCOLLECTION, ZDICTIONARYDATA FROM ZCOLLECTIONMD ORDER BY Z_PK;")
    for row in cur.fetchall():
        print(f'\n--- MD Z_PK={row["Z_PK"]}  ZCOLLECTION={row["ZCOLLECTION"]} ---')
        blob = row['ZDICTIONARYDATA']
        if not blob:
            continue
        try:
            pl = plistlib.loads(blob)
        except Exception as e:
            print(f'  plist decode error: {e}')
            continue
        if not isinstance(pl, dict):
            print(f'  type={type(pl).__name__}  value={str(pl)[:200]}')
            continue
        for k, v in pl.items():
            if isinstance(v, (str, int, float, bool)):
                print(f'  {k}: {v}')
            elif isinstance(v, bytes):
                try:
                    nested = plistlib.loads(v)
                    print(f'  {k}: (nested plist/{type(nested).__name__})')
                    if isinstance(nested, dict):
                        for nk, nv in nested.items():
                            if isinstance(nv, (str, int, float, bool)):
                                print(f'    {nk}: {nv}')
                except Exception:
                    print(f'  {k}: <bytes len={len(v)}>')
            else:
                print(f'  {k}: {type(v).__name__} = {str(v)[:120]}')

