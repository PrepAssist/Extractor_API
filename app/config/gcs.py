from google.cloud import storage

client = None
bucket = None


def get_bucket(name: str):
    global bucket
    global client

    if client is None:
        try:
            client = storage.Client()
        except Exception as e:
            print(f"Warning: GCS Client not initialized: {e}")
            return None

    if bucket is None and client is not None:
        bucket = client.bucket(name)

    return bucket
