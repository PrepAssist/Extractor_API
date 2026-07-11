from firebase_admin import storage
from app.firebase.admin import get_firebase_app
from app.observability.logger import logger

_bucket = None

def get_bucket():
    global _bucket
    if _bucket is not None:
        return _bucket
    try:
        get_firebase_app()
        _bucket = storage.bucket()
        if _bucket is None:
            raise RuntimeError("Firebase storage bucket is None — FIREBASE_STORAGE_BUCKET env var is missing or Firebase failed to initialize.")
    except Exception as e:
        logger.error(f"Firebase Storage bucket initialization failed: {e}")
        raise RuntimeError(
            "Cloud Storage is not available. Please ensure FIREBASE_STORAGE_BUCKET and "
            "FIREBASE_SERVICE_ACCOUNT_JSON environment variables are set in Cloud Run."
        ) from e
    return _bucket


def upload_blob(local_path, destination):
    bucket = get_bucket()
    blob = bucket.blob(destination)
    blob.upload_from_filename(local_path)
    blob.make_public()
    return blob.public_url
