import os
import glob

root_dir='/Volumes/BACK1/imovie/imovie-libraries'
lib_bundle=f"{root_dir}/2019-07-09-zh.imovielibrary"

media_files = glob.glob(f"{lib_bundle}/*/Original Media/*")

print('media_files', media_files)
for file in media_files:
    print(f"Found artifact: {os.path.basename(file)}")
