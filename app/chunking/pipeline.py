import uuid
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter
from app.chunking.tokenizer import count_tokens

def process(markdown, document_id):
    if not markdown:
        return []
        
    headers_to_split_on = [
        ("#", "Header 1"),
        ("##", "Header 2"),
        ("###", "Header 3"),
    ]
    markdown_splitter = MarkdownHeaderTextSplitter(headers_to_split_on=headers_to_split_on)
    md_header_splits = markdown_splitter.split_text(markdown)

    chunk_size = 1000
    chunk_overlap = 200
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap
    )
    
    splits = text_splitter.split_documents(md_header_splits)
    
    chunks = []
    for idx, split in enumerate(splits):
        text = split.page_content
        metadata = split.metadata
        
        # Determine heading from metadata if available
        heading = ""
        if "Header 1" in metadata:
            heading = metadata["Header 1"]
        elif "Header 2" in metadata:
            heading = metadata["Header 2"]
        elif "Header 3" in metadata:
            heading = metadata["Header 3"]
            
        chunks.append({
            "chunk_id": f"{document_id}_chunk_{idx}",
            "document_id": document_id,
            "heading": heading,
            "page": 0,
            "text": text,
            "token_count": count_tokens(text),
            "metadata": metadata
        })
        
    return chunks
