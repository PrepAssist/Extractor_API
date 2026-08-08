import os
import asyncio
import google.generativeai as genai

async def main():
    api_key = os.environ.get("GOOGLE_GENERATIVE_AI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel('gemini-1.5-flash')
    try:
        response = await model.generate_content_async(
            "Hello",
            generation_config=genai.types.GenerationConfig(
                max_output_tokens=65536
            )
        )
        print("Success:", response.text)
    except Exception as e:
        print("Error:", str(e))

asyncio.run(main())
