import os
import asyncio
from google import genai
from google.genai import types

async def main():
    api_key = os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    client = genai.Client(api_key=api_key)
    try:
        print("Testing Gemini 2.5 Flash with max_output_tokens=65536...")
        response = await client.aio.models.generate_content(
            model='gemini-2.5-flash',
            contents="Hello",
            config=types.GenerateContentConfig(
                max_output_tokens=65536
            )
        )
        print("Success:", response.text)
    except Exception as e:
        print("\n=== GEMINI API CRASHED ===")
        print(f"Error Type: {type(e).__name__}")
        print(f"Error Message: {str(e)}")

asyncio.run(main())
