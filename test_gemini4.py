import os
from pydantic import BaseModel
from google import genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
client = genai.Client(api_key=api_key)

try:
    response = client.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents="Generate 1 multiple choice question about science in JSON format as an array of objects.",
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            safety_settings=[
                types.SafetySetting(
                    category="HARM_CATEGORY_HATE_SPEECH",
                    threshold="BLOCK_NONE",
                )
            ]
        )
    )
    print("Quiz logic works without schema:")
    print(response.text)
except Exception as e:
    import traceback
    traceback.print_exc()
    print(f"Quiz error: {e}")
