import os
from google import genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
client = genai.Client(api_key=api_key)

try:
    response = client.models.embed_content(
        model="text-embedding-004",
        contents="Hello",
    )
    print("Embedding works with text-embedding-004")
except Exception as e:
    print(f"Error 1: {e}")

try:
    response = client.models.embed_content(
        model="models/text-embedding-004",
        contents="Hello",
    )
    print("Embedding works with models/text-embedding-004")
except Exception as e:
    print(f"Error 2: {e}")

