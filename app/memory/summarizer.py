from app.memory.conversation import history


def summarize(session_id):

    messages = history(session_id)

    text = ""

    for item in messages:

        text += f"{item.role}: {item.content}\n"

    return text

# Later this will use Gemini to compress long conversations.
