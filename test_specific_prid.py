import asyncio
import os
import sys
import traceback

# Add app to path
sys.path.append(os.path.abspath('.'))

from app.api.admin import fetch_release_text

async def main():
    prid = "2303427"
    try:
        print("Fetching...")
        raw_content = await fetch_release_text(prid)
        print("Success! Length:", len(raw_content))
        print("Content sample:\n", raw_content[:300])
    except Exception as e:
        print("Crash in fetch_release_text:")
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
