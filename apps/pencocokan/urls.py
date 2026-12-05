from django.urls import path

from . import views

urlpatterns = [
    path("security/pencocokan/", views.pencarian, name="pencarian_pencocokan"),
    path(
        "security/pencocokan/laporan/<int:pk>/",
        views.detail_laporan,
        name="detail_pencocokan",
    ),
    path(
        "security/pencocokan/laporan/<int:pk>/cocokkan/",
        views.cocokkan_barang,
        name="cocokkan_barang",
    ),
    path(
        "security/pencocokan/laporan/<int:pk>/batalkan/",
        views.batalkan,
        name="batalkan_pencocokan",
    ),
    path(
        "security/pencocokan/laporan/<int:pk>/menunggu/",
        views.tandai_belum_cocok,
        name="tandai_belum_cocok",
    ),
]
