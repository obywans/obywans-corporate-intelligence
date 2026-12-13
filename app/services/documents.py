import io

from fastapi import HTTPException
from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_BYTES = 10 * 1024 * 1024


def extract_text(filename: str, content_type: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File larger than 10 MB")
    name = filename.lower()
    if name.endswith(".pdf") or content_type == "application/pdf":
        try:
            text = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(data)).pages)
        except (PyPdfError, ValueError, KeyError) as e:
            raise HTTPException(422, f"Cannot read PDF: {e}") from None
    elif name.endswith((".txt", ".md")) or content_type.startswith("text/"):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(422, "Text file is not valid UTF-8") from None
    else:
        raise HTTPException(415, "Only PDF and plain text documents are supported")
    if not text.strip():
        raise HTTPException(422, "No extractable text (scanned PDF? OCR is not supported)")
    return text.replace("\x00", "")
