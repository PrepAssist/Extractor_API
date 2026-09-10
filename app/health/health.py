from fastapi import APIRouter
from app.services.retrieval_service import retrieval_service
from app.services.embedding_service import embedding_service
from app.firebase.firestore import db

router = APIRouter()


@router.get("/health")
async def health():
    pinecone_status = "error"
    gemini_status = "error"
    firebase_status = "error"
    overall_status = "healthy"

    # 1. Check Pinecone
    try:
        index = retrieval_service._get_index()
        if index:
            # Run a lightweight ping check
            index.describe_index_stats()
            pinecone_status = "ok"
        else:
            pinecone_status = "not_configured"
            overall_status = "degraded"
    except Exception as e:
        pinecone_status = f"error: {str(e)}"
        overall_status = "unhealthy"

    # 2. Check Gemini
    try:
        client = embedding_service._get_client()
        if client:
            # Quick get model check
            client.models.get(model="models/gemini-2.5-flash")
            gemini_status = "ok"
        else:
            gemini_status = "not_configured"
            overall_status = "degraded"
    except Exception as e:
        gemini_status = f"error: {str(e)}"
        overall_status = "unhealthy"

    # 3. Check Firebase
    try:
        if db is not None:
            # Quick get call
            db.collection("health_checks").document("ping").get()
            firebase_status = "ok"
        else:
            firebase_status = "not_configured"
            overall_status = "degraded"
    except Exception as e:
        firebase_status = f"error: {str(e)}"
        overall_status = "unhealthy"

    return {
        "status": overall_status,
        "pinecone": pinecone_status,
        "gemini": gemini_status,
        "firebase": firebase_status
    }
