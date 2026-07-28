import os
import asyncio
from google import genai
from google.genai import types as genai_types
from pydantic import BaseModel, Field

class QuizOption(BaseModel):
    id: str
    text: str

class QuizQuestion(BaseModel):
    subject: str
    questionText: str
    options: list[QuizOption]
    correctOptionId: str
    explanation: str

async def main():
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    client = genai.Client(api_key=api_key)
    
    print("Sending request...")
    response = await client.aio.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents="Generate 1 multiple choice question about gravity.",
        config=genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=list[QuizQuestion]
        )
    )
    print(response.text)

asyncio.run(main())
