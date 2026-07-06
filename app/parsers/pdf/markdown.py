def extract_markdown(file_path: str):
    try:
        from docling.document_converter import DocumentConverter, PdfFormatOption
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        
        pipeline_options = PdfPipelineOptions()
        pipeline_options.do_ocr = False
        pipeline_options.do_table_structure = False
        pipeline_options.do_picture_classification = False
        
        converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
            }
        )
        result = converter.convert(file_path)
        document = result.document
        markdown = document.export_to_markdown()
        return {
            "markdown": markdown,
            "markdownLength": len(markdown)
        }
    except Exception as e:
        # Fallback if Docling fails
        return {
            "markdown": "",
            "markdownLength": 0,
            "error": str(e)
        }
