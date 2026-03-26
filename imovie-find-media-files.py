import glob
import os
import sqlite3

root_dir = '/Volumes/BACK1/imovie/imovie-libraries'
lib_bundle = f"{root_dir}/2014-q4.imovielibrary"

media_files = glob.glob(f"{lib_bundle}/*/Original Media/*")

print('media_files', media_files)
for file in media_files:
    print(f"Found artifact: {os.path.basename(file)}")

db_file_names = ['CurrentVersion.flexolibrary', 'CurrentVersion.imovieevent']
# find exact path of one of the db file names


def find_sqlite_file(bundle_path, candidates):
    # Check root-level candidates first, then search recursively in the bundle.
    for name in candidates:
        direct_path = os.path.join(bundle_path, name)
        if os.path.isfile(direct_path):
            return direct_path

    for name in candidates:
        matches = glob.glob(os.path.join(bundle_path, '**', name), recursive=True)
        for match in matches:
            if os.path.isfile(match):
                return match

    return None


sqlite_3_file = find_sqlite_file(lib_bundle, db_file_names)
print('sqlite_3_file', sqlite_3_file)

if not sqlite_3_file:
    print(f"No SQLite DB found in {lib_bundle} for {db_file_names}")
else:
    try:
        with sqlite3.connect(sqlite_3_file) as conn:
            cursor = conn.cursor()
            # Example query: list a few table names so you can inspect the schema.
            cursor.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name LIMIT 10;")
            tables = cursor.fetchall()
            print('tables', tables)
    except sqlite3.Error as error:
        print(f"Failed to query SQLite DB: {error}")

