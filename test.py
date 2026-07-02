import asyncio
import json
import base64
import requests
import os

pdf_path = "/Users/praneeth/Desktop/prepassist/Website/package.json"
# We just use a small dummy file to test
res = requests.post(
    "http://127.0.0.1:8000/quiz/process-pdf-json",
    json={"pdfBase64": base64.b64encode(b"Hello world").decode(), "language": "English"},
    headers={"Authorization": "Bearer development"}
)
print(res.status_code)
print(res.text)
