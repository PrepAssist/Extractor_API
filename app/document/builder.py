import uuid

from app.document.models import Document


def build_document(

    document_type,

    filename,

    pages,

    metadata,

    plain_text,

    markdown,

):

    return Document(

        document_id=str(uuid.uuid4()),

        document_type=document_type,

        filename=filename,

        pages=pages,

        metadata=metadata,

        plain_text=plain_text,

        markdown=markdown,

    )
