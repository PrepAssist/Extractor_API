import os
from google import genai
from google.genai import types

api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
client = genai.Client(api_key=api_key)

response = client.models.embed_content(
    model="gemini-embedding-2",
    contents="Hello",
)
print(f"Dimension without config: {len(response.embeddings[0].values)}")

try:
    response2 = client.models.embed_content(
        model="gemini-embedding-2",
        contents="Hello",
        config=types.EmbedContentConfig(output_dimensionality=768)
    )
    print(f"Dimension with config: {len(response2.embeddings[0].values)}")
except Exception as e:
    print(f"Config Error: {e}")

