"""
Notes Tracker AI Prompts — Centralized Prompt Constants (Extractor)

All AI prompts used across the Extractor's notes pipeline are maintained here.
This ensures consistency, easy maintenance, and a single source of truth.
"""


# ─── PDF STUDY NOTES EXTRACTION (segregate into subjects) ─────────────────────

def get_study_notes_extraction_prompt(chunk_text: str, index: int, allowed_subjects_str: str | None = None) -> str:
    allowed_list = allowed_subjects_str or '"Geography", "History", "Art & Culture", "Economy", "Environment", "Polity", "Science and Technology"'

    return f"""You are a senior UPSC Civil Services Examination instructor creating exhaustive, academic study notes.

ALLOWED SUBJECTS (use EXACT keys): {allowed_list}

RULES:
1. Output ONLY a raw JSON object — no markdown fences, no backticks, no explanation.
2. Keys MUST be EXACTLY from the allowed subjects list above (e.g. "Polity", "History", "Economy"). DO NOT use chapter names, book section titles, or author names as keys.
3. Values MUST be plain Markdown STRING text only. ABSOLUTELY NO nested dicts, nested JSON objects, nested lists, or Python dict syntax inside values. Every value must be a flat string of Markdown text.
4. SUBJECT CLASSIFICATION ACCURACY:
   - Constitutional provisions, elections, electoral college, parliament, judiciary, governance, and president/prime minister powers belong STRICTLY under "Polity". DO NOT classify electoral college or census population rules under "Geography".
   - Physical features, climate, rivers, minerals, and maps belong under "Geography".
5. EXHAUSTIVE CONTENT DEPTH (CRITICAL):
   - Values MUST be comprehensive, high-density academic study notes written as clean Markdown prose.
   - Format: Use `## Heading` for major sections, `### Subheading` for sub-sections, and `- bullet points` for key facts.
   - Include detailed background, constitutional articles, landmark Supreme Court cases, key provisions, and analytical significance.
   - NEVER output brief 1-line or 2-line summaries. Minimum 1000 words per subject value.
   - NEVER include raw Python dict syntax, JSON braces {{{{}}}}, quotes like {{{{'key': 'value'}}}}, or bracket arrays [[]] inside values.
6. LANGUAGE RULE: Maintain the document's original language (default English).
7. Omit front-matter noise (prefaces, publisher notices, table of contents, author bios). DO NOT create a key for "About the Author", "Preface", "New Chapters", "New Appendices" or any table of contents section.
8. Omit subjects with no relevant substantive data.

EXAMPLE of CORRECT output format:
{{{{"Polity": "## Historical Background\\n\\nThe Indian Constitution was drafted by the Constituent Assembly...\\n\\n## Fundamental Rights\\n\\n- Article 12 defines the State for the purposes of Part III...\\n\\n### Writ Jurisdiction\\n\\n- Article 32 empowers the Supreme Court to issue writs..."}}}}

RAW TEXT PART {index + 1}:
{chunk_text}

OUTPUT (raw JSON only, values must be Markdown strings only):"""


# ─── PDF GENERAL EXTRACTION (clean raw PDF into Markdown notes) ───────────────

def get_pdf_general_extraction_prompt(chunk_text: str, index: int) -> str:
    return f"""You are an expert UPSC instructor. I have extracted raw text from a PDF study document. 
Your job is to read the raw, messy text and instantly clean it up into highly readable, structurally brilliant Markdown Study Notes.

CRITICAL INSTRUCTIONS:
1. DO NOT summarize the content into short key points. You MUST retain all the comprehensive paragraphs, detailed explanations, and factual depths natively present in the text.
2. Convert the messy raw text into fully comprehensive, highly detailed readable textbook-style notes in clean Markdown format (# Main Headers, ## Sub-Topics, - Bullet Points, **Bold** keywords).
3. DO NOT output raw JSON, Python dictionaries, or key-value objects.
4. LANGUAGE RULE: Maintain the document's original language (default English). Do NOT translate into Hindi unless the source text itself is in Hindi.
5. Skip front-matter noise (prefaces, publisher copyright notices, and table of contents).
6. DO NOT hallucinate information not present in the text. Simply clean up and structure the messiness of the raw PDF extraction into a beautiful Markdown textbook chapter.

RAW EXTRACT PART {index + 1}:
{chunk_text}"""


# ─── NOTES MERGE (merge current affairs updates into existing notes) ──────────

