from io import BytesIO

from docx import Document

from app.cv_parser import CVParseError, clean_text, parse_cv, parse_docx


def test_parse_docx_extracts_paragraphs_and_tables():
    document = Document()
    document.add_paragraph("Jane Doe")
    document.add_paragraph("Expected May 2028 — GPA 3.9")
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = "SolidWorks, Python"

    buffer = BytesIO()
    document.save(buffer)

    text = parse_docx(buffer.getvalue())
    assert "Jane Doe" in text
    assert "Expected May 2028" in text
    assert "SolidWorks" in text


def test_clean_text_normalises_whitespace():
    assert clean_text("A\r\n\r\n\r\nB   C\x00") == "A\n\nB C"


def test_unsupported_file_type_raises():
    try:
        parse_cv("cv.txt", b"hello")
    except CVParseError as exc:
        assert "PDF and DOCX" in str(exc)
    else:
        raise AssertionError("Expected CVParseError")
