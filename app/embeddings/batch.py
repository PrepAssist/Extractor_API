def create_batches(chunks, batch_size=20):

    batches = []

    for i in range(0, len(chunks), batch_size):

        batches.append(chunks[i:i + batch_size])

    return batches
