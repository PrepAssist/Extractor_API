import asyncio
import httpx

async def test():
    async with httpx.AsyncClient() as client:
        res = await client.post("http://127.0.0.1:8000/api/admin/pib/process")
        print("Status:", res.status_code)
        print("Text:", res.text)

if __name__ == "__main__":
    asyncio.run(test())
