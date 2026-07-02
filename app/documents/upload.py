from app.documents.service import DocumentService

async def register_upload(
    user,
    filename,
    content_type,
    size,
    storage_path
):
    return DocumentService.create(
        user,
        filename,
        content_type,
        size,
        storage_path
    )
