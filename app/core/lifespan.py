from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.startup import startup


@asynccontextmanager

async def lifespan(app: FastAPI):

    startup()

    yield

    print("Shutdown")
