from fastapi import APIRouter
from app.firebase.firestore import db

router = APIRouter()

@router.get("/firebase/test")
async def firebase_test():
    if db is None:
        return {
            "connected": False,
            "error": "Firestore client not initialized. Check firebase-service-account.json"
        }
    
    collections = [c.id for c in db.collections()]
    return {
        "connected": True,
        "collections": collections
    }
