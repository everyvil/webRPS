"""Ekstraktor dokumen RPS untuk format PDF (PyMuPDF) dan DOCX (python-docx)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import pymupdf as fitz  # PyMuPDF
from docx import Document
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph


MIN_MEANINGFUL_CHARS = 80


class DocumentParsingError(Exception):
    """Kesalahan umum saat membaca atau mem-parsing dokumen RPS."""


class UnsupportedFileFormatError(DocumentParsingError):
    """Format file tidak didukung (hanya .pdf dan .docx)."""


class ScannedOrEmptyDocumentError(DocumentParsingError):
    """Dokumen kosong atau berupa PDF hasil scan gambar tanpa lapisan teks."""


@dataclass(frozen=True)
class ParsedDocument:
    """Hasil ekstraksi teks mentah dan statistik dasar dari dokumen RPS."""

    filename: str
    file_type: str
    text: str
    section_count: int
    char_count: int


def _format_table_rows(rows: list[list[str]]) -> str:
    """Format baris tabel menjadi teks terstruktur bergaya Markdown."""
    formatted_lines: list[str] = []
    for row in rows:
        cleaned = [" ".join(cell.split()) for cell in row]
        if any(cleaned):
            formatted_lines.append("| " + " | ".join(cleaned) + " |")
    return "\n".join(formatted_lines)


def _extract_pdf_text(file_bytes: bytes, filename: str) -> ParsedDocument:
    """Ekstrak teks dan tabel dari file PDF menggunakan PyMuPDF."""
    try:
        doc = fitz.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise DocumentParsingError(
            f"Gagal membuka PDF '{filename}'. Pastikan file tidak rusak."
        ) from exc

    try:
        if doc.is_encrypted and not doc.authenticate(""):
            raise DocumentParsingError(
                f"PDF '{filename}' terproteksi kata sandi. Buka proteksinya terlebih dahulu."
            )

        page_count = len(doc)
        if page_count == 0:
            raise ScannedOrEmptyDocumentError(
                f"PDF '{filename}' tidak memiliki halaman sama sekali."
            )

        sections: list[str] = []
        image_count = 0

        for idx, page in enumerate(doc, start=1):
            image_count += len(page.get_images(full=False))
            page_text = (page.get_text("text") or "").strip()

            table_blocks: list[str] = []
            try:
                tables = page.find_tables()
                for tbl in tables:
                    extracted = tbl.extract()
                    if extracted:
                        rows = [[cell or "" for cell in row] for row in extracted]
                        formatted = _format_table_rows(rows)
                        if formatted:
                            table_blocks.append(formatted)
            except Exception:
                # Fallback aman jika halaman tidak memiliki struktur tabel standar
                table_blocks = []

            combined = f"--- Halaman {idx} ---\n"
            if page_text:
                combined += page_text
            if table_blocks:
                combined += "\n[TABEL HALAMAN]\n" + "\n\n".join(table_blocks)

            if page_text or table_blocks:
                sections.append(combined)

        full_text = "\n\n".join(sections).strip()
        meaningful_chars = len("".join(full_text.split()))

        if meaningful_chars < MIN_MEANINGFUL_CHARS:
            hint = (
                "File terdeteksi berisi gambar tanpa teks (kemungkinan PDF hasil scan). "
                if image_count > 0
                else "Tidak ditemukan teks yang dapat dibaca pada dokumen. "
            )
            raise ScannedOrEmptyDocumentError(
                f"PDF '{filename}' gagal diekstrak: {hint}"
                "Gunakan PDF berbasis teks asli atau konversi ke DOCX/OCR terlebih dahulu."
            )

        return ParsedDocument(
            filename=filename,
            file_type="pdf",
            text=full_text,
            section_count=page_count,
            char_count=len(full_text),
        )
    finally:
        doc.close()


def _extract_docx_text(file_bytes: bytes, filename: str) -> ParsedDocument:
    """Ekstrak paragraf dan tabel secara berurutan dari file DOCX."""
    try:
        doc = Document(io.BytesIO(file_bytes))
    except Exception as exc:
        raise DocumentParsingError(
            f"Gagal membuka DOCX '{filename}'. Pastikan file Word valid dan tidak korup."
        ) from exc

    blocks: list[str] = []
    section_items = 0

    for child in doc.element.body.iterchildren():
        if isinstance(child, CT_P):
            para = Paragraph(child, doc)
            text = para.text.strip()
            if text:
                blocks.append(text)
                section_items += 1
        elif isinstance(child, CT_Tbl):
            table = Table(child, doc)
            rows: list[list[str]] = []
            for row in table.rows:
                row_cells: list[str] = []
                prev_cell_obj = None
                for cell in row.cells:
                    # Hindari duplikasi konten sel yang di-merge secara horizontal
                    if cell._tc is prev_cell_obj:
                        continue
                    prev_cell_obj = cell._tc
                    row_cells.append(cell.text.strip())
                rows.append(row_cells)
            formatted = _format_table_rows(rows)
            if formatted:
                blocks.append("[TABEL]\n" + formatted)
                section_items += 1

    full_text = "\n\n".join(blocks).strip()
    meaningful_chars = len("".join(full_text.split()))
    if meaningful_chars < MIN_MEANINGFUL_CHARS:
        raise ScannedOrEmptyDocumentError(
            f"Dokumen DOCX '{filename}' tampak kosong atau teks terlalu sedikit "
            "(hanya gambar/objek non-teks)."
        )

    return ParsedDocument(
        filename=filename,
        file_type="docx",
        text=full_text,
        section_count=section_items,
        char_count=len(full_text),
    )


def parse_rps_document(file_bytes: bytes, filename: str) -> ParsedDocument:
    """Deteksi format file dan ekstrak teks RPS dari PDF atau DOCX.

    Args:
        file_bytes: Isi biner file yang diunggah.
        filename: Nama file beserta ekstensinya.

    Raises:
        UnsupportedFileFormatError: Jika ekstensi bukan .pdf atau .docx.
        ScannedOrEmptyDocumentError: Jika dokumen kosong atau PDF hasil scan.
        DocumentParsingError: Jika file rusak atau terenkripsi.
    """
    if not file_bytes:
        raise ScannedOrEmptyDocumentError(f"File '{filename}' berukuran 0 byte (kosong).")

    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return _extract_pdf_text(file_bytes, filename)
    if ext == ".docx":
        return _extract_docx_text(file_bytes, filename)

    raise UnsupportedFileFormatError(
        f"Format file '{ext or '(tanpa ekstensi)'}' pada '{filename}' tidak didukung. "
        "Unggah file berformat .pdf atau .docx."
    )
