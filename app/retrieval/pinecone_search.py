from app.pinecone.client import index


def search(

    vector,

    namespace,

    top_k=20

):

    return index.query(

        vector=vector,

        top_k=top_k,

        include_metadata=True,

        namespace=namespace

    )
