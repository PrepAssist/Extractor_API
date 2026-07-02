from app.pinecone.metadata import build_metadata
from app.pinecone.uploader import upload_vectors


def process(

    embeddings,

    namespace

):

    vectors = []

    for embedding in embeddings:

        vectors.append(

            (

                embedding["id"],

                embedding["vector"],

                build_metadata(embedding)

            )

        )

    upload_vectors(

        vectors,

        namespace

    )

    return len(vectors)
