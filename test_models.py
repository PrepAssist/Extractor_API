import os
import google.genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
client = google.genai.Client(api_key=api_key)

print([m.name for m in client.models.list()])
