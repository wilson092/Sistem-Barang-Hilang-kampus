from django import forms
from django.utils import timezone

from .media_utils import validasi_upload_foto
from .models import LaporanKehilangan


class LaporanKehilanganForm(forms.ModelForm):
    class Meta:
        model = LaporanKehilangan
        fields = (
            "nama_barang",
            "jenis",
            "deskripsi",
            "lokasi",
            "tanggal_kehilangan",
            "ciri_ciri",
            "foto",
        )
        widgets = {
            "nama_barang": forms.TextInput(attrs={"placeholder": "Contoh: Tumbler hitam"}),
            "deskripsi": forms.Textarea(attrs={"rows": 3, "placeholder": "Ceritakan singkat kronologi kehilangan."}),
            "lokasi": forms.TextInput(attrs={"placeholder": "Contoh: Perpustakaan lantai 2"}),
            "tanggal_kehilangan": forms.DateInput(attrs={"type": "date"}),
            "ciri_ciri": forms.Textarea(attrs={"rows": 3, "placeholder": "Warna, merek, atau tanda khusus."}),
            "foto": forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        }

    def clean_tanggal_kehilangan(self):
        tanggal = self.cleaned_data["tanggal_kehilangan"]
        if tanggal > timezone.localdate():
            raise forms.ValidationError("Tanggal kehilangan tidak boleh di masa depan.")
        return tanggal

    def clean_foto(self):
        return validasi_upload_foto(self.cleaned_data.get("foto"))
