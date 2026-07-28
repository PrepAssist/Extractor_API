from google import genai

import os
from dotenv import load_dotenv

load_dotenv()

_client = None

def get_client():
    global _client
    if _client is None:
        _client = genai.Client(api_key=os.getenv("GEMINI_API_KEY", ""))
    return _client

async def stream(

    model,

    prompt

):
    client = get_client()

    return client.models.generate_content_stream(

        model=model,

        contents=prompt

    )
