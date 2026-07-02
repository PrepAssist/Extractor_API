from pydantic import BaseModel
from typing import List


class CurrentUser(BaseModel):

    uid: str

    email: str | None = None

    name: str | None = None

    tenant_id: str

    role: str

    subscription: str

    permissions: List[str]
