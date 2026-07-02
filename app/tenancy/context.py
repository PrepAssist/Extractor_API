from contextvars import ContextVar

tenant_context = ContextVar("tenant_context", default=None)

def set_context(ctx):
    tenant_context.set(ctx)

def get_context():
    return tenant_context.get()
