import os
import sys
import time
import json
import uuid
from typing import List, Dict, Any
from dotenv import load_dotenv

# Ensure Extractor root is in Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
load_dotenv()

from app.config.settings import settings
from app.services.embedding_service import embedding_service
from app.services.retrieval_service import retrieval_service
from google import genai
from google.genai import types

TOPICS = [
    # --- FDS: Federal Devolution & Structures / Fundamental Foundations ---
    {
        "domain": "FDS",
        "subject": "polity",
        "title": "Constitutional Fiscal Federalism (Articles 268-281, 270, 275)",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Constitutional Fiscal Federalism in India. Cover Articles 268, 269, 269A, 270 (divisible pool of taxes), 271 (Cess and Surcharges and state revenue concerns), 275 (Grants-in-aid to states, statutory grants), and 282 (Discretionary grants). Discuss Consolidated Fund of India vs State Consolidated Funds, taxation powers distribution, and the impact of Article 271 surcharges on the divisible pool."
    },
    {
        "domain": "FDS",
        "subject": "polity",
        "title": "Finance Commission Devolution Architecture (14th, 15th, 16th FC)",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on the Finance Commission of India (Article 280). Detail the 16th Finance Commission mandate under Dr. Arvind Panagariya and 15th FC under N.K. Singh. Explain the 41% vertical devolution formula (1% adjustment for J&K/Ladakh UTs). Provide full details of the 6 horizontal devolution criteria: Income Distance (45%), Population (2011 census 15%), Area (15%), Forest & Ecology (10%), Demographic Performance (12.5%), and Tax Effort (2.5%). Explain performance-based incentives."
    },
    {
        "domain": "FDS",
        "subject": "polity",
        "title": "Disaster Management Financing & Calamity Funds (DM Act 2005 Section 48)",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Disaster Management Financing under the Disaster Management Act 2005. Detail Section 48 statutory funds: State Disaster Response Fund (SDRF) with 75:25 Centre-State funding for general states and 90:10 for Himalayan/NE states; National Disaster Response Fund (NDRF); State Disaster Mitigation Fund (SDMF) and NDMF operationalized after the 15th Finance Commission. Detail the roles of State Executive Committees headed by Chief Secretaries, MHA notification norms, and recovery/reconstruction allocations."
    },
    {
        "domain": "FDS",
        "subject": "polity",
        "title": "Centrally Sponsored Schemes (CSS) vs Central Sector Schemes & Restructuring",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Centrally Sponsored Schemes (CSS) vs Central Sector Schemes. Detail the B.K. Chaturvedi and NITI Aayog Sub-Group recommendations on CSS restructuring. Explain Core of Core Schemes (MGNREGA, NSAP), Core Schemes (PM Krishi Sinchayee, Samagra Shiksha), and Optional Schemes. Detail 60:40 and 90:10 funding ratios, the 25% flexi-fund rule, and Single Nodal Agency (SNA) portal for just-in-time fund releases."
    },
    {
        "domain": "FDS",
        "subject": "polity",
        "title": "Inter-State Relations, Sarkaria & Punchhi Commissions",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Centre-State Relations and Commissions in India. Detail the Sarkaria Commission (1983-87) and Punchhi Commission (2007-10) recommendations on Governor appointment and tenure, Article 356 emergency invocation safeguards, S.R. Bommai judgment (1994), Inter-State Council under Article 263, Inter-State River Water Disputes under Article 262, and Zonal Councils under the States Reorganisation Act 1956."
    },
    {
        "domain": "FDS",
        "subject": "economy",
        "title": "GST Council, Compensation Cess & Cooperative Federalism (Article 279A)",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on the Goods and Services Tax (GST) Council under Article 279A. Detail the voting mechanism: Union Government has 1/3 weightage, all States combined have 2/3 weightage, with a 3/4 supermajority required for decisions. Discuss the GST Compensation Cess regime, post-2022 transition challenges, Supreme Court Mohit Minerals ruling on non-binding nature of Council recommendations, and inverted duty structure reforms."
    },
    {
        "domain": "FDS",
        "subject": "economy",
        "title": "Fiscal Responsibility and Budget Management (FRBM) Act & Debt Rules",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on the FRBM Act 2003 and fiscal consolidation architecture. Detail the N.K. Singh FRBM Review Committee recommendations: Debt-to-GDP targets (60% total: 40% Centre, 20% States), Fiscal Deficit targets (3% of GDP), and Revenue Deficit management. Explain the Escape Clauses (Section 4(2)) for national security, war, severe calamity, and structural reforms with a 0.5% GDP deviation limit."
    },
    {
        "domain": "FDS",
        "subject": "polity",
        "title": "Fundamental Rights, Directive Principles & Basic Structure Doctrine",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Fundamental Rights (Part III, Articles 12-35), Directive Principles of State Policy (Part IV, Articles 36-51), and Fundamental Duties (Part IVA, Article 51A, Swaran Singh Committee). Detail the evolution of Basic Structure Doctrine (Shankari Prasad, Golaknath, Kesavananda Bharati 1973, Minerva Mills 1980), judicial review under Articles 32 and 226, and the doctrine of harmonious construction."
    },

    # --- EAU: Environment, Agriculture & Urbanization / Economic Units ---
    {
        "domain": "EAU",
        "subject": "environment",
        "title": "Environmental Legislation, WPA 1972 & Forest Conservation Act",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on core Indian Environmental Laws. Detail the Wildlife Protection Act 1972 (2022 Amendment: reduction of schedules to 4, CITES Appendix alignment, invasive alien species management), Environment Protection Act 1986 (umbrella legislation, Section 3 powers), Forest (Conservation) Amendment Act 2023 (100km border exemption, zoo/safari inclusion), and the National Green Tribunal (NGT Act 2010, Section 14 jurisdiction, polluter pays principle)."
    },
    {
        "domain": "EAU",
        "subject": "environment",
        "title": "Climate Change Frameworks, Carbon Markets & India's NDCs",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Climate Change frameworks and India's international commitments. Detail India's Updated NDCs (Panchamrit goals: 500 GW non-fossil capacity by 2030, 50% electric power from renewables, 1 billion tonne cumulative carbon reduction, 45% reduction in GDP emission intensity by 2030 vs 2005 levels, Net Zero by 2070). Detail the Carbon Credit Trading Scheme (CCTS) under Energy Conservation (Amendment) Act 2022, Green Credit Rules 2023, and Article 6 of the Paris Agreement."
    },
    {
        "domain": "EAU",
        "subject": "environment",
        "title": "Biodiversity Conservation, CAMPA Act & Ramsar Wetlands",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Biodiversity conservation frameworks in India. Detail the Biological Diversity Act 2002 and 2023 Amendment (NBA, SBBs, BMCs, Access and Benefit Sharing ABS norms, AYUSH practitioner exemptions). Detail the CAMPA Act 2016 (National and State Compensatory Afforestation Funds, 90:10 fund split). Detail the Ramsar Convention on Wetlands (Montreux Record, Wetlands Conservation and Management Rules 2017) and Biosphere Reserve zoning (Core, Buffer, Transition)."
    },
    {
        "domain": "EAU",
        "subject": "economy",
        "title": "Agricultural Pricing Architecture: MSP, CACP & Cost Formulas",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Agricultural Price Policy in India. Detail the Commission for Agricultural Costs and Prices (CACP) statutory role, 22 mandated crops plus Fair and Remunerative Price (FRP) for Sugarcane (Sugar Control Order 1966). Detail the three cost concepts: A2 (actual paid-out costs), A2+FL (paid-out costs + family labour value), and C2 (comprehensive cost including land rent and capital interest). Explain the Swaminathan Commission recommendation of MSP at C2 + 50% vs government formula of A2+FL + 50%."
    },
    {
        "domain": "EAU",
        "subject": "economy",
        "title": "Agricultural Subsidies, NBS Fertilizer Regime & Soil Management",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Agricultural Inputs and Subsidies in India. Detail the Nutrient Based Subsidy (NBS) regime for Phosphatic and Potassic (P&K) fertilizers vs Urea Maximum Retail Price (MRP) statutory control. Discuss balanced N:P:K ratio distortions (4:2:1 optimal vs actual), Nano Urea & Nano DAP developments, PM-PRANAM scheme for chemical fertilizer reduction, PM Krishi Sinchayee Yojana (PMKSY - Per Drop More Crop micro-irrigation), and Soil Health Card scheme."
    },
    {
        "domain": "EAU",
        "subject": "economy",
        "title": "Agri-Marketing, Credit Architecture & Food Security (NFSA 2013)",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Agricultural Marketing, Agri-Credit, and Food Security in India. Detail the National Agriculture Market (e-NAM), Model APMC and APLM acts, Priority Sector Lending (PSL) 18% agriculture target (10% for small/marginal farmers), Kisan Credit Card (KCC) interest subvention, PMFBY crop insurance actuarial premium rates (2% Kharif, 1.5% Rabi, 5% Commercial), and National Food Security Act 2013 (Antyodaya Anna Yojana, Priority Households, PM-GKAY integration)."
    },
    {
        "domain": "EAU",
        "subject": "economy",
        "title": "WTO Agreement on Agriculture (AoA) & Domestic Support Boxes",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on the WTO Agreement on Agriculture (AoA) and India's trade policy. Detail the three pillars: Market Access, Export Subsidies, and Domestic Support. Detail Domestic Support Boxes: Green Box (non-trade distorting, research, direct income support without limit), Blue Box (production-limiting subsidies), and Amber Box (trade-distorting price support, 10% de minimis limit for developing nations). Explain the Bali Ministerial Peace Clause (2013) for public stockholding for food security, and Special Safeguard Mechanism (SSM)."
    },
    {
        "domain": "EAU",
        "subject": "polity",
        "title": "Urbanization Governance, 74th Amendment & Urban Financing",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Urban Governance and Regional Planning in India. Detail the 74th Constitutional Amendment Act 1992 (12th Schedule 18 functional items, Ward Committees, Metropolitan Planning Committees, District Planning Committees). Detail major urban missions: AMRUT 2.0 (universal water supply & septage management), Smart Cities Mission, PM Awas Yojana (Urban - CLSS, AHP, BLC verticals), Swachh Bharat Mission Urban 2.0. Explain Municipal Bonds (SEBI municipal bond regulations, credit ratings) and Urban Heat Island (UHI) & Urban Flood mitigation strategies."
    },
    {
        "domain": "EAU",
        "subject": "economy",
        "title": "Monetary Policy Committee & Key Regulatory Units (SEBI, CCI)",
        "prompt": "Write a dense, authoritative, master UPSC study compendium on Macroeconomic Regulatory Bodies in India. Detail the Monetary Policy Committee (Section 45ZB of RBI Act 1934, composition 6 members, 4% +/- 2% CPI inflation target band, quorum, voting rules). Detail the Securities and Exchange Board of India (SEBI Act 1992, powers of civil court, market regulation), Competition Commission of India (Competition Act 2002, anti-competitive agreements, abuse of dominant position, combination regulation), and the Insolvency and Bankruptcy Code 2016 (IBBI, CIRP timeline, NCLT adjudication)."
    }
]

