import requests
import base64

with open("test.jpg", "wb") as f:
    f.write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))

with open("test.jpg", "rb") as f:
    r = requests.post("http://127.0.0.1:8000/xray/process-file", headers={"Authorization": "Bearer development"}, files={"file": f})
    
print(r.status_code)
print(r.text)
