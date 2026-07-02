from app.tenancy.models import TenantContext
from app.tenancy.context import set_context

class TenantManager:
    @staticmethod
    def initialize(user):
        ctx = TenantContext(
            tenant_id=user.tenant_id,
            user_id=user.uid,
            role=user.role,
            namespace=f"tenant-{user.tenant_id}"
        )
        set_context(ctx)
        return ctx

tenant_manager = TenantManager()
