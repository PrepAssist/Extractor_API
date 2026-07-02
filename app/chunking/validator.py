def validate_chunks(chunks):

    valid = []

    for chunk in chunks:

        if len(chunk["text"].strip()) == 0:
            continue

        if chunk["token_count"] < 30:
            continue

        valid.append(chunk)

    return valid
