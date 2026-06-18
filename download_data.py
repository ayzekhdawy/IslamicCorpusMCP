# -*- coding: utf-8 -*-
"""
download_data.py — kaynak veri setlerini data/ klasorune indirir.

Bu script SENIN makinende calisir (Claude'un calisma ortami internete cikamiyor).
Tek komutla calistir:

    pip install requests huggingface_hub
    python download_data.py

Indirilecekler:
  data/quran/    -> Kur'an metni + ceviriler (GitHub: rn0x/Quran-Data, AbdullahGhanem/quran-database)
  data/hadith/   -> Kutub-i Tis'a (GitHub: AhmedBaset/hadith-json, the_9_books)
  data/tafsir/   -> Tefsir parquet (HuggingFace: MohamedRashad/Quran-Tafseer)

Idempotent: var olan dosyalari atlar. Bittiğinde Claude'a "indi" de, gerisini o yapar.
"""

import io
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")

GITHUB_ZIPS = {
    # repo -> (indirilecek dallar sirasiyla denenecek, hedef alt klasor)
    "quran_data":     ("rn0x/Quran-Data",                ["main", "master"], "quran"),
    "quran_database": ("AbdullahGhanem/quran-database",  ["master", "main"], "quran"),
    "hadith_json":    ("AhmedBaset/hadith-json",         ["main", "master"], "hadith"),
}


def _req():
    try:
        import requests
        return requests
    except ImportError:
        sys.exit("Once: pip install requests huggingface_hub")


def download_github_zip(requests, repo, branches, subdir):
    dst = os.path.join(DATA, subdir, repo.split("/")[-1])
    if os.path.isdir(dst) and os.listdir(dst):
        print(f"  [atla] {repo} zaten var -> {dst}")
        return
    os.makedirs(dst, exist_ok=True)
    for br in branches:
        url = f"https://codeload.github.com/{repo}/zip/refs/heads/{br}"
        print(f"  indiriliyor: {url}")
        try:
            r = requests.get(url, timeout=120)
            if r.status_code != 200:
                print(f"    {br}: HTTP {r.status_code}, sonraki dal denenecek")
                continue
            z = zipfile.ZipFile(io.BytesIO(r.content))
            z.extractall(dst)
            print(f"    OK -> {dst}  ({len(r.content)//1024} KB, {len(z.namelist())} dosya)")
            return
        except Exception as e:
            print(f"    {br}: hata {e}")
    print(f"  !! {repo} indirilemedi (dal adlarini kontrol et).")


def download_tafsir():
    dst = os.path.join(DATA, "tafsir")
    os.makedirs(dst, exist_ok=True)
    if any(f.endswith(".parquet") for f in os.listdir(dst)) if os.path.isdir(dst) else False:
        print("  [atla] tefsir parquet zaten var")
        return
    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        sys.exit("Once: pip install huggingface_hub")
    print("  HuggingFace: MohamedRashad/Quran-Tafseer (parquet) indiriliyor...")
    snapshot_download(
        repo_id="MohamedRashad/Quran-Tafseer",
        repo_type="dataset",
        allow_patterns=["*.parquet", "*.json", "README*"],
        local_dir=dst,
    )
    print(f"    OK -> {dst}")


def main():
    os.makedirs(DATA, exist_ok=True)
    requests = _req()
    print("== GitHub kaynaklari ==")
    for key, (repo, branches, subdir) in GITHUB_ZIPS.items():
        download_github_zip(requests, repo, branches, subdir)
    print("== HuggingFace tefsir ==")
    download_tafsir()
    print("\nBitti. Indirilen agac:")
    for root, _dirs, files in os.walk(DATA):
        depth = root[len(DATA):].count(os.sep)
        if depth <= 2:
            print("  " + root.replace(HERE + os.sep, ""), f"({len(files)} dosya)")


if __name__ == "__main__":
    main()
