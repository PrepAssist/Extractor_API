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

class QuizResponse(BaseModel):
    questions: list[QuizQuestion]

async def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    print("Testing QuizResponse schema...")
    response = await client.aio.models.generate_content(
        model='gemini-3.5-flash-lite',
        contents="Generate 1 multiple choice question about gravity.",
        config=genai_types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=QuizResponse
        )
    )
    print(response.text)

asyncio.run(main())
