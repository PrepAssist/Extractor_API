import asyncio
import httpx
import re
import time

async def test():
    date = "2026-08-26"
    parts = date.split('-')
    year, month_str, day_str = parts
    day = str(int(day_str))
    month = str(int(month_str))
    cb = int(time.time() * 1000)
    
    target_url = f"https://www.pib.gov.in/Allrel.aspx?reg=3&lang=1&_cb={cb}"
    print(f"URL: {target_url}")
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        get_res = await client.get(target_url, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
        })
        print(f"GET Status: {get_res.status_code}")
        html = get_res.text
        
        fields = {}
        for m in re.finditer(r'<input\s+[^>]*type=["\']hidden["\'][^>]*name=["\']([^"\']+)["\'][^>]*value=["\']([^"\']*)["\']', html, re.IGNORECASE):
            fields[m.group(1)] = m.group(2)
        for m in re.finditer(r'<input\s+[^>]*name=["\']([^"\']+)["\'][^>]*value=["\']([^"\']*)["\']', html, re.IGNORECASE):
            fields[m.group(1)] = m.group(2)
            
        payload = dict(fields)
        payload['ctl00$ContentPlaceHolder1$ddlMinistry'] = '0'
        payload['ctl00$ContentPlaceHolder1$ddlday'] = day
        payload['ctl00$ContentPlaceHolder1$ddlMonth'] = month
        payload['ctl00$ContentPlaceHolder1$ddlYear'] = year
        payload['ctl00$ContentPlaceHolder1$hydregionid'] = '3'
        payload['ctl00$ContentPlaceHolder1$hydLangid'] = '1'
        payload['__EVENTTARGET'] = 'ctl00$ContentPlaceHolder1$ddlday'
        payload['__EVENTARGUMENT'] = ''
        
        cookies = get_res.headers.get('set-cookie')
        req_headers = {
            'Content-Type': 'application/x-www-form-urlencoded',
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': target_url
        }
        if cookies:
            req_headers['Cookie'] = cookies.split(';')[0]
            
        post_res = await client.post(target_url, headers=req_headers, data=payload)
        print(f"POST Status: {post_res.status_code}")
        post_html = post_res.text
        
        print("Page you have requested is not available" in post_html)
        print(f"Length of post_html: {len(post_html)}")
        
        releases = []
        seen_prids = set()

        ministry_blocks = re.split(r"<h3\b[^>]*>", post_html, flags=re.IGNORECASE)
        print(f"Number of ministry blocks: {len(ministry_blocks)}")
        for i in range(1, len(ministry_blocks)):
            block = ministry_blocks[i]
            h3_end_pos = block.find('</h3>')
            if h3_end_pos == -1:
                continue

            ministry_name = re.sub(r'<[^>]*>', '', block[:h3_end_pos])
            ministry_name = re.sub(r'\s+', ' ', ministry_name).strip()
            rest_of_block = block[h3_end_pos + 5:]

            for link_match in re.finditer(r"<a\s+[^>]*href=['\"]/(?:PressReleasePage|PressReleaseDetail)\.aspx\?PRID=(\d+)['\"][^>]*>([\s\S]*?)</a>", rest_of_block, re.IGNORECASE):
                prid = link_match.group(1)
                if prid not in seen_prids:
                    seen_prids.add(prid)
                    title = re.sub(r'<[^>]*>', '', link_match.group(2))
                    title = re.sub(r'\s+', ' ', title).strip()
                    releases.append({
                        "prid": prid,
                        "title": title,
                        "ministry": ministry_name or 'General',
                        "selected": False
                    })
        
        print(f"Strategy A count: {len(releases)}")
        
        if len(releases) == 0:
            for link_match in re.finditer(r"<a\s+[^>]*href=['\"][^'\"]*PRID=(\d+)[^'\"]*['\"][^>]*>([\s\S]*?)</a>", post_html, re.IGNORECASE):
                prid = link_match.group(1)
                if prid not in seen_prids:
                    seen_prids.add(prid)
                    title = re.sub(r'<[^>]*>', '', link_match.group(2))
                    title = re.sub(r'\s+', ' ', title).strip()
                    releases.append({
                        "prid": prid,
                        "title": title,
                        "ministry": 'General / PIB Release',
                        "selected": False
                    })
            print(f"Strategy B count: {len(releases)}")

if __name__ == "__main__":
    asyncio.run(test())
