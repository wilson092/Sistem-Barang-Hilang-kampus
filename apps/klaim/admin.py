from django.contrib import admin

from .models import Klaim


@admin.register(Klaim)
class KlaimAdmin(admin.ModelAdmin):
    list_display = (
        "laporan",
        "barang",
        "pemohon",
        "status",
        "hasil_verifikasi",
        "dibuat_pada",
        "diserahkan_oleh",
    )
    list_filter = ("status", "hasil_verifikasi", "dibuat_pada")
    search_fields = (
        "laporan__nama_barang",
        "barang__nama_barang",
        "pemohon__nama",
        "pemohon__nim",
        "bukti_kepemilikan",
    )
    readonly_fields = ("dibuat_pada", "diperbarui_pada", "diverifikasi_pada")
    date_hierarchy = "dibuat_pada"
