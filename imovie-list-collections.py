"""
imovie-list-collections.py  (v2 – with title/subtitle extraction)
──────────────────────────
Reads every *.imovielibrary bundle, opens its SQLite database
(CurrentVersion.flexolibrary or CurrentVersion.imovieevent),
and lists:
  • FFEventRecord  – source-media events
  • FFSequenceRecord – movie projects / sequences

For each collection it resolves the filesystem path and lists
the media files inside.  For FFSequenceRecord entries it also
extracts every title / subtitle text clip found in the project data.

Usage:
    python3 imovie-list-collections.py
"""

import glob
import os
import plistlib
import sqlite3

# ── configuration ────────────────────────────────────────────────────────────

IMOVIE_LIBS_ROOT = '/Volumes/BACK1/imovie/imovie-libraries'
DB_CANDIDATES    = ['CurrentVersion.flexolibrary', 'CurrentVersion.imovieevent']
MEDIA_EXTENSIONS = {'.mp4', '.mov', '.m4v', '.avi', '.mpg', '.mpeg',
                    '.jpg', '.jpeg', '.png', '.heic', '.gif', '.tif', '.tiff'}

# Folders that contain only raw assets – safe to skip when walking
_SKIP_DIRS = frozenset({'Original Media', 'Thumbnails', 'Render Files', 'Proxy Media'})



# ── NSKeyedArchiver decoder ───────────────────────────────────────────────────

def _resolve(uid, objects):
    """Follow a UID through the $objects list."""
    val = objects[uid.data]
    if isinstance(val, plistlib.UID):
        return _resolve(val, objects)
    return val


def decode_nka_root(blob: bytes) -> dict:
    """
    Decode an NSKeyedArchiver binary plist blob.
    Returns a plain dict of top-level key → value pairs.
    Nested NS.keys/NS.objects dicts are resolved one level deep.
    """
    pl      = plistlib.loads(blob)
    objects = pl['$objects']
    root    = _resolve(pl['$top']['root'], objects)

    if not isinstance(root, dict):
        return {}

    result = {}
    for k_uid, v_uid in zip(root.get('NS.keys', []), root.get('NS.objects', [])):
        k = _resolve(k_uid, objects)
        v = _resolve(v_uid, objects)
        if isinstance(v, dict) and 'NS.keys' in v:
            sub = {}
            for nk_uid, nv_uid in zip(v.get('NS.keys', []), v.get('NS.objects', [])):
                nk = _resolve(nk_uid, objects)
                nv = _resolve(nv_uid, objects)
                if isinstance(nk, str):
                    sub[nk] = nv
            result[k] = sub
        elif isinstance(v, plistlib.UID):
            result[k] = _resolve(v, objects)
        else:
            result[k] = v
    return result


# ── targeted title / subtitle extraction ─────────────────────────────────────
#
# iMovie stores title overlays as ZCOLLECTION rows with
#   ZTYPE = 'FFAnchoredGeneratorComponent'
# inside a 'CurrentVersion.imovieevent' SQLite file that lives *within* the
# sequence folder (often in a same-named sub-folder of that folder).
# The user's title text is in the 'displayName' field of the NSKeyedArchiver
# blob stored in ZCOLLECTIONMD.ZDICTIONARYDATA.
# Format of displayName: "<user_title_text> - <iMovie_template_name>"
# ─────────────────────────────────────────────────────────────────────────────

def _find_event_dbs(seq_folder: str) -> list[str]:
    """
    Recursively find all 'CurrentVersion.imovieevent' SQLite files inside
    *seq_folder*, skipping heavy asset directories.
    Backup variants (e.g. ' Backup.imovieevent') are excluded.
    """
    dbs = []
    for root, dirs, files in os.walk(seq_folder):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for fname in files:
            if fname == 'CurrentVersion.imovieevent':
                dbs.append(os.path.join(root, fname))
    return dbs


