from app.firebase.storage import bucket

def upload_blob(
    local_path,
    destination
):
    blob = bucket.blob(destination)
    blob.upload_from_filename(local_path)
    return blob.public_url
