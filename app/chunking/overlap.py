def apply_overlap(chunks, overlap=1):

    if len(chunks) <= 1:
        return chunks

    overlapped = []

    for i, chunk in enumerate(chunks):

        if i == 0:
            overlapped.append(chunk)
            continue

        previous = chunks[i - 1]

        chunk["text"] = previous["text"][-300:] + "\n\n" + chunk["text"]

        overlapped.append(chunk)

    return overlapped
