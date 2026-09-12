import re

UPSC_SUBJECT_CATEGORIES = {
    'POLITY_GOVERNANCE': [
        'constitution', 'parliament', 'supreme court', 'high court', 'judiciary', 'judicial review',
        'collegium', 'executive', 'legislature', 'governor', 'speaker', 'cabinet', 'bill', 'act',
        'amendment', 'fundamental rights', 'dpsp', 'federalism', 'centre-state', 'lok sabha',
        'rajya sabha', 'niti aayog', 'election commission', 'cag', 'finance commission',
        'panchayati raj', 'law commission', 'ordinance', 'tribunal', 'delimitation',
        'constitutional bench', 'representation of people act', 'rpa', 'anti-defection'
    ],
    'ECONOMY_FINANCE': [
        'gdp', 'inflation', 'rbi', 'monetary policy', 'fiscal deficit', 'repo rate', 'npa',
        'banking', 'gst', 'taxation', 'export', 'import', 'trade deficit', 'forex', 'fdi',
        'sebi', 'debt', 'capital expenditure', 'supply chain', 'manufacturing', 'msme',
        'employment', 'labour reforms', 'current account deficit', 'disinvestment', 'fiscal policy'
    ],
    'AGRICULTURE_RURAL': [
        'agriculture', 'msp', 'minimum support price', 'farm policy', 'farmers', 'crop yield',
        'irrigation', 'fertilizer', 'pm kisan', 'agri-tech', 'procurement', 'food security',
        'warehousing', 'apmc', 'organic farming', 'animal husbandry', 'horticulture',
        'seed policy', 'kharif', 'rabi', 'soil health', 'pds', 'buffer stock'
    ],
    'ENVIRONMENT_GEOGRAPHY': [
        'climate change', 'cop28', 'cop29', 'unfccc', 'ipcc', 'biodiversity', 'pollution', 'aqi',
        'air quality', 'renewable energy', 'solar energy', 'net zero', 'carbon emission', 'ramsar',
        'national park', 'wildlife protection', 'deforestation', 'conservation', 'green hydrogen',
        'monsoon', 'cyclone', 'earthquake', 'tsunami', 'el nino', 'la nina', 'river basin',
        'water stress', 'geography', 'landslide', 'soil degradation', 'glacier', 'extreme weather'
    ],
    'SCIENCE_TECH_DEFENSE': [
        'isro', 'drdo', 'satellite', 'launch vehicle', 'missile', 'artificial intelligence',
        'semiconductor', 'quantum computing', 'biotechnology', 'genomics', 'vaccine',
        'cybersecurity', 'defense equipment', 'army', 'navy', 'air force', 'space exploration',
        'nuclear energy', 'health research', 'deep tech', 'spacecraft', 'supercomputer'
    ],
    'HISTORY_CULTURE': [
        'heritage', 'architecture', 'monument', 'freedom struggle', 'revolt', 'renaissance',
        'archaeology', 'asi', 'excavation', 'museum', 'sculpture', 'painting', 'temple',
        'ancient', 'medieval', 'unesco site', 'manuscript', 'classical dance', 'handicraft',
        'literature', 'inscription', 'numismatics'
    ],
    'SOCIOLOGY_SOCIAL_ISSUES': [
        'sociology', 'caste system', 'gender equality', 'women empowerment', 'child labor',
        'elderly care', 'disability rights', 'social stratification', 'urban sociology',
        'rural distress', 'kinship', 'social movements', 'secularism', 'communal harmony',
        'poverty', 'hunger', 'malnutrition', 'public health', 'education policy', 'yojana',
        'vulnerable sections', 'social empowerment', 'demography', 'migration'
    ],
    'ANTHROPOLOGY_TRIBAL': [
        'anthropology', 'indigenous tribes', 'pvtg', 'pvtgs', 'tribal rights', 'forest rights act',
        'anthropological study', 'human evolution', 'tribal welfare', 'ethnic groups',
        'indigenous knowledge', 'tribal culture', 'scheduled tribes', 'ethnography',
        'fifth schedule', 'sixth schedule', 'fra'
    ],
    'PUBLIC_ADMIN_ETHICS': [
        'public administration', 'bureaucracy', 'administrative reforms', 'arc report',
        'probity', 'transparency', 'accountability', 'corruption', 'e-governance',
        'citizen charter', 'whistleblower', 'code of conduct', 'public service ethics',
        'civil service neutrality', 'delegated legislation', 'good governance'
    ],
    'INTERNATIONAL_RELATIONS': [
        'bilateral', 'diplomacy', 'summit', 'g20', 'brics', 'quad', 'asean', 'unsc', 'united nations',
        'treaty', 'mou', 'geopolitics', 'indo-pacific', 'border dispute', 'sanctions', 'wto',
        'internal security', 'terrorism', 'left wing extremism', 'money laundering',
        'coastal security', 'maritime security'
    ]
}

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
    r'IPL \d+|Test Match|Premier League|T20 World Cup|Champions League|Wimbledon|Olympics',
    r'TIMES OF INDIA|THE HINDU|TH-DELHI|TH-MUMBAI|TH-CHENNAI|TOI CITY|TIMES NATION|ETIMES|PAGE 3'
]

