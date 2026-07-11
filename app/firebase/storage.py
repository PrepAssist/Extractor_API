import logging
from firebase_admin import storage
from app.firebase.admin import get_firebase_app

logger = logging.getLogger("PrepAssist")

_bucket = None

def get_bucket():
    global _bucket
    if _bucket is not None:
        return _bucket
    try:
        get_firebase_app()
        _bucket = storage.bucket()
        if _bucket is None:
            raise RuntimeError("Firebase storage bucket is None — FIREBASE_STORAGE_BUCKET env var may be missing.")
    except Exception as e:
        logger.error(f"Firebase Storage bucket initialization failed: {e}")
        raise RuntimeError(
            "Cloud Storage is not available. Ensure FIREBASE_STORAGE_BUCKET and "
            "FIREBASE_SERVICE_ACCOUNT_JSON are set in Cloud Run."
        ) from e
    return _bucket


# Keep 'bucket' as a callable property for backwards compat with __init__.py
class _BucketProxy:
    def __getattr__(self, name):
        return getattr(get_bucket(), name)

bucket = _BucketProxy()


def upload_blob(local_path, destination):
    b = get_bucket()
    blob = b.blob(destination)
    blob.upload_from_filename(local_path)
    blob.make_public()
    return blob.public_url
