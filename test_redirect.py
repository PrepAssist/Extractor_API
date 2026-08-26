import asyncio
import httpx

async def test():
    prid = "2303426"
    url = f"https://www.pib.gov.in/PressReleasePage.aspx?PRID={prid}"
    async with httpx.AsyncClient(follow_redirects=True) as client:
        res = await client.get(url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        }, timeout=30.0)
        print("Status:", res.status_code)
        print("Final URL:", res.url)
        print("Length:", len(res.text))

if __name__ == "__main__":
    asyncio.run(test())
