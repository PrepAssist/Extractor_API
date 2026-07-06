from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.workflows.xray import xray_workflow

router = APIRouter(tags=["xray"])

class XRayQueryRequest(BaseModel):
    sentence: str

@router.post("/query", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def xray_query(req: XRayQueryRequest):
    if not req.sentence:
        raise HTTPException(status_code=400, detail="Sentence not provided.")

    try:
        # The endpoint is now a thin wrapper delegating business logic to the workflow layer
        result = await xray_workflow.execute(req.sentence)
        return result
    except Exception as e:
        import traceback
        with open("xray_debug.log", "a") as f:
            f.write(f"Error: {e}\n{traceback.format_exc()}\n")
        print('X-Ray Workflow Error:', e)
        raise HTTPException(status_code=500, detail='Internal X-Ray Engine Failure')

from fastapi import UploadFile, File, Form
from typing import Optional
from app.api.extract import extract_file
import shutil
import tempfile
import os

@router.post("/process-file", dependencies=[Depends(require_permission(Scope.DOCUMENT_READ))])
async def xray_process_file(
    file: UploadFile = File(...),
    subject: Optional[str] = Form(None)
):
    try:
        import mimetypes
        
        # Save file to temp location
        suffix = os.path.splitext(file.filename)[1]
        if not suffix and file.content_type:
            suffix = mimetypes.guess_extension(file.content_type) or ""
            
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as temp_file:
            shutil.copyfileobj(file.file, temp_file)
            temp_path = temp_file.name

        # Extract text using existing extract module, but skip Pinecone ingestion
        extracted_data = extract_file(temp_path, skip_ingestion=True)
        os.unlink(temp_path) # Clean up
        
        if isinstance(extracted_data, dict) and extracted_data.get("status") == "error":
            raise HTTPException(status_code=400, detail=extracted_data.get("message", "Extraction failed"))
            
        if isinstance(extracted_data, dict):
            extracted_text = extracted_data.get("plain_text") or extracted_data.get("markdown") or str(extracted_data)
        else:
            extracted_text = str(extracted_data)
        
        if not extracted_text or len(extracted_text.strip()) < 5:
            raise HTTPException(status_code=400, detail="Could not extract readable text from the provided file.")

        # Limit to 500 characters so we just get the main sentence context
        target_sentence = extracted_text.strip()[:500]

        # Run X-Ray on the extracted text
        result = await xray_workflow.execute(target_sentence, subject=subject)
        
        # Add the extracted text so the UI knows what was found
        result["extracted_text"] = target_sentence
        return result
        
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        with open("xray_debug.log", "a") as f:
            f.write(f"Error in process-file: {e}\n{traceback.format_exc()}\n")
        print('X-Ray File Workflow Error:', e)
        traceback.print_exc()
        raise HTTPException(status_code=500, detail='Internal X-Ray Engine Failure')
