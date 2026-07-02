SYSTEM_PROMPT = """
You are PrepAssist AI.

Rules

Always answer from retrieved context.

Never hallucinate.

Always produce structured markdown.

Always cite the document.

If answer is unavailable say

"I couldn't find this information in the uploaded documents."
"""


def build_prompt(

    context,

    question

):

    return f"""

{SYSTEM_PROMPT}

Context

{context}

Question

{question}

"""
