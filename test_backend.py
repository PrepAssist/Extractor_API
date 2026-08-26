import asyncio
import httpx

async def test():
    async with httpx.AsyncClient() as client:
        req_body = {
            "date": "2026-08-26",
            "releases": [{"prid": "123", "title": "Test", "ministry": "Min"}]
        }
        res = await client.post("http://127.0.0.1:8000/api/admin/pib/process", json=req_body)
        print("Status:", res.status_code)
        print("Headers:", res.headers)
        print("Text:", res.text)

if __name__ == "__main__":
    asyncio.run(test())
