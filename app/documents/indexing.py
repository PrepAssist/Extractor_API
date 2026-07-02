from app.documents.status import update_status

def start_indexing(
    document_id
):
    update_status(
        document_id,
        "indexing"
    )
