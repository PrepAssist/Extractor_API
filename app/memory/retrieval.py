from app.memory.conversation import history


def build_context(session_id):

    messages = history(session_id)

    context = ""

    for message in messages:

        context += f"{message.role}: {message.content}\n"

    return context