def _extract_titles_from_event_db(db_path: str) -> list[str]:
    """
    Open one CurrentVersion.imovieevent SQLite file and return the
    'displayName' value from every FFAnchoredGeneratorComponent record.

    These generator components represent title / subtitle overlays placed
    on the sequence timeline by the user.

    Returns strings in the format "<user_title_text> - <template_name>".
    Pure Gap generators (FFAnchoredGapGeneratorComponent) are automatically
    excluded because only FFAnchoredGeneratorComponent is queried.
    """
    results: list[str] = []
    try:
        with sqlite3.connect(f'file:{db_path}?mode=ro', uri=True) as conn:
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()

            # Verify this DB has the expected schema
            cur.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='ZCOLLECTION'")
            if not cur.fetchone():
                return results

            cur.execute("""
                SELECT c.Z_PK,
                       m.ZDICTIONARYDATA
                FROM   ZCOLLECTION c
                JOIN   ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
                WHERE  c.ZTYPE = 'FFAnchoredGeneratorComponent'
                  AND  m.ZDICTIONARYDATA IS NOT NULL
                ORDER  BY c.Z_PK
            """)
            for row in cur.fetchall():
                blob = row['ZDICTIONARYDATA']
                if not blob:
                    continue
                try:
                    decoded     = decode_nka_root(blob)
                    display_name = decoded.get('displayName', '')
                    if isinstance(display_name, str) and display_name.strip():
                        results.append(display_name.strip())
                except Exception:
                    pass

    except Exception:
        pass
    return list(dict.fromkeys(results))   # deduplicate, preserve insertion order


def extract_titles_from_sequence(seq_folder: str) -> list[str]:
    """
    Collect all title / subtitle text for one FFSequenceRecord.

    Walks *seq_folder* for 'CurrentVersion.imovieevent' files, then
    for each queries FFAnchoredGeneratorComponent rows and decodes their
    displayName metadata field.

    Returns a deduplicated list of strings in the format
    "<user_title_text> - <iMovie_template_name>".
    """
    if not seq_folder or not os.path.isdir(seq_folder):
        return []

    all_titles: list[str] = []
    for db_path in _find_event_dbs(seq_folder):
        all_titles.extend(_extract_titles_from_event_db(db_path))

    return list(dict.fromkeys(all_titles))


# ── helpers ───────────────────────────────────────────────────────────────────

def find_db(bundle_path: str) -> str | None:
    """Return path of the first found SQLite DB inside a library bundle."""
    for name in DB_CANDIDATES:
        p = os.path.join(bundle_path, name)
        if os.path.isfile(p):
            return p
    for name in DB_CANDIDATES:
        matches = glob.glob(os.path.join(bundle_path, '**', name), recursive=True)
        if matches:
            return matches[0]
    return None


def list_media(folder: str) -> list[str]:
    """Return all media files inside a folder (recursively)."""
    media = []
    for root, _, files in os.walk(folder):
        for f in files:
            if os.path.splitext(f)[1].lower() in MEDIA_EXTENSIONS:
                media.append(os.path.join(root, f))
    return sorted(media)


def _bool_flag(val) -> bool:
    """NSKeyedArchiver booleans: YES = 1 or -1, NO = 0."""
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val != 0
    return False


# ── main ──────────────────────────────────────────────────────────────────────

