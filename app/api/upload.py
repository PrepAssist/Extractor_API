from fastapi import APIRouter, UploadFile, File, HTTPException, Depends
from pathlib import Path
import uuid
import asyncio

from app.auth.dependencies import get_current_user
from app.auth.guards import require_permission
from app.auth.scopes import Scope
from app.documents.upload import register_upload
from app.documents.storage import upload_blob
from app.documents.status import update_status
from app.documents.validators import validate_upload_metadata, ALLOWED_TYPES, MAX_SIZE
from app.tenancy.storage import upload_path
from app.tenancy.jobs import create_job_payload
from app.jobs.queue import publish
from app.jobs.models import Job, JobStatus

router = APIRouter(prefix="/upload", tags=["Upload"])

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

MAX_FILE_SIZE = MAX_SIZE  # 100MB

@router.post("")
@router.post("/")
async def upload_file(
    file: UploadFile = File(...),
    user = Depends(require_permission(Scope.DOCUMENT_WRITE))
):
    import traceback
    filepath = None
    document_id = None
    try:
        contents = await file.read()

        # Validate file metadata before processing
        try:
            validate_upload_metadata(file.filename, file.content_type, len(contents))
        except ValueError as ve:
            raise HTTPException(status_code=400, detail=str(ve))

        file_id = str(uuid.uuid4())
        safe_filename = file.filename or "uploaded_file.pdf"
        extension = Path(safe_filename).suffix.lower() or ".pdf"
        filename = f"{file_id}{extension}"
        filepath = UPLOAD_DIR / filename

        with open(filepath, "wb") as f:
            f.write(contents)

        # 1. Tenancy-scoped storage path
        destination = upload_path(filename)

        # 2. Register Document in Firestore (status: uploading)
        document_id = await register_upload(
            user,
            file.filename,
            file.content_type,
            len(contents),
            destination
        )

        # 3. Upload to Cloud Storage
        public_url = upload_blob(str(filepath), destination)

        # 4. Enqueue background extraction job
        job_payload = create_job_payload({
            "document_id": document_id,
            "local_path": str(filepath),
            "storage_path": destination,
            "public_url": public_url
        })

        job_id = str(uuid.uuid4())
        job = Job(
            id=job_id,
            type="DOCUMENT_EXTRACTION",
            status=JobStatus.QUEUED,
            payload=job_payload
        )
        await publish(job)

        return {
            "success": True,
            "documentId": document_id,
            "jobId": job_id
        }
    except HTTPException:
        if filepath and filepath.exists():
            try:
                filepath.unlink()
            except Exception:
                pass
        raise
    except Exception as e:
        if filepath and filepath.exists():
            try:
                filepath.unlink()
            except Exception:
                pass
        if document_id:
            try:
                update_status(document_id, "failed", error=str(e), stage="uploading")
            except Exception:
                pass
        error_trace = traceback.format_exc()
        print("CRASH:", error_trace)
        raise HTTPException(status_code=500, detail=str(e) + " | " + error_trace)