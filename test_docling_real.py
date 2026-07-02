from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions

pdf_path = "/Users/praneeth/Desktop/prepassist/1_CURRENT_AFFAIRS_JANUARY_2025 - converted.pdf"

try:
    pipeline_options = PdfPipelineOptions()
    pipeline_options.do_ocr = False
    pipeline_options.do_table_structure = False
    pipeline_options.do_picture_classification = False
    
    converter = DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
        }
    )
    print("Converting...")
    result = converter.convert(pdf_path)
    print("Success! Got characters:", len(result.document.export_to_markdown()))
except Exception as e:
    print("Crash:", e)
    import traceback
    traceback.print_exc()
