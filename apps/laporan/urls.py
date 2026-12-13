from django.urls import path

from . import views

urlpatterns = [
    path("mahasiswa/laporan/buat/", views.buat_laporan, name="buat_laporan"),
    path("mahasiswa/laporan/<int:pk>/", views.detail_laporan_mahasiswa, name="detail_laporan_mahasiswa"),
    path("mahasiswa/laporan/<int:pk>/berhasil/", views.laporan_berhasil, name="laporan_berhasil"),
    path("mahasiswa/laporan/<int:pk>/diambil/", views.konfirmasi_diambil, name="konfirmasi_diambil"),
    path("security/laporan/", views.daftar_security, name="daftar_laporan_security"),
    path("security/laporan/<int:pk>/acc/", views.acc_laporan, name="acc_laporan"),
    path("security/laporan/<int:pk>/siap-diambil/", views.tandai_menunggu_diambil, name="tandai_menunggu_diambil"),
    path("laporan/<int:pk>/foto/", views.lihat_foto, name="foto_laporan"),
    path("laporan/<int:pk>/timeline.json", views.timeline_laporan_json, name="timeline_laporan_json"),
    path("dasbor/status.json", views.dasbor_status_json, name="dasbor_status_json"),
]
