from pydantic import BaseModel

class TenantContext(BaseModel):
    tenant_id: str
    user_id: str
    role: str
    namespace: str
