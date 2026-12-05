from django import forms

from apps.temuan.models import BarangTemuan


class PencarianBarangForm(forms.Form):
    """Filter pencarian barang temuan (FR-11)."""

    q = forms.CharField(
        label="Kata kunci",
        required=False,
        widget=forms.TextInput(
            attrs={"placeholder": "Nama, deskripsi, atau ciri barang", "autocomplete": "off"}
        ),
    )
    jenis = forms.ChoiceField(
        label="Jenis barang",
        required=False,
        choices=[("", "Semua jenis"), *BarangTemuan.Jenis.choices],
    )
    lokasi = forms.CharField(
        label="Lokasi ditemukan",
        required=False,
        widget=forms.TextInput(attrs={"placeholder": "Contoh: Gedung A"}),
    )
    tanggal = forms.DateField(
        label="Tanggal ditemukan",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}),
    )


class PencocokanForm(forms.Form):
    """Konfirmasi pencocokan manual oleh Security (FR-12)."""

    barang_id = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    catatan = forms.CharField(
        label="Catatan pencocokan",
        required=False,
        max_length=500,
        widget=forms.Textarea(
            attrs={
                "rows": 2,
                "placeholder": "Opsional. Contoh: warna dan ciri barang sesuai dengan laporan.",
            }
        ),
    )
