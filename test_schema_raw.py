import os
import asyncio
from google import genai
from google.genai import types as genai_types

raw_schema = genai_types.Schema(
    type="ARRAY",
    items=genai_types.Schema(
        type="OBJECT",
        properties={
            "subject": genai_types.Schema(type="STRING"),
            "questionText": genai_types.Schema(type="STRING"),
            "options": genai_types.Schema(
                type="ARRAY",
                items=genai_types.Schema(
                    type="OBJECT",
                    properties={
                        "id": genai_types.Schema(type="STRING"),
                        "text": genai_types.Schema(type="STRING"),
                    },
                    required=["id", "text"]
                )
            ),
            "correctOptionId": genai_types.Schema(type="STRING"),
            "explanation": genai_types.Schema(type="STRING"),
        },
        required=["subject", "questionText", "options", "correctOptionId", "explanation"]
    )
)

async def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    print("Testing raw schema...")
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
