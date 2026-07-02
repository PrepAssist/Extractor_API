def build_metadata(embedding):

    return {

        "documentId": embedding["document_id"],

        "text": embedding["text"],

        "heading": embedding["metadata"]["heading"],

        "page": embedding["metadata"]["page"],

        "tokens": embedding["metadata"]["tokens"]

    }
