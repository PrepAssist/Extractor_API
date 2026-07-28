import os
from google import genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
client = genai.Client(api_key=api_key)

try:
    response = client.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents="Hello",
        config=types.GenerateContentConfig(
            response_mime_type="application/json"
        )
    )
    print("Evaluate logic works")
except Exception as e:
    print(f"Evaluate error: {e}")

try:
    response = client.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents="Hello",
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
    print("Quiz logic works")
except Exception as e:
    print(f"Quiz error: {e}")
