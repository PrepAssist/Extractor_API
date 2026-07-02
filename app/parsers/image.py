import os
import io
import cv2
import numpy as np
from PIL import Image
from pathlib import Path
from dataclasses import asdict
from app.document.builder import build_document

# Global lazy initialization variable
ocr_engine = None

def extract_image(file_path: str):
    ext = Path(file_path).suffix.lower()
    
    # 1. Preprocess with OpenCV (cv2)
    # Read image
    img = cv2.imread(file_path)
    if img is None:
        raise ValueError("Failed to read image for preprocessing.")
        
    # Convert to grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    # Denoise
    denoised = cv2.fastNlMeansDenoising(gray, h=30)
    
    # Thresholding (Binarization) to make text pop
    _, binarized = cv2.threshold(denoised, 127, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    
    # Convert back to PIL Image (optional, but requested to utilize Pillow)
    pil_image = Image.fromarray(binarized)
    
    # Save to a temporary preprocessed path for RapidOCR
    temp_path = file_path + "_preprocessed.jpg"
    pil_image.save(temp_path)
    
    try:
        # 2. Extract with RapidOCR (ONNX runtime port of PaddleOCR to bypass macOS paddlepaddle bugs)
        global ocr_engine
        if ocr_engine is None:
            from rapidocr_onnxruntime import RapidOCR
            ocr_engine = RapidOCR()
            
        result, elapse = ocr_engine(temp_path)
        
        extracted_text = ""
        if result:
            for line in result:
                extracted_text += line[1] + "\n"
        
        extracted_text = extracted_text.strip()
        if not extracted_text:
            raise ValueError("OCR engine failed to extract text from the image.")
            
    finally:
        if os.path.exists(temp_path):
            os.remove(temp_path)

    # 3. Build Document Object
    document_obj = build_document(
        document_type="image",
        filename=Path(file_path).name,
        pages=1,
        metadata={},
        plain_text=extracted_text,
        markdown=extracted_text
    )
    return asdict(document_obj)