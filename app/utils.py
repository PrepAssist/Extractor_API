import re

UPSC_KEYWORDS = [
    'heritage', 'architecture', 'monument', 'freedom struggle', 'revolt', 'renaissance',
    'monsoon', 'cyclone', 'earthquake', 'tsunami', 'el nino', 'la nina', 'urbanisation',
    'demography', 'migration', 'population', 'social empowerment', 'secularism',
    'constitution', 'parliament', 'supreme court', 'high court', 'judiciary', 'judicial review',
    'cabinet', 'bill', 'act', 'amendment', 'fundamental rights', 'dpsp', 'federalism',
    'centre-state', 'lok sabha', 'rajya sabha', 'governance', 'niti aayog', 'election commission',
    'cag', 'finance commission', 'panchayati raj', 'law commission', 'ordinance', 'tribunal',
    'bilateral', 'diplomacy', 'summit', 'g20', 'brics', 'quad', 'asean', 'unsc', 'united nations',
    'treaty', 'mou', 'geopolitics', 'indo-pacific', 'border dispute', 'sanctions', 'wto',
    'poverty', 'hunger', 'malnutrition', 'public health', 'education policy', 'scheme', 'yojana',
    'gdp', 'inflation', 'rbi', 'monetary policy', 'fiscal deficit', 'repo rate', 'npa',
    'banking', 'gst', 'taxation', 'export', 'import', 'trade deficit', 'forex', 'fdi',
    'agriculture', 'msp', 'farm policy', 'irrigation', 'manufacturing', 'infrastructure',
    'climate change', 'cop28', 'cop29', 'unfccc', 'ipcc', 'biodiversity', 'pollution', 'aqi',
    'renewable energy', 'solar energy', 'net zero', 'carbon emission', 'ramsar', 'national park',
    'wildlife protection', 'deforestation', 'conservation', 'green hydrogen',
    'isro', 'drdo', 'satellite', 'launch vehicle', 'missile', 'artificial intelligence',
    'semiconductor', 'quantum computing', 'biotechnology', 'vaccine', 'cybersecurity',
    'internal security', 'terrorism', 'left wing extremism', 'money laundering', 'coastal security',
    'probity', 'transparency', 'accountability', 'corruption', 'e-governance', 'citizen charter'
]

NOISE_PATTERNS = [
    r'------------------Page \(\d+\) Break------------------',
    r'Regd\.\s*No\.?:?\s*[A-Z0-9\/-]+',
    r'ISSN\s*[0-9-]+',
    r'Vol\.\s*\d+\s*No\.\s*\d+',
    r'Printed and Published by\s*.*',
    r'RNI\s*No\.?:?\s*[A-Z0-9\/-]+',
    r'https?:\/\/\S+',
    r'www\.\S+',
    r'email:\s*\S+@\S+',
    r'Phone:\s*\d{8,12}',
    r'Air Quality Index\s*:\s*\d+',
    r'Weather Forecast\s*:\s*.*',
    r'Cinema\s*\|\s*Movies\s*\|\s*Entertainment\s*\|',
    r'Horoscope\s*\|\s*Astrology\s*\|\s*Zodiac',
    r'Crossword\s*\|\s*Sudoku\s*\|\s*Word Search',
    r'Classifieds?\s*.*',
    r'Matrimonial\s*.*',
    r'Tender Notice\s*.*',
    r'Public Notice\s*.*',
    r'Stock Market Update\s*:?\s*BSE\s*SENSEX\s*.*',
    r'Bullion Rates\s*:?\s*Gold\s*.*',
    r'Match Summary\s*:?\s*.*',
    r'IPL \d+|Test Match|Premier League|T20 World Cup|Champions League'
]

def clean_newspaper_text(raw_text: str) -> str:
    if not raw_text:
        return ""

    cleaned = raw_text

    # Apply noise patterns
    for pattern in NOISE_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE | re.MULTILINE)

    # Remove lines that are purely numbers, single characters, or stock/table listings
    lines = cleaned.split("\n")
    filtered_lines = []
    
    date_pattern = re.compile(r'^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)', re.IGNORECASE)
    number_pattern = re.compile(r'^[\d\s.,\-\/]+$')
    
    for line in lines:
        trimmed = line.strip()
        if len(trimmed) < 5:
            continue
        if number_pattern.match(trimmed):
            continue
        if date_pattern.match(trimmed):
            continue
        filtered_lines.append(line)

    cleaned = "\n".join(filtered_lines)

    # Normalize excessive spaces and blank lines
    cleaned = re.sub(r'[ \t]+', ' ', cleaned)
    cleaned = re.sub(r'\n\s*\n\s*\n+', '\n\n', cleaned)
    cleaned = cleaned.strip()

    return cleaned

def score_and_filter_upsc_content(cleaned_text: str, target_max_chars: int = 20000) -> str:
    if not cleaned_text:
        return ""
    if len(cleaned_text) <= target_max_chars:
        return cleaned_text

    paragraphs = re.split(r'\n\n+', cleaned_text)
    
    scored_chunks = []

    editorial_pattern = re.compile(r'\b(editorial|lead article|op-ed|perspective|analysis|policy|supreme court|parliament|governance|isro|rbi)\b', re.IGNORECASE)
    noise_word_pattern = re.compile(r'\b(goal|wicket|stadium|match|trophy|actor|actress|box office|bollywood|police arrested|stolen|accident|vehicle)\b', re.IGNORECASE)

    for index, para in enumerate(paragraphs):
        text_lower = para.lower()
        score = 0

        # Check for keyword matches
        for keyword in UPSC_KEYWORDS:
            if keyword in text_lower:
                score += 2

        # Extra weight for editorial indicators
        if editorial_pattern.search(para):
            score += 3

        # Penalize likely sports or local news paragraphs
        if noise_word_pattern.search(para):
            score -= 5

        # Keep chunks with positive score or significant length
        if score > 0 or (len(para) > 200 and score >= 0):
            scored_chunks.append({
                'text': para.strip(),
                'score': score,
                'index': index
            })

    # Sort by score descending
    scored_chunks.sort(key=lambda x: x['score'], reverse=True)

    selected_chunks = []
    current_length = 0

    for chunk in scored_chunks:
        if current_length + len(chunk['text']) > target_max_chars:
            if current_length >= 12000:
                break
        selected_chunks.append(chunk)
        current_length += len(chunk['text'])

    # Restore original linear reading order
    selected_chunks.sort(key=lambda x: x['index'])

    final_filtered_text = "\n\n".join(c['text'] for c in selected_chunks)
    
    print(f"[Newspaper Cleaner] Reduced raw text from {len(cleaned_text)} chars to {len(final_filtered_text)} chars (~{len(final_filtered_text) // 4} tokens).")

    return final_filtered_text if len(final_filtered_text) > 500 else cleaned_text[:target_max_chars]
