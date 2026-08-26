import asyncio
import os
import sys
import traceback

# Add app to path
sys.path.append(os.path.abspath('.'))

# Mock settings & env vars
os.environ["PINECONE_API_KEY"] = "pcsk_3VknJn_BM8viQ5tnXtiLRryzdaBoLZk6oJSezJWPrWwA9SUeWKugZ5YMfF318NKnJZbrmP"
os.environ["OPENROUTER_API_KEY"] = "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"

from app.api.admin import pib_process, PIBProcessRequest

async def main():
    req = PIBProcessRequest(
        date="2026-08-26",
        releases=[{"prid": "2303427", "title": "Turning the Wheel of Heritage", "ministry": "Ministry of Culture"}]
    )
    
    # We want to print the exception traceback from inside pib_process.
    # To do that, we patch the print or try-catch inside it, or just let it propagate if possible?
    # Actually, pib_process catches it and appends to errors list. Let's see what is returned:
    res = await pib_process(req)
    print("Result:", res)

if __name__ == "__main__":
    asyncio.run(main())