def chunk_text(text: str, chunk_size: int = 800) -> List[str]:
    chunks = []
    paragraphs = text.split("\n\n")
    current_chunk = ""
    for p in paragraphs:
        clean_p = p.strip()
        if not clean_p:
            continue
        if len(current_chunk) + len(clean_p) > chunk_size:
            if len(current_chunk) >= 100:
                chunks.append(current_chunk.strip())
            current_chunk = clean_p
        else:
            current_chunk += "\n\n" + clean_p if current_chunk else clean_p
    if len(current_chunk) >= 80:
        chunks.append(current_chunk.strip())
    return chunks

async def generate_topic_content(client: genai.Client, topic_info: Dict[str, Any]) -> str:
    print(f"\n[AI GENERATOR] Synthesizing [{topic_info['domain']}] {topic_info['title']}...")
    prompt = f"""You are India's foremost UPSC Professor and Master Syllabus Authority.
Produce a comprehensive, rigorous, dense, and deeply substantive academic reference chapter on this topic:
Topic: {topic_info['title']}

{topic_info['prompt']}

CRITICAL FORMATTING GUIDELINES:
1. Provide precise statutory sections, constitutional articles, committee recommendations, and empirical percentages.
2. Structure with clean Markdown headings (## and ###).
3. Provide deep analytical explanations, constitutional origins, and recent policy updates.
4. Output textbook-grade quality without any conversational filler or preambles.
"""
    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.15,
                max_output_tokens=4000
            )
        )
        return response.text.strip()
    except Exception as e:
        print(f"[ERROR generating {topic_info['title']}]: {e}")
        return ""

