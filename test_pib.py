import asyncio
from app.api.admin import PIBProcessRequest, pib_process
from fastapi import HTTPException

async def test():
    req = PIBProcessRequest(date="2024-01-01", releases=[{"prid": "123", "title": "Test", "ministry": "Min"}])
    try:
        res = await pib_process(req)
        print("Success:", res)
    except HTTPException as e:
        print("HTTPException:", e.status_code, e.detail)
    except Exception as e:
        print("Exception:", e)

if __name__ == "__main__":
    asyncio.run(test())
