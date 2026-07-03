from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):

    APP_NAME: str = "PrepAssist AI"

    ENV: str = "development"

    HOST: str = "0.0.0.0"

    PORT: int = 8000

    GEMINI_API_KEY: str

    GOOGLE_APPLICATION_CREDENTIALS: str = "./firebase-service-account.json"
    FIREBASE_SERVICE_ACCOUNT_JSON: Optional[str] = None
    FIREBASE_PROJECT_ID: str = "upsc-prep-assist"

    PINECONE_API_KEY: str

    PINECONE_INDEX: str

    GCS_BUCKET: str = ""

    APIFY_API_TOKEN: str = ""

    OPENROUTER_API_KEY: str = ""

    class Config:

        env_file = ".env"


settings = Settings()
