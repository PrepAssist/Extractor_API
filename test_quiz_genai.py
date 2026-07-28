import asyncio
from google import genai
from google.genai import types as genai_types
import os
import json

async def main():
    api_key = os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        print("Set GOOGLE_API_KEY")
        return
        
    client = genai.Client(api_key=api_key)
    try:
        response = await client.aio.models.generate_content(
            model='gemini-3.5-flash-lite',
            contents="hello",
            config=genai_types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
                candidate_count=1,
                system_instruction="You are a strict UPSC examiner. Extract EXACTLY 15 high-quality multiple choice questions. YOU MUST OUTPUT A VALID JSON ARRAY OF OBJECTS.",
                safety_settings=[
                    genai_types.SafetySetting(
                        category="HARM_CATEGORY_HATE_SPEECH",
                        threshold="BLOCK_NONE",
                    ),
                    genai_types.SafetySetting(
                        category="HARM_CATEGORY_HARASSMENT",
                        threshold="BLOCK_NONE",
                    ),
                    genai_types.SafetySetting(
                        category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                        threshold="BLOCK_NONE",
                    ),
                    genai_types.SafetySetting(
                        category="HARM_CATEGORY_DANGEROUS_CONTENT",
                        threshold="BLOCK_NONE",
                    ),
                ]
            )
        )
        print("Success!", response.text)
    except Exception as e:
        print("Error!", e)

asyncio.run(main())
