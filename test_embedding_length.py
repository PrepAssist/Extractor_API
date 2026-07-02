from google import genai
from google.genai import types
import os
from dotenv import load_dotenv

load_dotenv()
api_key = os.getenv("GEMINI_API_KEY")
client = genai.Client(api_key=api_key)

response = client.models.embed_content(
    model="gemini-embedding-2",
    contents="Hello World",
    config=types.EmbedContentConfig(output_dimensionality=768)
)

print(f"Embedding dimension: {len(response.embeddings[0].values)}")
