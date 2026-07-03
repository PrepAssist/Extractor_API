import requests
import time
import json
import uuid

API_URL = "http://127.0.0.1:10000/api/notes/"

dummy_note = {
    "userId": "test_user_rag_1",
    "title": "Test RAG Vectorization Note",
    "subject": "Economy",
    "categoryType": "core",
    "type": "text",
    "content": "This is a detailed academic text about the Indian Economy and GDP growth for testing Pinecone RAG Vectorization.",
    "tags": ["#economy", "#gdp"],
    "isStaged": False
}

def test_rag():
    try:
        print("Sending POST request to save note...")
        response = requests.post(API_URL, json=dummy_note)
        print("Status Code:", response.status_code)
        
        if response.status_code == 200:
            data = response.json()
            note_id = data.get("id")
            print(f"Success! Created note ID: {note_id}")
            print("Check Extractor server logs for [RAG SYNC] background processing.")
        else:
            print("Error Response:", response.text)
    except Exception as e:
        print(f"Request failed: {e}")

if __name__ == "__main__":
    test_rag()