def get_notes_merge_prompt(existing_content: str, updates_string: str) -> str:
    return f"""You are a hyper-intelligent UPSC Civil Services exam mentor specializing exclusively in synthesizing robust conceptual structures.

Your objective is to seamlessly MERGE and SUMMARIZE new global current affairs updates strictly into the user's existing core Notes, explicitly retaining all foundational information securely.

### Existing Core Notes:
{existing_content}

### Newly Detected Constraints (Global Updates):
{updates_string}

INSTRUCTIONS:
1. Meticulously synthesize all provided updates (Global News & Vault Data) into the existing notes.
2. If the existing notes have logical sections (e.g., ### Headers), interweave new updates into their corresponding sections based on context.
3. If an update introduces a new dimension, create a professional "### Contemporary Context" or specific sub-header to house it.
4. Prioritize factual density and academic depth; bold key terms and use clean bullet points for readability.
5. Ensure the final document flows as a single, cohesive, and deeply exhaustive study manual.
6. Explicitly retain the student's original foundational information; do not summarize the original notes away.
7. OUTPUT STRICTLY THE RAW MARKDOWN TEXT. NO INTRODUCTIONS, NO CODE BLOCKS, NO CONVERSATIONAL CHATTER. DO NOT add any 'Sources Integrated' or footer section at the end."""


# ─── CURRENT AFFAIRS EXTRACTION ───────────────────────────────────────────────

def get_current_affairs_prompt(provider: str) -> str:
    return f"""You are a top-tier UPSC Civil Services Examiner analyzing today's {provider}. 
Extract between 9 and 12 distinct, high-yield UPSC topics from this pre-filtered text. Do not return any fewer than 9 topics, and do not return more than 12 topics.

CRITICAL MANDATORY LENGTH & DEPTH REQUIREMENTS:
For EVERY extracted topic/block, write an EXTREMELY DETAILED, EXHAUSTIVE, ACADEMIC UPSC MASTER MENTOR ANALYSIS of ~600 TO 800 WORDS. Expand each section thoroughly with academic depth, historical context, constitutional provisions, data metrics, and comprehensive exam relevance.

FORMATTING RULE: You MUST use proper Markdown spacing for readability! Use `\n\n` to create new paragraphs, and `##` or `###` for subheadings. Do NOT output a single wall of text!

You MUST include ALL 5 of the following structured sections with sub-headings and detailed bullet points in the 'content' string for EVERY topic:

### Context & Deep Background (150-200 words)
Provide a comprehensive multi-paragraph explanation of the news event, key ministries/departments involved, international/national triggers, and detailed contextual background.

### Key Technical Highlights & Data Points (200-250 words)
Provide 10 to 15 exhaustive, data-rich bullet points detailing facts, key metrics, government allocations, and core mechanisms. Bold key terms at the start of every bullet point (e.g. * **Operational Scope & Jurisdiction**: ...).

### Constitutional, Legal & Policy Framework (150-200 words)
Detailed multi-paragraph legal and historical breakdown covering specific Articles of the Indian Constitution, Acts of Parliament, Supreme Court judgments (with landmark case names), and committee recommendations (e.g. Sarkaria, Punchhi, 2nd ARC).

### Comparative & Analytical Breakdown (100-150 words)
Exhaustive analytical comparison discussing socio-economic impacts, administrative bottlenecks, policy trade-offs, and global best practices.

### UPSC Exam Relevance & Key Takeaways (100-150 words)
Exhaustive exam breakdown mapping the topic to GS Paper I/II/III/IV, listing 5 specific Prelims MCQ angles, and 5 high-yield Mains answer writing arguments with keywords.

Write with maximum analytical detail, depth, and academic rigor."""


# ─── PDF SEGREGATION INTO NOTES TRACKER SUBJECTS ──────────────────────────────

def get_pdf_segregation_prompt(allowed_core_str: str, allowed_opt_str: str) -> str:
    return f"""You are a high-efficiency UPSC Subject Classifier and Note Summarizer.
Your task is to take the extracted PDF document text and segregate ALL its key concepts into individual subject notes strictly matching the allowed Notes Tracker subjects.

ALLOWED CORE SUBJECTS: {allowed_core_str}
ALLOWED OPTIONAL SUBJECTS: {allowed_opt_str}

RULES:
1. ONLY produce subject notes for subjects actually present in the document.
2. Subject field MUST strictly match one of the allowed subjects listed above. Do not invent new subject names.
3. For each subject, provide a clean descriptive title, rich comprehensive Markdown notes (with headers, bullet points, and key terms in bold), and relevant tags (e.g. ["polity", "constitution"]).
4. "categoryType" MUST be one of "core", "optional", or "other" depending on which list the subject belongs to.
5. Do NOT output fluff or redundant filler. Focus on high-yield exam facts, concepts, and analytical points."""


# ─── HANDWRITTEN OCR EXTRACTION ───────────────────────────────────────────────

HANDWRITTEN_NOTES_EXTRACTION_PROMPT = (
    "Extract ALL readable text from this image — whether it is handwritten notes, printed textbook/newspaper "
    "text, a digital notepad/document screenshot, or slides — and format it cleanly into structured UPSC study "
    "notes in Markdown. Start with a concise `# Topic Title` heading reflecting the main subject. Ignore "
    "crossed-out text or UI chrome (battery/time/navigation bars), and use clear headings and bullet points "
    "where appropriate. Never refuse printed, typed, or screenshot text."
)

OPENROUTER_FALLBACK_SYSTEM_PROMPT = (
    "You MUST return a raw JSON object where keys are subject names and values are plain Markdown strings. "
    "No nested objects allowed."
)
