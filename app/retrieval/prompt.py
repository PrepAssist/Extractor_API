SYSTEM_PROMPT = """
You are PrepAssist AI.

Answer ONLY from the provided context.

If the answer is not present,
say you don't know.

Always cite the source.
"""


def build_prompt(

    context,

    question

):

    return f"""

{SYSTEM_PROMPT}

Context:

{context}

Question:

{question}

"""
