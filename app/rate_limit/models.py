from pydantic import BaseModel


class Limit(BaseModel):

    requests: int

    window: int
