from pathlib import Path

import docx
import pdfplumber


class ResumeParser:

    @staticmethod
    def extract_text(file_field) -> str:
        if not file_field:
            raise ValueError("No resume file was provided.")

        name = getattr(file_field, "name", "") or ""
        extension = Path(name).suffix.lower()

        if extension not in {".pdf", ".docx", ".txt"}:
            raise ValueError(
                "Unsupported file type. Use PDF, DOCX, or TXT."
            )

        try:
            file_field.open("rb")

            try:
                if extension == ".pdf":
                    text = ResumeParser._extract_pdf(file_field)
                elif extension == ".docx":
                    text = ResumeParser._extract_docx(file_field)
                else:
                    text = ResumeParser._extract_txt(file_field)
            finally:
                file_field.close()

        except Exception as exc:
            raise ValueError(
                "Could not read the resume. Check that the file "
                "is valid and its format matches its extension."
            ) from exc

        text = text.strip()

        if not text:
            raise ValueError(
                "The resume contains no readable text. "
                "Scanned PDFs may need OCR."
            )

        return text

    @staticmethod
    def _extract_pdf(file_field) -> str:
        with pdfplumber.open(file_field) as pdf:
            return "\n".join(
                page.extract_text() or ""
                for page in pdf.pages
            )

    @staticmethod
    def _extract_docx(file_field) -> str:
        document = docx.Document(file_field)

        return "\n".join(
            paragraph.text
            for paragraph in document.paragraphs
        )

    @staticmethod
    def _extract_txt(file_field) -> str:
        return file_field.read().decode("utf-8-sig")
