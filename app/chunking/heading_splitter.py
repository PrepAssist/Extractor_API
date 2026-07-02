import re


def split_by_headings(markdown: str):

    pattern = r'(?=^#{1,6}\s+)'

    sections = re.split(pattern, markdown, flags=re.MULTILINE)

    return [section.strip() for section in sections if section.strip()]
