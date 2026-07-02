def normalize_query(query: str):

    query = query.strip()

    query = " ".join(query.split())

    return query
