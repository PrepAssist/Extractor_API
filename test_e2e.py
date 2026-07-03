import requests
import time
from app.firebase.firestore import db

API_URL = "http://127.0.0.1:10000/api/notes/"
CHECK_UPDATES_URL = "http://127.0.0.1:10000/api/notes/check-updates"

def test_e2e():
    print("--- 1. Simulating Global News Injection ---")
    news_id = "test_news_123"
    db.collection("current_affairs").document(news_id).set({
        "title": "UPSC: Major changes in Global Economy 2026",
        "source": "The Hindu",
        "publishDate": "2026-07-03",
        "content": "The global economy is facing unprecedented shifts due to AI and tech advancements...",
        "tags": ["#economy", "#global", "#upsc"]
    })
    print(f"Injected Global News: {news_id}")

    print("\n--- 2. Creating Raw Note (isStaged=True) ---")
    raw_note = {
        "userId": "test_e2e_user",
        "title": "Raw PDF Dump on Economy",
        "subject": "Economy",
        "categoryType": "core",
        "type": "text",
        "content": "This is a raw dump from an economy pdf. Unorganized text...",
        "tags": ["#economy"],
        "isStaged": True
    }
    raw_res = requests.post(API_URL, json=raw_note)
    print("Raw Note Creation Status:", raw_res.status_code)
    raw_id = raw_res.json().get("id") if raw_res.status_code == 200 else None
    print(f"Raw Note ID: {raw_id}")

    time.sleep(2) # Wait for backend syncs

    print("\n--- 3. Testing checkTopicUpdates (Relationship check) ---")
    check_payload = {
        "tags": ["#economy", "#upsc"]
    }
    check_res = requests.post(CHECK_UPDATES_URL, json=check_payload)
    print("Check Updates Status:", check_res.status_code)
    
    if check_res.status_code == 200:
        updates = check_res.json().get("updates", [])
        print(f"Found {len(updates)} related updates!")
        for update in updates:
            print(f"- [Match] {update.get('title')} (ID: {update.get('id')})")
    else:
        print("Check updates failed:", check_res.text)

    print("\n--- 4. Creating Notes Tracker (isStaged=False) ---")
    tracker_note = {
        "userId": "test_e2e_user",
        "title": "Beautiful Economy Notes",
        "subject": "Economy",
        "categoryType": "core",
        "type": "text",
        "content": "# Economy Notes\nThese are beautifully structured notes.",
        "tags": ["#economy", "#upsc"],
        "isStaged": False
    }
    track_res = requests.post(API_URL, json=tracker_note)
    print("Tracker Note Status:", track_res.status_code)
    
    if track_res.status_code == 200:
        data = track_res.json()
        print(f"Tracker Note ID: {data.get('id')}")
        print(f"Attached Updates automatically by API: {len(data.get('updates', []))}")
        for update in data.get('updates', []):
            print(f"  -> {update.get('title')}")

    print("\n--- Cleaning up... ---")
    if raw_id: db.collection("cloud_notes").document(raw_id).delete()
    if track_res.status_code == 200: db.collection("cloud_notes").document(data.get("id")).delete()
    db.collection("current_affairs").document(news_id).delete()
    print("Cleanup done.")

if __name__ == "__main__":
    test_e2e()
