import os
import asyncio
from google import genai
from google.genai import types as genai_types

raw_schema = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "subject": {"type": "string"},
            "questionText": {"type": "string"},
            "options": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "text": {"type": "string"}
                    },
                    "required": ["id", "text"]
                }
            },
            "correctOptionId": {"type": "string"},
            "explanation": {"type": "string"}
        },
        "required": ["subject", "questionText", "options", "correctOptionId", "explanation"]
    }
}

async def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    print("Testing dict schema...")
    response = await client.aio.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents="Generate 1 multiple choice question about gravity.",
        config=genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=raw_schema
        )
    )
    print(response.text)

asyncio.run(main())
