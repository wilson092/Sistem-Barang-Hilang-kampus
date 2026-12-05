import re

from django import forms
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Klaim
from .services import panduan_verifikasi

POLA_DATA_SENSITIF = re.compile(r"\b(password|kata\s+sandi|pin|pola)\b", re.IGNORECASE)
PESAN_DATA_SENSITIF = (
    "Jangan mencantumkan password, PIN, atau pola keamanan. "
    "Cukup jelaskan ciri fisik dan bukti kepemilikan yang aman."
)


def _tolak_data_sensitif(nilai):
    if nilai and POLA_DATA_SENSITIF.search(nilai):
        raise ValidationError(PESAN_DATA_SENSITIF)
    return nilai


class PengajuanKlaimForm(forms.Form):
    """Form klaim mahasiswa (FR-15). Data sensitif tidak boleh disimpan."""

    bukti_kepemilikan = forms.CharField(
        label="Bukti kepemilikan",
        min_length=20,
        max_length=1000,
        widget=forms.Textarea(
            attrs={
                "rows": 4,
                "placeholder": (
                    "Jelaskan ciri khusus, isi barang, atau bukti lain yang menunjukkan "
                    "barang ini milik Anda."
                ),
            }
        ),
        help_text=(
            "Jangan menulis password, PIN, atau pola keamanan. "
            "Bukti akan diperiksa oleh Security."
        ),
    )

    def clean_bukti_kepemilikan(self):
        return _tolak_data_sensitif(self.cleaned_data["bukti_kepemilikan"])


class VerifikasiKlaimForm(forms.Form):
    """Form verifikasi Security sesuai jenis barang (FR-16, FR-17, FR-18)."""

    hasil = forms.ChoiceField(
        label="Hasil verifikasi",
        choices=Klaim.HasilVerifikasi.choices,
        widget=forms.RadioSelect,
    )
    butir_verifikasi = forms.MultipleChoiceField(
        label="Butir pemeriksaan",
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    catatan_verifikasi = forms.CharField(
        label="Catatan verifikasi",
        required=False,
        max_length=1000,
        widget=forms.Textarea(
            attrs={
                "rows": 3,
                "placeholder": "Catatan pendukung hasil pemeriksaan (tanpa data sensitif).",
            }
        ),
    )
    alasan_penolakan = forms.CharField(
        label="Alasan penolakan",
        required=False,
        max_length=700,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Wajib diisi jika hasil verifikasi Tidak sesuai.",
            }
        ),
    )

    def __init__(self, *args, jenis=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["butir_verifikasi"].choices = [
            (butir, butir) for butir in panduan_verifikasi(jenis)
        ]

    def clean_catatan_verifikasi(self):
        return _tolak_data_sensitif(self.cleaned_data.get("catatan_verifikasi", ""))

    def clean_alasan_penolakan(self):
        return _tolak_data_sensitif(self.cleaned_data.get("alasan_penolakan", ""))

    def clean(self):
        cleaned = super().clean()
        hasil = cleaned.get("hasil")
        butir = cleaned.get("butir_verifikasi") or []
        alasan = cleaned.get("alasan_penolakan", "")

        if hasil == Klaim.HasilVerifikasi.SESUAI and not butir:
            self.add_error(
                "butir_verifikasi",
                "Centang minimal satu butir verifikasi sebelum menyetujui klaim.",
            )
        if hasil == Klaim.HasilVerifikasi.TIDAK_SESUAI and not alasan.strip():
            self.add_error("alasan_penolakan", "Alasan penolakan wajib diisi.")
        return cleaned


class SerahTerimaForm(forms.Form):
    """Pencatatan serah terima barang kepada pemilik (FR-19)."""

    nama_penerima = forms.CharField(
        label="Nama penerima",
        max_length=100,
        widget=forms.TextInput(attrs={"placeholder": "Nama mahasiswa yang menerima barang"}),
    )
    tanggal_serah_terima = forms.DateField(
        label="Tanggal serah terima",
        widget=forms.DateInput(attrs={"type": "date"}),
    )
    catatan_serah_terima = forms.CharField(
        label="Catatan serah terima",
        required=False,
        max_length=700,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Opsional. Contoh: barang diterima langsung di pos Security.",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            self.fields["tanggal_serah_terima"].initial = timezone.localdate()

    def clean_tanggal_serah_terima(self):
        tanggal = self.cleaned_data["tanggal_serah_terima"]
        if tanggal > timezone.localdate():
            raise ValidationError("Tanggal serah terima tidak boleh di masa depan.")
        return tanggal


class FilterKlaimForm(forms.Form):
    status = forms.ChoiceField(
        label="Status klaim",
        required=False,
        choices=[("", "Semua status"), *Klaim.Status.choices],
    )