async def main():
    print("=" * 70)
    print("🚀 STARTING AI KNOWLEDGE SEEDING PIPELINE FOR FDS & EAU 🚀")
    print(f"Target Pinecone Index: '{settings.XRAY_INDEX}' (Dimensions: {settings.XRAY_DIMENSION})")
    print("=" * 70)

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not api_key:
        print("ERROR: GEMINI_API_KEY is missing from environment.")
        return

    client = genai.Client(api_key=api_key)
    
    # Check Pinecone connection
    xray_index = retrieval_service._get_xray_index()
    if not xray_index:
        print(f"ERROR: Could not connect to Pinecone index '{settings.XRAY_INDEX}'")
        return

    all_chunks_data = []

    # 1. Generate Content for all 17 FDS & EAU Topics
    for i, topic in enumerate(TOPICS):
        content = await generate_topic_content(client, topic)
        if not content:
            print(f"Skipping topic {topic['title']} due to generation failure.")
            continue

        raw_chunks = chunk_text(content, chunk_size=750)
        print(f"  -> Generated {len(raw_chunks)} substantive chunks.")
        
        for c_idx, chunk in enumerate(raw_chunks):
            all_chunks_data.append({
                "chunk_text": chunk,
                "domain": topic["domain"],
                "subject": topic["subject"].lower(),
                "topic": topic["title"],
                "chunk_index": c_idx,
                "source": "ai_fds_eau_master_v1"
            })

    total_chunks = len(all_chunks_data)
    print(f"\n[TOTAL CHUNKS TO VECTORIZE & INDEX]: {total_chunks}")

    # 2. Batch Embed & Upsert in batches of 30
    batch_size = 30
    upsert_count = 0

    for i in range(0, total_chunks, batch_size):
        batch = all_chunks_data[i:i+batch_size]
        texts_to_embed = []
        for item in batch:
            q = f"Subject: {item['subject'].title()} - {item['topic']} ({item['domain']}). Content: {item['chunk_text']}"
            texts_to_embed.append(q)

        print(f"\n[EMBEDDING BATCH {i//batch_size + 1}/{(total_chunks + batch_size - 1)//batch_size}] Vectorizing {len(texts_to_embed)} chunks at {settings.XRAY_DIMENSION} dimensions...")
        try:
            vectors = embedding_service.embed_batch_xray(texts_to_embed)
        except Exception as e:
            print(f"[EMBED ERROR]: {e}")
            continue

        pinecone_records = []
        for idx, item in enumerate(batch):
            vec = vectors[idx]
            if len(vec) != settings.XRAY_DIMENSION:
                print(f"Dimension mismatch on chunk {idx}: {len(vec)} != {settings.XRAY_DIMENSION}")
                continue

            record_id = f"fds_eau_{item['domain'].lower()}_{item['subject']}_{i+idx}_{str(uuid.uuid4())[:8]}"
            pinecone_records.append({
                "id": record_id,
                "values": vec,
                "metadata": {
                    "content": item["chunk_text"],
                    "subject": item["subject"],
                    "domain": item["domain"],
                    "topic": item["topic"],
                    "source": item["source"],
                    "timestamp": time.time(),
                    "type": "reference_material"
                }
            })

        if pinecone_records:
            xray_index.upsert(vectors=pinecone_records, namespace=settings.XRAY_NAMESPACE)
            upsert_count += len(pinecone_records)
            print(f"  ✅ Upserted {len(pinecone_records)} vectors to Pinecone index '{settings.XRAY_INDEX}' (Total: {upsert_count}/{total_chunks})")

    print("\n" + "=" * 70)
    print(f"🎉 SEEDING COMPLETE! Successfully indexed {upsert_count} high-density FDS & EAU vectors into '{settings.XRAY_INDEX}'!")
    print("=" * 70)

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
