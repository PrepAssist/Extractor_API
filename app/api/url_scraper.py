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
from app.firebase.firestore import db
from typing import Optional
from app.config.settings import settings

router = APIRouter(prefix="/extract", tags=["URL Scraper"])

FIREWALL_INDICATORS = [
    "cloudflare",
    "cf-browser-verification",
    "cf-ray",
    "attention required",
    "just a moment",
    "turnstile",
    "verify you are human",
    "verifying you are human",
    "checking if the site connection is secure",
    "checking your browser",
    "access denied",
    "403 forbidden",
    "forbidden - you don't have permission",
    "security check",
    "ddos-guard",
    "perimeterx",
    "incapsula",
    "imperva",
    "akamai",
    "shieldsquare",
    "bot detection",
    "automated access",
    "enable javascript and cookies",
    "please turn javascript on",
    "firewall security",
    "security by cloudflare",
    "captcha",
    "recaptcha",
    "hcaptcha",
]

class UrlExtractRequest(BaseModel):
    url: str
    jobId: Optional[str] = None
    noteId: Optional[str] = None

def fail_note_extraction(note_id: Optional[str], reason: str):
    if not note_id or not db:
        return
    try:
        db.collection("cloud_notes").document(note_id).update({
            "content": f"[Extraction Blocked] {reason}",
            "isExtracting": False
        })
    except Exception as e:
        print(f"[Note Update Failed] {e}")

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
                fail_note_extraction(req.noteId, "Failed to fetch PDF from URL.")
                raise HTTPException(status_code=400, detail="Failed to fetch PDF from URL.")
            buffer = resp.content
            
        raw_text = extract_raw_text(buffer)
        if len(raw_text.strip()) < 500:
            fail_note_extraction(req.noteId, "Insufficient PDF text (less than 500 characters).")
            raise HTTPException(
                status_code=422, 
                detail="INSUFFICIENT_CONTENT: The PDF contains less than 500 characters of readable text."
            )
        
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
                 fail_note_extraction(req.noteId, "AI processing failed.")
                 raise HTTPException(status_code=500, detail=f"OpenRouter Error ({resp.status_code}): {resp.text[:500]}")
                 
            response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        
        cleaned = strip_markdown_symbols(response_text).strip()
        if len(cleaned) < 500:
            fail_note_extraction(req.noteId, "Cleaned PDF text is less than 500 characters.")
            raise HTTPException(
                status_code=422,
                detail="INSUFFICIENT_CONTENT: Extracted text contains less than 500 characters."
            )

        update_job_progress(req.jobId, 100, "URL PDF Extraction complete!")
        complete_note_extraction(req.noteId, cleaned, url.split('/')[-1] or "Extracted PDF")
        
        return {
            "text": cleaned,
            "pageTitle": url.split('/')[-1] or "Extracted PDF"
        }
        
    # Fast pre-check: Detect direct media files, broken links, or 404s before crawling
    MEDIA_EXTENSIONS = (
        '.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg', '.tiff', '.ico',
        '.mp4', '.mp3', '.wav', '.avi', '.mov', '.mkv', '.zip', '.tar', '.gz'
    )
    clean_path = url.split('?')[0].split('#')[0].lower()
    if clean_path.endswith(MEDIA_EXTENSIONS):
        fail_note_extraction(req.noteId, "This link points to an image or media file, not an article.")
        raise HTTPException(
            status_code=400,
            detail="INVALID_URL: This link points to an image or media file, not a readable text article."
        )

    try:
        async with httpx.AsyncClient(follow_redirects=True, timeout=8.0) as check_client:
            async with check_client.stream("GET", url) as check_resp:
                ctype = check_resp.headers.get("content-type", "").lower()
                if check_resp.status_code == 404:
                    fail_note_extraction(req.noteId, "Webpage not found (HTTP 404).")
                    raise HTTPException(
                        status_code=400,
                        detail="INVALID_URL: Webpage not found (HTTP 404). The link is invalid or unavailable."
                    )
                if any(m in ctype for m in ["image/", "audio/", "video/", "application/zip", "application/octet-stream"]):
                    fail_note_extraction(req.noteId, f"The link points to media ({ctype.split(';')[0]}), not an article.")
                    raise HTTPException(
                        status_code=400,
                        detail=f"INVALID_URL: This link points to media content ({ctype.split(';')[0]}), not a readable webpage article."
                    )
    except HTTPException:
        raise
    except Exception:
        # If pre-check is blocked by anti-bot, proceed to Apify stealth crawler
        pass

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
             fail_note_extraction(req.noteId, "Apify scraper request failed.")
             raise HTTPException(status_code=500, detail=f"Apify scraper failed ({run_resp.status_code}): {run_resp.text[:500]}")
             
        items = run_resp.json()
        
    source_text = ""
    page_title = "Extracted Article"
    http_status = 200

    if isinstance(items, list) and len(items) > 0:
        first_item = items[0]
        source_text = first_item.get("markdown") or first_item.get("text") or ""
        page_title = first_item.get("metadata", {}).get("title") or page_title
        http_status = first_item.get("crawl", {}).get("httpStatusCode", 200)

    # Check for HTTP status indicating broken / invalid link
    if http_status in (404, 410):
        fail_note_extraction(req.noteId, "Webpage not found (HTTP 404).")
        raise HTTPException(
            status_code=400,
            detail="INVALID_URL: Webpage not found (HTTP 404). The link is invalid or no longer available."
        )

    # Check for HTTP status indicating blocking / firewall
    if http_status in (401, 403):
        fail_note_extraction(req.noteId, "Firewall security (HTTP 403 Forbidden).")
        raise HTTPException(
            status_code=403,
            detail="FIREWALL_SECURITY: This webpage is protected by firewall security or anti-bot verification (HTTP 403 Forbidden). Extraction is blocked."
        )

    # Check for firewall challenge signatures in raw content or title
    lower_source = source_text.lower()
    lower_title = page_title.lower()
    if any(sig in lower_source or sig in lower_title for sig in FIREWALL_INDICATORS):
        fail_note_extraction(req.noteId, "Firewall security detected (Cloudflare/Anti-Bot challenge).")
        raise HTTPException(
            status_code=403,
            detail="FIREWALL_SECURITY: This webpage is protected by firewall security or anti-bot verification (Cloudflare, Akamai, or Security Challenge). Extraction is blocked."
        )

    # If crawler returned nothing or empty content without firewall markers, it's an invalid/empty link
    if not source_text or not source_text.strip():
        fail_note_extraction(req.noteId, "The link does not contain readable article content.")
        raise HTTPException(
            status_code=400,
            detail="INVALID_URL: The link you provided is invalid or does not contain readable text content."
        )

    # Check for insufficient raw text (< 500 characters)
    if len(source_text.strip()) < 500:
        fail_note_extraction(req.noteId, "Insufficient text extracted (less than 500 characters).")
        raise HTTPException(
            status_code=422,
            detail="INSUFFICIENT_CONTENT: The webpage returned less than 500 characters of readable text. The page may require a subscription, login, or be blocked by a firewall."
        )
        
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
             fail_note_extraction(req.noteId, "AI text formatting failed.")
             raise HTTPException(status_code=500, detail=f"OpenRouter Error ({resp.status_code}): {resp.text[:500]}")
             
        response_text = resp.json().get("choices", [{}])[0].get("message", {}).get("content", "")
    
    cleaned_output = strip_markdown_symbols(response_text).strip()
    lower_output = cleaned_output.lower()

    # Post-clean firewall signature check
    if any(sig in lower_output for sig in FIREWALL_INDICATORS):
        fail_note_extraction(req.noteId, "Firewall challenge screen detected.")
        raise HTTPException(
            status_code=403,
            detail="FIREWALL_SECURITY: This webpage is protected by firewall security or anti-bot verification. Extraction is blocked."
        )

    # Strict check: Never return less than 500 characters
    if len(cleaned_output) < 500:
        fail_note_extraction(req.noteId, "Extracted article contains less than 500 characters.")
        raise HTTPException(
            status_code=422,
            detail="INSUFFICIENT_CONTENT: The extracted article contains less than 500 characters. The content cannot be loaded."
        )
        
    update_job_progress(req.jobId, 100, "URL Extraction complete!")
    complete_note_extraction(req.noteId, cleaned_output, page_title)
        
    return {
        "text": cleaned_output,
        "pageTitle": page_title
    }

