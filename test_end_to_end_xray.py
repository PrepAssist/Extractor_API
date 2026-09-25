import asyncio
import time
import io
import json
from app.api.xray import xray_process_file, xray_query, XRayQueryRequest
from app.workflows.xray import xray_workflow
from fastapi import UploadFile

async def test_single_sentence():
    print("\n" + "="*60)
    print("TEST 1: Single Sentence Real-Time Query (Polity)")
    print("="*60)
    t0 = time.perf_counter()
    req = XRayQueryRequest(
        sentence="Article 280 of the Constitution mandates the President to constitute a Finance Commission every five years.",
        subject="polity",
        local_context="The Finance Commission of India is established under Article 280. Its primary duty is to recommend the distribution of net tax proceeds between the Union and States under Article 270 and Article 275.",
        section_heading="Constitutional Bodies - Finance Commission"
    )
    res = await xray_query(req)
    t1 = time.perf_counter()
    print(f"-> Query finished in {(t1 - t0)*1000:.2f} ms")
    print(f"-> Match status: {res.get('match')}, Similarity: {res.get('similarity')}")
    print(f"-> Deep Dive:\n   {res.get('deep_dive')[:200]}...")
    print(f"-> Prelims MCQ:\n   {res.get('prelims_practice')[:200]}...")
    
    # Assertions
    assert "deep_dive" in res and len(res["deep_dive"]) > 20
    assert "current_affairs" in res and len(res["current_affairs"]) > 20
    assert "prelims_practice" in res and len(res["prelims_practice"]) > 20
    assert "history" in res and len(res["history"]) > 20
    assert "references" in res and len(res["references"]) > 5
    print("✅ TEST 1 PASSED!")

async def test_pdf_processing():
    print("\n" + "="*60)
    print("TEST 2: Digital PDF X-Ray Processing")
    print("="*60)
    
    # Create a small valid test PDF in memory
    import fitz
    doc = fitz.open()
    page = doc.new_page()
    sample_text = """
    NATIONAL DISASTER MANAGEMENT AND SDRF ALLOCATIONS
    
    Under Section 48(1)(a) of the Disaster Management Act 2005, each State maintains a State Disaster Response Fund (SDRF).
    The Central Government contributes 75% for general category States and 90% for North Eastern and Himalayan States.
    Additionally, the State Disaster Mitigation Fund (SDMF) was operationalized following the 15th Finance Commission recommendations.
    Local bodies including Panchayats and Urban Local Bodies play a frontline role during natural disasters like heatwaves and floods.
    State Executive Committees headed by Chief Secretaries are statutorily mandated to oversee fund deployment.
    """
    page.insert_text((50, 72), sample_text, fontsize=11)
    pdf_bytes = doc.tobytes()
    doc.close()
    
    upload = UploadFile(
        file=io.BytesIO(pdf_bytes),
        filename="test_disaster_management.pdf",
        headers={"content-type": "application/pdf"}
    )
    
    t0 = time.perf_counter()
    res = await xray_process_file(file=upload, subject="polity")
    t1 = time.perf_counter()
    
    print(f"-> PDF Processed in {(t1 - t0):.2f} seconds")
    print(f"-> Extracted Document Title: '{res.get('document_title')}'")
    print(f"-> Total Sentences: {len(res.get('sentences', []))}")
    print(f"-> Yellow Highlights: {len(res.get('yellow_highlights', []))}")
    print(f"-> Blue Highlights: {res.get('blue_highlights', [])}")
    print(f"-> Dictionary Terms: {[d.get('word') for d in res.get('dictionary', [])]}")
    
    # Validate payload contract for Web and Mobile
    assert "extracted_text" in res and len(res["extracted_text"]) > 50
    assert "sentences" in res and len(res["sentences"]) > 0
    assert "yellow_highlights" in res and len(res["yellow_highlights"]) >= 1
    assert "dictionary" in res and len(res["dictionary"]) >= 1
    assert "document_title" in res and len(res["document_title"]) > 0
    
    # Check that yellow sentences have full UPSC payloads
    yellow_sents = [s for s in res["sentences"] if s.get("is_key_insight")]
    assert len(yellow_sents) >= 1
    for s in yellow_sents:
        p = s.get("payload", {})
        assert "deep_dive" in p
        assert "current_affairs" in p
        assert "prelims_practice" in p
        assert "history" in p
        assert "references" in p
    
    print("✅ TEST 2 PASSED!")

async def test_concurrent_multi_student_load():
    print("\n" + "="*60)
    print("TEST 3: Concurrent Multi-Student Load (4 simultaneous users)")
    print("="*60)
    
    statements = [
        ("The Monetary Policy Committee (MPC) constitutes 6 members under RBI Act Section 45ZB.", "economy", "Monetary Policy & Inflation Targeting"),
        ("Mangroves act as natural bio-shields against coastal storm surges and cyclonic winds.", "environment", "Coastal Ecosystems & Adaptation"),
        ("The Kesavananda Bharati case (1973) established the Basic Structure doctrine of the Constitution.", "polity", "Judicial Review & Fundamental Rights"),
        ("The Treaty of Salbai (1782) ended the First Anglo-Maratha War establishing British influence.", "history", "Modern Indian History - Anglo-Maratha Wars")
    ]
    
    async def _simulated_student(idx, sent, subj, heading):
        t_start = time.perf_counter()
        req = XRayQueryRequest(sentence=sent, subject=subj, section_heading=heading, local_context=sent + " Relevant chapter context.")
        res = await xray_query(req)
        t_end = time.perf_counter()
        print(f"  [Student {idx+1}] Subject: {subj.upper()} completed in {(t_end - t_start):.2f}s | Title/Topic: {sent[:40]}...")
        assert res.get("deep_dive") and len(res.get("deep_dive")) > 20
        return t_end - t_start

    t0 = time.perf_counter()
    tasks = [_simulated_student(i, s[0], s[1], s[2]) for i, s in enumerate(statements)]
    durations = await asyncio.gather(*tasks)
    t_total = time.perf_counter() - t0
    
    print(f"-> All 4 Concurrent Student Queries finished in {t_total:.2f}s total (Avg: {sum(durations)/len(durations):.2f}s per student).")
    print("✅ TEST 3 PASSED!")

async def main():
    print("\n🚀 STARTING COMPREHENSIVE END-TO-END X-RAY VALIDATION 🚀\n")
    await test_single_sentence()
    await test_pdf_processing()
    await test_concurrent_multi_student_load()
    print("\n" + "="*60)
    print("🎉 ALL END-TO-END TESTS COMPLETED WITH 100% SUCCESS!")
    print("="*60 + "\n")

if __name__ == "__main__":
    asyncio.run(main())
