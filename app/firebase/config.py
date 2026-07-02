import os
from pydantic_settings import BaseSettings

class FirebaseSettings(BaseSettings):
    FIREBASE_PROJECT_ID: str = ""
    FIREBASE_STORAGE_BUCKET: str = ""
    GOOGLE_APPLICATION_CREDENTIALS: str = "./firebase-service-account.json"

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = FirebaseSettings()
