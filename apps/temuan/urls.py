from django.urls import path

from . import views

urlpatterns = [
    path("security/temuan/", views.daftar_security, name="daftar_barang_security"),
    path("security/temuan/baru/", views.catat_barang, name="catat_barang"),
    path("security/temuan/<int:pk>/ubah/", views.ubah_barang, name="ubah_barang"),
    path("security/dikembalikan/", views.daftar_dikembalikan, name="barang_dikembalikan_security"),
    path("temuan/<int:pk>/foto/", views.lihat_foto_temuan, name="foto_temuan"),
]
