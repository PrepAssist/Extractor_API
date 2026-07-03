import requests

def test_sync():
    res = requests.post("http://127.0.0.1:8000/admin/rag-sync", json={
        "sessionId": "manual_test_session_1",
        "trigger": "manual"
    })
    print(res.status_code)
    print(res.json())

if __name__ == "__main__":
    test_sync()
