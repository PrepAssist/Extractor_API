import firebase_admin
from firebase_admin import credentials
from app.firebase.config import settings

_app = None

def get_firebase_app():
    global _app
    if _app is not None:
        return _app
    
    # Adding a try-except here so the server doesn't crash 
    # immediately if the JSON isn't placed yet.
    try:
        cred = credentials.Certificate(settings.GOOGLE_APPLICATION_CREDENTIALS)
        _app = firebase_admin.initialize_app(
            cred,
            {
                "projectId": settings.FIREBASE_PROJECT_ID,
                "storageBucket": settings.FIREBASE_STORAGE_BUCKET
            }
        )
    except Exception as e:
        print(f"Warning: Firebase initialization failed. Make sure {settings.GOOGLE_APPLICATION_CREDENTIALS} exists. Error: {e}")
        
    return _app
