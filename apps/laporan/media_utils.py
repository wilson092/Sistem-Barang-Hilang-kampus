import mimetypes
import os

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.http import FileResponse, Http404

BATAS_FOTO_BYTES = 5 * 1024 * 1024
MIME_DIIZINKAN = {
    "image/jpeg",
    "image/jpg",
    "image/pjpeg",
    "image/png",
    "image/webp",
}


def deteksi_mime_gambar(header, nama_file=""):
    """Deteksi tipe MIME gambar asli dari signature byte awal."""
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        return "image/webp"
    tebakan, _ = mimetypes.guess_type(nama_file)
    if tebakan in {"image/jpeg", "image/png", "image/webp"}:
        return tebakan
    return None


def validasi_upload_foto(foto):
    """Validasi ukuran (maks 5 MB) dan isi gambar JPG/PNG/WebP pada file yang baru diunggah."""
    if not foto:
        return foto
    if not isinstance(foto, UploadedFile) and getattr(foto, "_committed", True):
        return foto
    if foto.size > BATAS_FOTO_BYTES:
        raise forms.ValidationError("Ukuran foto maksimal 5 MB.")
    tipe = (getattr(foto, "content_type", "") or "").lower()
    if tipe and tipe != "application/octet-stream" and tipe not in MIME_DIIZINKAN:
        raise forms.ValidationError("Gunakan foto JPG, PNG, atau WebP.")
    header = foto.read(12)
    foto.seek(0)
    mime_valid = deteksi_mime_gambar(header)
    if not mime_valid:
        raise forms.ValidationError(
            "Isi berkas tidak dikenali sebagai foto JPG, PNG, atau WebP."
        )
    if tipe and tipe != "application/octet-stream":
        tipe_normal = "image/jpeg" if tipe in {"image/jpg", "image/pjpeg"} else tipe
        if tipe_normal != mime_valid:
            raise forms.ValidationError(
                "Isi berkas tidak dikenali sebagai foto JPG, PNG, atau WebP."
            )
    return foto


def respon_foto_inline(field_file):
    """Sajikan foto secara inline di browser (tanpa memaksa unduhan)."""
    if not field_file:
        raise Http404
    try:
        handle = field_file.open("rb")
        header = handle.read(12)
        handle.seek(0)
    except (FileNotFoundError, OSError, ValueError) as error:
        raise Http404 from error

    nama_file = os.path.basename(field_file.name or "foto.jpg")
    mime = deteksi_mime_gambar(header, nama_file) or "image/jpeg"
    response = FileResponse(handle, as_attachment=False, content_type=mime)
    response["Content-Disposition"] = f'inline; filename="{nama_file}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=300"
    return response
