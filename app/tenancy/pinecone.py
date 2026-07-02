from app.tenancy.context import get_context

def namespace():
    ctx = get_context()
    return ctx.namespace
