def build_context(matches):

    context = ""

    for match in matches:

        context += match.metadata["text"]

        context += "\n\n"

    return context
