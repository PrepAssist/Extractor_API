from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
import httpx
import os
import re
from google import genai
from google.genai import types as genai_types
from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.api.extract_advanced import extract_raw_text, update_job_progress, complete_note_extraction
from typing import Optional
from app.config.settings import settings

router = APIRouter(prefix="/extract", tags=["URL Scraper"])

class UrlExtractRequest(BaseModel):
    url: str
    jobId: Optional[str] = None
    noteId: Optional[str] = None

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
        
    api_key = settings.OPENROUTER_API_KEY or os.environ.get("OPENROUTER_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="OpenRouter API Key missing.")
        
    headers = {"Authorization": f"Bearer {api_key}"}
    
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
        
        async with httpx.AsyncClient() as http_client:
            resp = await http_client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json={
                "model": "openai/gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}]
            }, timeout=120.0)
            
            if resp.status_code != 200:
                 raise HTTPException(status_code=500, detail=f"OpenRouter Error ({resp.status_code}): {resp.text[:500]}")
                 
            response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        
        update_job_progress(req.jobId, 100, "URL PDF Extraction complete!")
        complete_note_extraction(req.noteId, strip_markdown_symbols(response_text), url.split('/')[-1] or "Extracted PDF")
        
        return {
            "text": strip_markdown_symbols(response_text),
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
             raise HTTPException(status_code=500, detail=f"Apify scraper failed ({run_resp.status_code}): {run_resp.text[:500]}")
             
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

    async with httpx.AsyncClient() as http_client:
        resp = await http_client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json={
            "model": "openai/gpt-4o-mini",
            "messages": [{"role": "user", "content": prompt}]
        }, timeout=120.0)
        
        if resp.status_code != 200:
             raise HTTPException(status_code=500, detail=f"OpenRouter Error ({resp.status_code}): {resp.text[:500]}")
             
        response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
    
    page_title = "Extracted Article"
    if 'items' in locals() and isinstance(items, list) and len(items) > 0:
        page_title = items[0].get("metadata", {}).get("title") or page_title
        
    update_job_progress(req.jobId, 100, "URL Extraction complete!")
    complete_note_extraction(req.noteId, strip_markdown_symbols(response_text), page_title)
        
    return {
        "text": strip_markdown_symbols(response_text),
        "pageTitle": page_title
    }
