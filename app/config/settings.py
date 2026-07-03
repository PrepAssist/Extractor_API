from pydantic_settings import BaseSettings


class Settings(BaseSettings):

    APP_NAME: str = "PrepAssist AI"

    ENV: str = "development"

    HOST: str = "0.0.0.0"

    PORT: int = 8000

    GEMINI_API_KEY: str

    PINECONE_API_KEY: str

    PINECONE_INDEX: str

    FIREBASE_PROJECT_ID: str = ""

    GCS_BUCKET: str = ""

    APIFY_API_TOKEN: str = ""

    OPENROUTER_API_KEY: str = ""

    class Config:

        env_file = ".env"


settings = Settings()
