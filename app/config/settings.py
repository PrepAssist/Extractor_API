from pydantic_settings import BaseSettings
from typing import Optional


class Settings(BaseSettings):

    APP_NAME: str = "PrepAssist AI"

    ENV: str = "development"

    HOST: str = "0.0.0.0"

    PORT: int = 8000

    GEMINI_API_KEY: str = ""

    GOOGLE_APPLICATION_CREDENTIALS: str = "./firebase-service-account.json"
    FIREBASE_SERVICE_ACCOUNT_JSON: Optional[str] = None
    FIREBASE_PROJECT_ID: str = "upsc-prep-assist"

    PINECONE_API_KEY: str

    PINECONE_INDEX: str

    RAG_INDEX: str = "prepassist"
    RAG_DIMENSION: int = 768
    RAG_EMBEDDING_MODEL: str = "text-embedding-large-exp-03-07"
    RAG_NAMESPACE: str = "demo"

    XRAY_INDEX: str = "reference-materials"
    XRAY_DIMENSION: int = 3072
    XRAY_EMBEDDING_MODEL: str = "text-embedding-large-exp-03-07"
    XRAY_NAMESPACE: str = ""

    CLOUD_VAULT_INDEX: str = "cloud-vault"
    CLOUD_VAULT_DIMENSION: int = 3072
    CLOUD_VAULT_NAMESPACE: str = ""

    GCS_BUCKET: str = ""

    APIFY_API_TOKEN: str = ""

    OPENROUTER_API_KEY: str = ""

    class Config:

        env_file = ".env"
        extra = "ignore"


settings = Settings()
