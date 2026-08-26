import asyncio
import os
import sys
import traceback
import httpx
import re
import json

# Add app to path
sys.path.append(os.path.abspath('.'))

from app.api.admin import fetch_release_text

async def main():
    prid = "2303427"
    open_router_key = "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"
    ministry = "Ministry of Culture"
    original_title = "Turning the Wheel of Heritage"
    
    try:
        raw_content = await fetch_release_text(prid)
        prompt = f"""You are a top-tier UPSC Civil Services Examiner. 
Analyze the following official Press Information Bureau (PIB) press release from "{ministry}". 
Provide a high-yield, comprehensive UPSC-focused summary suitable for Civil Services candidates.

You MUST format your entire response as a RAW JSON object containing:
- title (String): A descriptive UPSC syllabus-aligned topic name.
- tags (Array of Strings): 2-4 syllabus tags (e.g. ["GS3", "Economy", "Infrastructure"]).
- content (String): A detailed UPSC Mains analysis in markdown format. 

CRITICAL: In the 'content' string, use markdown headers (### Context, ### Key Highlights, ### Implications, ### Mains Takeaways) and bullet points to structure the analysis. Filter out Hindi translations, links, and minor administrative references.

PIB RELEASE CONTENT:
{raw_content}"""

        print("Calling OpenRouter...")
        async with httpx.AsyncClient() as client:
            or_res = await client.post("https://openrouter.ai/api/v1/chat/completions", headers={
                "Authorization": f"Bearer {open_router_key}",
                "Content-Type": "application/json"
            }, json={
                "model": "openai/gpt-4o-mini",
                "messages": [
                    {"role": "system", "content": "You are a top-tier UPSC Civil Services Examiner."},
                    {"role": "user", "content": prompt}
                ]
            })
            print("Status:", or_res.status_code)
            if or_res.status_code == 200:
                or_data = or_res.json()
                ai_result_text = or_data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
                print("Raw Response Length:", len(ai_result_text))
                print("Raw Response Sample:\n", ai_result_text[:500])
                
                clean_text = re.sub(r'^```json\s*', '', ai_result_text)
                clean_text = re.sub(r'\s*```$', '', clean_text).strip()
                parsed_result = json.loads(clean_text)
                print("Successfully parsed JSON!")
                print("Title:", parsed_result.get("title"))
            else:
                print("OpenRouter failed:", or_res.text)
                
    except Exception as e:
        print("Crash!")
        traceback.print_exc()

if __name__ == "__main__":
    asyncio.run(main())
