"""Pluggable artifact storage adapter (local disk default, S3/MinIO-ready)."""

import os
import shutil


class LocalStorageBackend:
    """Stores scan images and generated PDFs under a safe root directory."""

    def __init__(self, root_dir):
        self.root_dir = os.path.abspath(root_dir)
        os.makedirs(self.root_dir, exist_ok=True)

    def resolve(self, rel_or_abs_path):
        if not rel_or_abs_path:
            return None
        normalized = str(rel_or_abs_path).replace("\\", "/")
        candidate = (
            normalized
            if os.path.isabs(normalized)
            else os.path.join(self.root_dir, normalized)
        )
        abs_cand = os.path.abspath(candidate)
        try:
            if os.path.commonpath([abs_cand, self.root_dir]) == self.root_dir:
                return abs_cand
        except ValueError:
            return None
        return None

    def save_bytes(self, key, data):
        target = self.resolve(key)
        if not target:
            raise ValueError(f"Unsafe storage key: {key}")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "wb") as f:
            f.write(data)
        return target

    def save_file(self, key, src_path):
        target = self.resolve(key)
        if not target:
            raise ValueError(f"Unsafe storage key: {key}")
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copy2(src_path, target)
        return target

    def exists(self, key):
        target = self.resolve(key)
        return bool(target and os.path.isfile(target))

    def delete(self, key):
        target = self.resolve(key)
        if target and os.path.isfile(target):
            os.remove(target)
            return True
        return False


class S3StorageBackend:
    """S3 / MinIO storage backend (requires boto3 and S3_BUCKET env var)."""

    def __init__(self, bucket, prefix="respiguard/", endpoint_url=None, region_name=None):
        try:
            import boto3
        except ImportError as exc:
            raise RuntimeError("S3 storage requires boto3: pip install boto3") from exc
        self.bucket = bucket
        self.prefix = prefix.lstrip("/")
        self.client = boto3.client("s3", endpoint_url=endpoint_url, region_name=region_name)

    def _full_key(self, key):
        return f"{self.prefix}{str(key).lstrip('/')}"

    def save_bytes(self, key, data):
        fk = self._full_key(key)
        self.client.put_object(Bucket=self.bucket, Key=fk, Body=data)
        return f"s3://{self.bucket}/{fk}"

    def save_file(self, key, src_path):
        fk = self._full_key(key)
        self.client.upload_file(src_path, self.bucket, fk)
        return f"s3://{self.bucket}/{fk}"

    def exists(self, key):
        try:
            self.client.head_object(Bucket=self.bucket, Key=self._full_key(key))
            return True
        except Exception:
            return False

    def delete(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=self._full_key(key))
        return True


def get_storage_backend(local_root):
    mode = os.environ.get("STORAGE_BACKEND", "local").strip().lower()
    if mode == "s3":
        bucket = os.environ.get("S3_BUCKET")
        if not bucket:
            raise ValueError("S3_BUCKET must be set when STORAGE_BACKEND=s3")
        return S3StorageBackend(
            bucket=bucket,
            prefix=os.environ.get("S3_PREFIX", "respiguard/"),
            endpoint_url=os.environ.get("S3_ENDPOINT_URL"),
            region_name=os.environ.get("S3_REGION"),
        )
    return LocalStorageBackend(local_root)
