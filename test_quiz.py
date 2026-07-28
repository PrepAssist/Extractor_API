import asyncio
import os
import google.generativeai as genai
import typing_extensions as typing

api_key = os.getenv("GEMINI_API_KEY") or os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
genai.configure(api_key=api_key)

class OptionSchema(typing.TypedDict):
    id: str
    text: str
class QuestionSchema(typing.TypedDict):
    subject: str
    questionText: str
    options: list[OptionSchema]
    correctOptionId: str
    explanation: str

async def main():
    model = genai.GenerativeModel('gemini-3.5-flash-lite')
    try:
        response = await model.generate_content_async(
            "Generate 1 math question.",
            generation_config=genai.GenerationConfig(
                response_mime_type="application/json",
                response_schema=list[QuestionSchema],
                max_output_tokens=8192,
            )
        )
        print("Success:", response.text)
    except Exception as e:
        print("Error:", repr(e))

asyncio.run(main())
