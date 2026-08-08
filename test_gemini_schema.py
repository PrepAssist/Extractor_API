import os
import asyncio
from google import genai
from google.genai import types

RAW_UPSC_SCHEMA_DICT = {
    'type': 'object',
    'properties': {
        'results': {
            'type': 'array',
            'items': {
                'type': 'object',
                'properties': {
                    'title': {'type': 'string', 'description': 'The exact UPSC Syllabus topic name.'},
                    'tags': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Syllabus tags e.g. ["GS2", "Polity"]'},
                    'content': {'type': 'string', 'description': 'An exhaustive 600-700+ word multi-section UPSC Mains & Prelims editorial analysis formatted in clean Markdown.'}
                },
                'required': ['title', 'tags', 'content']
            }
        }
    },
    'required': ['results']
}

async def main():
    from dotenv import load_dotenv
    load_dotenv('.env')
    api_key = os.environ.get("GEMINI_API_KEY")
    client = genai.Client(api_key=api_key)
    try:
        response = await client.aio.models.generate_content(
            model='gemini-2.5-flash',
            contents="Write 1 mock topic about something",
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=RAW_UPSC_SCHEMA_DICT,
                max_output_tokens=65536
            )
        )
        print("Success:", response.text)
    except Exception as e:
        print(f"Error Type: {type(e).__name__}")
        print(f"Error Message: {str(e)}")

asyncio.run(main())