def query_library(lib_bundle: str) -> list[dict]:
    """
    Open the SQLite DB for one library bundle and return a list of collection
    dicts with keys:
        pk, type, identifier, relative_path, fs_path, is_hidden,
        item_identifier, media_files, titles
    """
    db_path = find_db(lib_bundle)
    if not db_path:
        print(f'  ⚠  No SQLite DB found in {lib_bundle}')
        return []

    collections = []
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()
        cur.execute("""
            SELECT c.Z_PK        AS pk,
                   c.ZTYPE       AS type,
                   c.ZIDENTIFIER AS identifier,
                   c.ZFLAGS      AS flags,
                   m.ZDICTIONARYDATA AS blob
            FROM   ZCOLLECTION c
            LEFT JOIN ZCOLLECTIONMD m ON m.Z_PK = c.ZMETADATA
            WHERE  c.ZTYPE IN ('FFEventRecord', 'FFSequenceRecord')
            ORDER  BY c.Z_PK;
        """)
        for row in cur.fetchall():
            meta = {}
            if row['blob']:
                try:
                    meta = decode_nka_root(row['blob'])
                except Exception as e:
                    meta = {'_error': str(e)}

            rel_path  = meta.get('relativePath', '')
            rel_path  = rel_path if isinstance(rel_path, str) else ''
            is_hidden = _bool_flag(meta.get('isHiddenEvent', 0))

            # item UUID stored inside the metadata sub-dict
            md_sub        = meta.get('metadata', {})
            item_id       = (md_sub.get('FFLibraryItem.identifier', '')
                             if isinstance(md_sub, dict) else '')

            fs_path        = os.path.join(lib_bundle, rel_path) if rel_path else ''
            original_media = os.path.join(fs_path, 'Original Media') if fs_path else ''
            media_files    = list_media(original_media) if os.path.isdir(original_media) else []

            # ── title/subtitle extraction (sequences only) ────────────────
            titles: list[str] = []
            if row['type'] == 'FFSequenceRecord':
                titles = extract_titles_from_sequence(fs_path)

            collections.append(dict(
                pk            = row['pk'],
                type          = row['type'],
                identifier    = row['identifier'] or '',
                relative_path = rel_path,
                fs_path       = fs_path,
                fs_exists     = os.path.isdir(fs_path) if fs_path else False,
                is_hidden     = is_hidden,
                item_id       = item_id,
                media_files   = media_files,
                titles        = titles,
            ))
    return collections


def main():
    lib_bundles = sorted(glob.glob(os.path.join(IMOVIE_LIBS_ROOT, '*.imovielibrary')))
    if not lib_bundles:
        print(f'No .imovielibrary bundles found under {IMOVIE_LIBS_ROOT}')
        return

    for lib_bundle in lib_bundles:
        lib_name = os.path.basename(lib_bundle)
        print(f'\n{"═"*80}')
        print(f'  Library: {lib_name}')
        print(f'{"═"*80}')

        collections = query_library(lib_bundle)
        if not collections:
            print('  (no FFEventRecord / FFSequenceRecord found)')
            continue

        for c in collections:
            hidden_tag = ' [HIDDEN]' if c['is_hidden'] else ''
            exist_tag  = '✓' if c['fs_exists'] else '✗'
            print(f"\n  [{c['type']}]  pk={c['pk']}{hidden_tag}")
            print(f"    identifier   : {c['identifier'] or '—'}")
            print(f"    item_id      : {c['item_id'] or '—'}")
            print(f"    relative_path: {c['relative_path'] or '—'}")
            print(f"    fs_path      : {c['fs_path'] or '—'}  {exist_tag}")

            # ── media files ───────────────────────────────────────────────
            print(f"    media files  : {len(c['media_files'])}")
            for f in c['media_files'][:8]:
                print(f"      📎 {os.path.relpath(f, c['fs_path'])}")
            if len(c['media_files']) > 8:
                print(f"      … and {len(c['media_files']) - 8} more")

            # ── titles / subtitles (sequences only) ───────────────────────
            if c['type'] == 'FFSequenceRecord':
                if c['titles']:
                    print(f"    titles/subtitles ({len(c['titles'])}):")
                    for raw in c['titles']:
                        # displayName format: "<user_title> - <iMovie_template>"
                        if ' - ' in raw:
                            user_text, _, template = raw.partition(' - ')
                            print(f"      🎬 {user_text.strip()}  [{template.strip()}]")
                        else:
                            print(f"      🎬 {raw}")
                else:
                    print(f"    titles/subtitles : (none found)")


if __name__ == '__main__':
    main()

