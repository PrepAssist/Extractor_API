from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions

# create a dummy pdf
from reportlab.pdfgen import canvas
c = canvas.Canvas("dummy.pdf")
c.drawString(100, 750, "Hello World")
c.save()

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
    result = converter.convert("dummy.pdf")
    print("Markdown:", result.document.export_to_markdown())
except Exception as e:
    print("Crash:", e)
    import traceback
    traceback.print_exc()
