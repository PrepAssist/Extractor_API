MAX_TOKENS = 8000


def validate_chunk(chunk):

    if chunk["token_count"] == 0:
        return False

    if chunk["token_count"] > MAX_TOKENS:
        return False

    return True
