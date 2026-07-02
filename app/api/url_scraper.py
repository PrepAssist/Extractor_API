from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
import httpx
import os
import re
from google import genai
from google.genai import types as genai_types
from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.api.extract_advanced import extract_raw_text

router = APIRouter(prefix="/extract", tags=["URL Scraper"])

class UrlExtractRequest(BaseModel):
    url: str

def strip_markdown_symbols(text: str) -> str:
    # Basic cleaning
    text = re.sub(r'[#*_\-`\[\]]', '', text)
    text = re.sub(r'\(http.*?\)', '', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()

@router.post("/url", dependencies=[Depends(require_permission(Scope.QUIZ_USE))])
async def extract_url_content(req: UrlExtractRequest):
    url = req.url
    if not url or not url.startswith("http"):
        raise HTTPException(status_code=400, detail="Invalid URL prefix.")
        
    google_key = os.environ.get("GEMINI_API_KEY")
    if not google_key:
        raise HTTPException(status_code=500, detail="Google API Key missing.")
        
    client = genai.Client(api_key=google_key)
    
    # 1. Handle PDFs directly
    if url.lower().endswith(".pdf"):
        async with httpx.AsyncClient() as http_client:
            resp = await http_client.get(url, timeout=30.0)
            if resp.status_code != 200:
                raise HTTPException(status_code=400, detail="Failed to fetch PDF from URL.")
            buffer = resp.content
            
        raw_text = extract_raw_text(buffer)
        
        prompt = f"""COMMAND: Rewrite this raw PDF text into a CLEAN, NEAT PLAIN TEXT document.
STRICT RULES:
1. OUTPUT THE CLEANED TEXT ONLY.
2. NO symbols like #, *, -, _, [, ], (, or ).
3. USE ALL CAPS FOR HEADERS.
4. REMOVE ALL HYPERLINKS.

SOURCE TEXT:
{raw_text[:40000]}"""
        
        ai_resp = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt
        )
        
        return {
            "text": strip_markdown_symbols(ai_resp.text),
            "pageTitle": url.split('/')[-1] or "Extracted PDF"
        }
        
    # 2. Handle HTML via APIFY
    apify_token = os.environ.get("APIFY_API_TOKEN")
    if not apify_token:
        raise HTTPException(status_code=500, detail="APIFY_API_TOKEN missing in Extractor environment.")
        
    apify_url = f"https://api.apify.com/v2/acts/apify~website-content-crawler/run-sync-get-dataset-items?token={apify_token}"
    
    payload = {
        "startUrls": [{"url": url}],
        "maxCrawlPages": 1,
        "crawlerType": "playwright:chrome",
        "proxyConfiguration": {
            "useApifyProxy": True,
            "groups": ["RESIDENTIAL"]
        },
        "saveMarkdown": True,
        "useStealth": True,
        "pageLoadTimeoutSecs": 60,
        "waitBrowserSteps": [
            { "wait": 10000 }
        ]
    }
    
    async with httpx.AsyncClient(timeout=120.0) as http_client:
        run_resp = await http_client.post(apify_url, json=payload)
        if run_resp.status_code != 201 and run_resp.status_code != 200:
             raise HTTPException(status_code=500, detail=f"Apify scraper failed: {run_resp.text}")
             
        items = run_resp.json()
        
    source_text = ""
    if isinstance(items, list) and len(items) > 0:
        source_text = items[0].get("markdown") or items[0].get("text") or ""
        
    if not source_text:
        raise HTTPException(status_code=500, detail="The link you provided is invalid")
        
    prompt = f"""COMMAND: Rewrite this article into a CLEAN, NEAT PLAIN TEXT document.
STRICT RULES:
1. OUTPUT THE CLEANED TEXT ONLY.
2. NO symbols like #, *, -, _, [, ], (, or ).
3. USE ALL CAPS FOR HEADERS.
4. REMOVE ALL HYPERLINKS AND IMAGE LINKS.
5. PRESERVE ALL ORIGINAL PARAGRAPHS AND TEXT FLOW.
6. DO NOT SUMMARIZE. Write the full text plainly.

SOURCE TEXT:
{source_text[:40000]}"""

    ai_resp = client.models.generate_content(
        model='gemini-2.5-flash',
        contents=prompt
    )
    
    page_title = "Extracted Article"
    if isinstance(items, list) and len(items) > 0:
        page_title = items[0].get("metadata", {}).get("title") or page_title
        
    return {
        "text": strip_markdown_symbols(ai_resp.text),
        "pageTitle": page_title
    }
