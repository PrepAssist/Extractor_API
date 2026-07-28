import json
import os
from dotenv import load_dotenv

from google import genai

from app.agents.router.models import RouterResult

from app.agents.router.prompt import ROUTER_PROMPT

load_dotenv()

client = genai.Client(
    api_key=os.getenv("GEMINI_API_KEY")
)


def classify(question: str) -> RouterResult:

    response = client.models.generate_content(

        model="gemini-3.5-flash-lite",

        contents=f"""

{ROUTER_PROMPT}

Question:

{question}

"""

    )

    # Clean potential markdown wrapping
    text = response.text.strip()
    if text.startswith("```json"):
        text = text[7:]
    if text.endswith("```"):
        text = text[:-3]
    text = text.strip()

    data = json.loads(text)

    return RouterResult(**data)
