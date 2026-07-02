from google import genai

import os
from dotenv import load_dotenv

load_dotenv()

client = genai.Client(

    api_key=os.getenv("GEMINI_API_KEY")

)


async def stream(

    model,

    prompt

):

    return client.models.generate_content_stream(

        model=model,

        contents=prompt

    )
