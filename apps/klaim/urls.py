from django.urls import path

from . import views

urlpatterns = [
    path("mahasiswa/klaim/", views.daftar_mahasiswa, name="daftar_klaim_mahasiswa"),
    path(
        "mahasiswa/klaim/laporan/<int:pk>/",
        views.detail_mahasiswa,
        name="detail_klaim_mahasiswa",
    ),
    path(
        "mahasiswa/klaim/laporan/<int:pk>/ajukan/",
        views.ajukan,
        name="ajukan_klaim",
    ),
    path("security/klaim/", views.daftar_security, name="daftar_klaim_security"),
    path(
        "security/klaim/<int:pk>/",
        views.detail_security,
        name="detail_klaim_security",
    ),
    path(
        "security/klaim/<int:pk>/verifikasi/",
        views.verifikasi,
        name="verifikasi_klaim",
    ),
    path(
        "security/klaim/<int:pk>/serah-terima/",
        views.serah_terima,
        name="serah_terima_klaim",
    ),
]
