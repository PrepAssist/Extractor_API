from google import genai
import os

api_key = os.environ.get("GOOGLE_API_KEY")
client = genai.Client(api_key=api_key)

models = client.models.list()
for model in models:
    if 'flash' in model.name:
        print(model.name)
