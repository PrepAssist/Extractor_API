def split_paragraphs(section: str):

    paragraphs = section.split("\n\n")

    return [p.strip() for p in paragraphs if p.strip()]
