"""Upload a full prepared package using a private Railway bucket for data and models.

Requires boto3 and a signed-in Railway CLI. Link the prepared folder first.
Credentials and temporary signed URLs are kept out of files and command output.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import shutil
import tempfile
import tarfile
import boto3
from botocore.config import Config
from boto3.s3.transfer import TransferConfig


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=Path)
    parser.add_argument("--bucket", default="municipal-explorer-assets")
    parser.add_argument("--service", default="municipal-explorer")
    args = parser.parse_args()
    directory = args.package.resolve()
    manifest = json.loads((directory / "deployment-manifest.json").read_text())
    assets = [name for name in manifest["files"] if name.endswith((".sqlite", ".npz", ".geojson")) or name.startswith(("models/", "maps/"))]
    source = Path(tempfile.mkdtemp(prefix="municipal-explorer-assets-")) / "assets.tar.gz"
    print("Packaging all data and models", flush=True)
    with tarfile.open(source, "w:gz", compresslevel=1) as archive:
        for name in assets:
            with (directory / name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != manifest["files"][name]:
                    raise SystemExit("An asset changed after package preparation.")
            archive.add(directory / name, arcname=name, recursive=False)
    with source.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    result = subprocess.run(["railway", "bucket", "credentials", "--bucket", args.bucket, "--json"], cwd=directory, capture_output=True, text=True, check=True)
    credentials = json.loads(result.stdout)
    s3 = boto3.client("s3", endpoint_url=credentials["endpoint"], region_name=credentials["region"], aws_access_key_id=credentials["accessKeyId"], aws_secret_access_key=credentials["secretAccessKey"], config=Config(signature_version="s3v4", s3={"addressing_style": ("virtual" if credentials["urlStyle"].startswith("virtual") else "path")}))
    key = f"assets/{digest}.tar.gz"
    print("Uploading all exact data and model assets to private Railway storage", flush=True)
    s3.upload_file(str(source), credentials["bucketName"], key, Config=TransferConfig(multipart_chunksize=16 * 1024 * 1024), ExtraArgs={"Metadata": {"sha256": digest}})
    url = s3.generate_presigned_url("get_object", Params={"Bucket": credentials["bucketName"], "Key": key}, ExpiresIn=86400)
    result = subprocess.run(["railway", "variable", "set", "ASSET_ARCHIVE_URL", "--stdin", "--skip-deploys", "--service", args.service], input=url, cwd=directory, capture_output=True, text=True)
    if result.returncode:
        raise SystemExit("Could not set the temporary asset download URL.")
    print("Assets uploaded; deploying complete app", flush=True)
    # Do not rely on gitignore handling outside a Git checkout. Build an
    # explicit upload tree; the image fetches hash-verified assets from S3.
    upload = Path(tempfile.mkdtemp(prefix="municipal-explorer-upload-"))
    for name in [*manifest["files"], "deployment-manifest.json"]:
        if name in assets:
            continue
        target = upload / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(directory / name, target)
    subprocess.run(["railway", "up", str(upload), "--path-as-root", "--service", args.service, "--detach"], cwd=directory, check=True)


if __name__ == "__main__":
    main()
