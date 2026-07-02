from app.pinecone.client import index


def search_vectors(

    vector,

    namespace,

    top_k=10

):

    results = index.query(

        vector=vector,

        top_k=top_k,

        include_metadata=True,

        namespace=namespace

    )

    return results