def clean_newspaper_text(raw_text: str) -> str:
    if not raw_text:
        return ""

    cleaned = raw_text

    # Apply noise patterns
    for pattern in NOISE_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE | re.MULTILINE)

    date_pattern = re.compile(r'^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)', re.IGNORECASE)
    number_pattern = re.compile(r'^[\d\s.,\-\/]+$')

    # Split by paragraph blocks so paragraph separation is strictly preserved
    paragraphs = re.split(r'\n\s*\n+', cleaned)
    cleaned_paragraphs = []

    for para in paragraphs:
        lines = para.split("\n")
        filtered_lines = []
        for line in lines:
            trimmed = line.strip()
            if len(trimmed) < 4:
                continue
            if number_pattern.match(trimmed):
                continue
            if date_pattern.match(trimmed):
                continue
            filtered_lines.append(trimmed)

        if filtered_lines:
            para_text = " ".join(filtered_lines)
            if len(para_text) > 40:
                cleaned_paragraphs.append(para_text)

    cleaned = "\n\n".join(cleaned_paragraphs)
    # Normalize excessive spaces and blank lines
    cleaned = re.sub(r'[ \t]+', ' ', cleaned)
    cleaned = re.sub(r'\n\s*\n\s*\n+', '\n\n', cleaned)
    return cleaned.strip()

def score_and_filter_upsc_content(cleaned_text: str, target_max_chars: int = 120000) -> str:
    if not cleaned_text:
        return ""
    if len(cleaned_text) <= target_max_chars:
        return cleaned_text

    paragraphs = re.split(r'\n\n+', cleaned_text)
    
    category_buckets = {cat: [] for cat in UPSC_SUBJECT_CATEGORIES.keys()}
    category_buckets['OTHER_UPSC'] = []

    editorial_pattern = re.compile(r'\b(editorial|lead article|op-ed|text & context|times evoke|perspective|analysis|policy|supreme court|parliament|governance|isro|rbi|niti aayog|cabinet)\b', re.IGNORECASE)
    noise_word_pattern = re.compile(r'\b(goal|wicket|stadium|match|trophy|actor|actress|box office|bollywood|police arrested|stolen|accident|vehicle)\b', re.IGNORECASE)

    for index, para in enumerate(paragraphs):
        text_lower = para.lower()
        highest_cat_hits = 0
        primary_cat = 'OTHER_UPSC'
        matched_cats = []
        total_score = 0

        for cat_key, keywords in UPSC_SUBJECT_CATEGORIES.items():
            cat_hits = sum(1 for kw in keywords if kw in text_lower)
            if cat_hits > 0:
                matched_cats.append(cat_key)
                total_score += cat_hits * 2
                if cat_hits > highest_cat_hits:
                    highest_cat_hits = cat_hits
                    primary_cat = cat_key

        if editorial_pattern.search(para):
            total_score += 4

        if noise_word_pattern.search(para):
            total_score -= 6

        if total_score > 0 or (len(para) > 200 and len(matched_cats) > 0):
            chunk = {
                'text': para.strip(),
                'score': max(total_score, 1),
                'index': index,
                'primary_category': primary_cat,
                'matched_categories': matched_cats
            }
            category_buckets[primary_cat].append(chunk)

    for cat_key in category_buckets:
        category_buckets[cat_key].sort(key=lambda x: x['score'], reverse=True)

    category_caps = {
        'INTERNATIONAL_RELATIONS': 8,
        'POLITY_GOVERNANCE': 12,
        'ECONOMY_FINANCE': 12,
        'AGRICULTURE_RURAL': 10,
        'ENVIRONMENT_GEOGRAPHY': 12,
        'SCIENCE_TECH_DEFENSE': 10,
        'HISTORY_CULTURE': 10,
        'SOCIOLOGY_SOCIAL_ISSUES': 10,
        'ANTHROPOLOGY_TRIBAL': 10,
        'PUBLIC_ADMIN_ETHICS': 10,
        'OTHER_UPSC': 8
    }

    category_selected_counts = {cat: 0 for cat in category_caps.keys()}
    category_order = [
        'POLITY_GOVERNANCE', 'ECONOMY_FINANCE', 'AGRICULTURE_RURAL',
        'ENVIRONMENT_GEOGRAPHY', 'SCIENCE_TECH_DEFENSE', 'HISTORY_CULTURE',
        'SOCIOLOGY_SOCIAL_ISSUES', 'ANTHROPOLOGY_TRIBAL', 'PUBLIC_ADMIN_ETHICS',
        'INTERNATIONAL_RELATIONS', 'OTHER_UPSC'
    ]

    selected_chunks = []
    current_length = 0
    added_in_pass = True

    while added_in_pass and current_length < target_max_chars:
        added_in_pass = False
        for cat_key in category_order:
            bucket = category_buckets[cat_key]
            max_allowed = category_caps.get(cat_key, 3)
            already_picked = category_selected_counts[cat_key]

            if already_picked < max_allowed and len(bucket) > 0:
                next_chunk = bucket.pop(0)
                selected_chunks.append(next_chunk)
                category_selected_counts[cat_key] += 1
                current_length += len(next_chunk['text'])
                added_in_pass = True

                if current_length >= target_max_chars:
                    break

    selected_chunks.sort(key=lambda x: x['index'])
    final_filtered_text = "\n\n".join(c['text'] for c in selected_chunks)

    print(f"[Newspaper Cleaner] Multi-Subject Balanced Extraction: Reduced raw text from {len(cleaned_text)} to {len(final_filtered_text)} chars (~{len(final_filtered_text) // 4} tokens). Subject Breakdown: {category_selected_counts}")

    return final_filtered_text if len(final_filtered_text) > 500 else cleaned_text[:target_max_chars]
