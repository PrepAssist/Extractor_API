import asyncio
import os
from dotenv import load_dotenv
load_dotenv()
from google import genai
from google.genai import types as genai_types

async def process_chunk():
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    client = genai.Client(api_key=api_key)
    
    try:
        response = client.models.generate_content(
            model='gemini-3.5-flash-lite',
            contents="Generate 2 UPSC MCQs.",
            config=genai_types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
                candidate_count=1
            )
        )
        print("Success:", response.text)
    except Exception as e:
        import traceback
        traceback.print_exc()

asyncio.run(process_chunk())
