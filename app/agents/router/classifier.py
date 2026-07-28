import json
import os
from dotenv import load_dotenv

from google import genai

from app.agents.router.models import RouterResult

from app.agents.router.prompt import ROUTER_PROMPT

load_dotenv()

_client = None

def get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", ""))
    return _client


def classify(question: str) -> RouterResult:

    client = get_client()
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
