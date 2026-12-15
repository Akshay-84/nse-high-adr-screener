"""Restore recent unexpired GitHub Actions artifact when Actions cache is absent."""
import io, os, zipfile
from pathlib import Path
import requests

TARGET=Path(__file__).resolve().parent/"data"
TOKEN=os.environ.get("GITHUB_TOKEN","")
REPO=os.environ.get("GITHUB_REPOSITORY","")

def restore():
    if (TARGET/"market.sqlite").exists():
        print("SQLite database restored from cache")
        return
    if not TOKEN or not REPO:
        print("No repository token, starting new backfill")
        return
    headers={"Authorization":f"Bearer {TOKEN}","Accept":"application/vnd.github+json"}
    try:
        r=requests.get(f"https://api.github.com/repos/{REPO}/actions/artifacts",params={"name":"adr-results","per_page":30},headers=headers,timeout=30)
        r.raise_for_status()
        for a in r.json().get("artifacts",[]):
            if a.get("expired"): continue
            try:
                download=requests.get(a["archive_download_url"],headers=headers,timeout=120)
                download.raise_for_status()
                with zipfile.ZipFile(io.BytesIO(download.content)) as z:
                    for name in z.namelist():
                        if Path(name).name in {"market.sqlite","universe.csv","results.csv","watchlist.csv"}:
                            TARGET.mkdir(exist_ok=True)
                            (TARGET/Path(name).name).write_bytes(z.read(name))
                if (TARGET/"market.sqlite").exists():
                    print(f"Recovered market data from artifact {a['id']}")
                    return
            except Exception as e:
                print(f"Artifact {a.get('id')} unavailable: {e}")
    except Exception as e: print(f"Artifact recovery failed: {e}")
    print("Starting new historical backfill")

if __name__=="__main__":restore()
