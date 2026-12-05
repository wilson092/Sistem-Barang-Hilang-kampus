from django.contrib import admin

from .models import Pencocokan


@admin.register(Pencocokan)
class PencocokanAdmin(admin.ModelAdmin):
    list_display = ("laporan", "barang", "status", "dicocokkan_oleh", "dibuat_pada")
    list_filter = ("status", "dibuat_pada")
    search_fields = (
        "laporan__nama_barang",
        "laporan__pelapor__nama",
        "laporan__pelapor__nim",
        "barang__nama_barang",
    )
    readonly_fields = ("dibuat_pada", "dibatalkan_pada")
