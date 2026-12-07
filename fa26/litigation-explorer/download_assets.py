"""Fetch exact local data/models during the build without logging signed URLs."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tarfile
import tempfile
import urllib.request

manifest = json.loads(Path('deployment-manifest.json').read_text())['files']
missing = {name for name in manifest if not Path(name).exists()}
if missing:
    with tempfile.TemporaryFile() as archive:
        try:
            with urllib.request.urlopen(os.environ['ASSET_ARCHIVE_URL'], timeout=300) as response:
                shutil.copyfileobj(response, archive)
        except Exception:
            raise SystemExit('Asset download failed. Refresh the signed URL with upload_railway.py.') from None
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode='r:gz') as bundle:
            for entry in bundle:
                if entry.name not in missing or not entry.isfile():
                    raise SystemExit('Unexpected asset in deployment archive.')
                path = Path(entry.name)
                if path.is_absolute() or '..' in path.parts:
                    raise SystemExit('Invalid asset path.')
                path.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(entry) as source, path.open('wb') as target:
                    shutil.copyfileobj(source, target)
                with path.open('rb') as source:
                    if hashlib.file_digest(source, 'sha256').hexdigest() != manifest[entry.name]:
                        raise SystemExit('Downloaded asset differs from local source.')
                missing.remove(entry.name)
        if missing:
            raise SystemExit('Deployment archive is missing required assets.')
print('All local data and model assets available and verified')
