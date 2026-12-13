import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.autentikasi.models import Pengguna
from apps.klaim.services import ajukan_klaim, catat_serah_terima, verifikasi_klaim
from apps.pencocokan.services import batalkan_pencocokan, buat_pencocokan, tandai_menunggu
from apps.temuan.models import BarangTemuan

from .forms import LaporanKehilanganForm
from .models import LaporanKehilangan, RiwayatLaporan


class PembuatanLaporanTest(TestCase):
    def setUp(self):
        self.mahasiswa = Pengguna.objects.create_user(
            username="mahasiswa-wizard",
            password="Password123",
            nama="Mahasiswa Wizard",
            nim="81234567",
            role=Pengguna.Peran.MAHASISWA,
        )
        self.client.force_login(self.mahasiswa)

    def test_post_form_biasa_tanpa_javascript_menyimpan_laporan(self):
        data = {
            "nama_barang": "Tumbler biru",
            "jenis": LaporanKehilangan.Jenis.ELEKTRONIK,
            "deskripsi": "Saya baru sadar tumbler tertinggal setelah kelas.",
            "lokasi": "Gedung A",
            "tanggal_kehilangan": timezone.localdate().isoformat(),
            "ciri_ciri": "Merek X. Warna biru. Ada stiker kecil.",
        }

        response = self.client.post(reverse("buat_laporan"), data)

        laporan = LaporanKehilangan.objects.get(pelapor=self.mahasiswa)
        self.assertRedirects(
            response,
            reverse("laporan_berhasil", kwargs={"pk": laporan.pk}),
            fetch_redirect_response=False,
        )
        self.assertEqual(laporan.nama_barang, data["nama_barang"])
        self.assertEqual(laporan.jenis, data["jenis"])
        self.assertEqual(laporan.deskripsi, data["deskripsi"])
        self.assertEqual(laporan.lokasi, data["lokasi"])
        self.assertEqual(laporan.ciri_ciri, data["ciri_ciri"])
        self.assertEqual(laporan.status, LaporanKehilangan.Status.DIAJUKAN)
        self.assertFalse(laporan.foto)

    def test_tanpa_javascript_semua_field_tetap_tampil_dan_wajib(self):
        response = self.client.get(reverse("buat_laporan"))

        self.assertContains(response, '<form class="workspace-panel report-form report-wizard"', html=False)
        for field in ("nama_barang", "jenis", "deskripsi", "lokasi", "tanggal_kehilangan", "ciri_ciri", "foto"):
            self.assertContains(response, f'name="{field}"', html=False)

    def test_laporan_tidak_lengkap_tidak_disimpan(self):
        response = self.client.post(reverse("buat_laporan"), {"nama_barang": "Tumbler biru"})

        self.assertEqual(response.status_code, 200)
        self.assertFalse(LaporanKehilangan.objects.filter(pelapor=self.mahasiswa).exists())
        self.assertTrue({"jenis", "deskripsi", "lokasi", "tanggal_kehilangan", "ciri_ciri"}.issubset(response.context["form"].errors))

    def test_foto_tepat_5_mib_valid_dan_lebih_satu_byte_ditolak(self):
        data = {
            "nama_barang": "Tas kain",
            "jenis": LaporanKehilangan.Jenis.AKSESORIS,
            "deskripsi": "Tas tertinggal setelah kuliah.",
            "lokasi": "Gedung A",
            "tanggal_kehilangan": timezone.localdate().isoformat(),
            "ciri_ciri": "Warna krem dengan satu kantong depan.",
        }
        batas = 5 * 1024 * 1024
        isi_foto = b"\xff\xd8\xff" + b"x" * (batas - 3)

        foto_batas = SimpleUploadedFile("tas.jpg", isi_foto, content_type="image/jpeg")
        form_batas = LaporanKehilanganForm(data=data, files={"foto": foto_batas})
        self.assertTrue(form_batas.is_valid(), form_batas.errors)

        foto_lebih = SimpleUploadedFile("tas.jpg", isi_foto + b"x", content_type="image/jpeg")
        form_lebih = LaporanKehilanganForm(data=data, files={"foto": foto_lebih})
        self.assertFalse(form_lebih.is_valid())
        self.assertIn("maksimal 5 MB", str(form_lebih.errors["foto"]))


class FotoInlineDanTimelineRealtimeTest(TestCase):
    def setUp(self):
        self.media_dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_dir, True)
        self.override = override_settings(MEDIA_ROOT=self.media_dir)
        self.override.enable()
        self.addCleanup(self.override.disable)

        self.mahasiswa = Pengguna.objects.create_user(
            username="mhs-timeline",
            password="Password123",
            nama="Mahasiswa Timeline",
            nim="8222001",
            role=Pengguna.Peran.MAHASISWA,
        )
        self.mahasiswa_lain = Pengguna.objects.create_user(
            username="mhs-lain",
            password="Password123",
            nama="Mahasiswa Lain",
            nim="8222002",
            role=Pengguna.Peran.MAHASISWA,
        )
        self.security = Pengguna.objects.create_user(
            username="sec-timeline",
            password="Password123",
            nama="Petugas Pos",
            nim="9222001",
            role=Pengguna.Peran.SECURITY,
        )

    def _png_file(self, name="barang.png"):
        return SimpleUploadedFile(
            name,
            b"\x89PNG\r\n\x1a\n" + b"0" * 64,
            content_type="image/png",
        )

    def _jpeg_file(self, name="temuan.jpg"):
        return SimpleUploadedFile(
            name,
            b"\xff\xd8\xff\xe0" + b"0" * 64,
            content_type="image/jpeg",
        )

    def test_upload_dan_lihat_foto_inline_tanpa_download(self):
        self.client.force_login(self.mahasiswa)
        response = self.client.post(
            reverse("buat_laporan"),
            {
                "nama_barang": "Earbuds putih",
                "jenis": LaporanKehilangan.Jenis.ELEKTRONIK,
                "deskripsi": "Tertinggal di perpustakaan.",
                "lokasi": "Perpustakaan",
                "tanggal_kehilangan": timezone.localdate().isoformat(),
                "ciri_ciri": "Case putih ada stiker bintang.",
                "foto": self._png_file(),
            },
        )
        laporan = LaporanKehilangan.objects.get(pelapor=self.mahasiswa)
        self.assertRedirects(
            response,
            reverse("laporan_berhasil", kwargs={"pk": laporan.pk}),
            fetch_redirect_response=False,
        )

        # Pemilik dapat melihat foto inline (bukan attachment download)
        foto_res = self.client.get(reverse("foto_laporan", kwargs={"pk": laporan.pk}))
        self.assertEqual(foto_res.status_code, 200)
        self.assertEqual(foto_res["Content-Type"], "image/png")
        self.assertTrue(foto_res["Content-Disposition"].startswith("inline;"))
        self.assertEqual(foto_res["X-Content-Type-Options"], "nosniff")
        foto_res.close()

        # Mahasiswa lain ditolak (404)
        self.client.force_login(self.mahasiswa_lain)
        self.assertEqual(
            self.client.get(reverse("foto_laporan", kwargs={"pk": laporan.pk})).status_code,
            404,
        )

        # Security dapat melihat foto inline & daftar laporan memuat data-photo-viewer
        self.client.force_login(self.security)
        sec_list = self.client.get(reverse("daftar_laporan_security"))
        self.assertContains(sec_list, "data-photo-viewer")
        sec_foto = self.client.get(reverse("foto_laporan", kwargs={"pk": laporan.pk}))
        self.assertEqual(sec_foto.status_code, 200)
        self.assertTrue(sec_foto["Content-Disposition"].startswith("inline;"))
        sec_foto.close()

    def test_upload_dan_edit_foto_barang_temuan_serta_akses_mahasiswa_tercocok(self):
        self.client.force_login(self.security)
        res = self.client.post(
            reverse("catat_barang"),
            {
                "nama_barang": "Dompet kulit hitam",
                "jenis": BarangTemuan.Jenis.AKSESORIS,
                "deskripsi": "Ditemukan di meja kantin.",
                "ciri_ciri": "Kulit hitam, resleting perak.",
                "foto": self._jpeg_file(),
                "nama_penemu": "Budi",
                "kontak_penemu": "08123456789",
                "lokasi_ditemukan": "Kantin",
                "tanggal_ditemukan": timezone.localdate().isoformat(),
                "lokasi_penyimpanan": "Loker Pos A1",
                "status": BarangTemuan.Status.TERSIMPAN,
            },
        )
        self.assertRedirects(res, reverse("daftar_barang_security"), fetch_redirect_response=False)
        barang = BarangTemuan.objects.get()
        self.assertTrue(barang.foto)

        # Mengedit barang temuan tanpa mengganti foto tetap valid
        res_edit = self.client.post(
            reverse("ubah_barang", kwargs={"pk": barang.pk}),
            {
                "nama_barang": "Dompet kulit hitam updated",
                "jenis": BarangTemuan.Jenis.AKSESORIS,
                "deskripsi": "Ditemukan di meja kantin.",
                "ciri_ciri": "Kulit hitam, resleting perak.",
                "nama_penemu": "Budi",
                "kontak_penemu": "08123456789",
                "lokasi_ditemukan": "Kantin",
                "tanggal_ditemukan": timezone.localdate().isoformat(),
                "lokasi_penyimpanan": "Loker Pos A1",
                "status": BarangTemuan.Status.TERSIMPAN,
            },
        )
        self.assertRedirects(res_edit, reverse("daftar_barang_security"), fetch_redirect_response=False)

        # Mahasiswa belum cocok -> tidak boleh melihat foto barang temuan (404)
        self.client.force_login(self.mahasiswa)
        self.assertEqual(
            self.client.get(reverse("foto_temuan", kwargs={"pk": barang.pk})).status_code,
            404,
        )

        # Setelah dicocokkan -> mahasiswa pemilik laporan bisa melihat foto temuan inline
        laporan = LaporanKehilangan.objects.create(
            pelapor=self.mahasiswa,
            nama_barang="Dompet hitam",
            jenis=LaporanKehilangan.Jenis.AKSESORIS,
            deskripsi="Hilang di kantin.",
            lokasi="Kantin",
            tanggal_kehilangan=timezone.localdate(),
            ciri_ciri="Kulit hitam.",
        )
        buat_pencocokan(None, laporan, barang, self.security, "Cocok.")

        foto_temuan = self.client.get(reverse("foto_temuan", kwargs={"pk": barang.pk}))
        self.assertEqual(foto_temuan.status_code, 200)
        self.assertEqual(foto_temuan["Content-Type"], "image/jpeg")
        self.assertTrue(foto_temuan["Content-Disposition"].startswith("inline;"))
        foto_temuan.close()

    def test_timeline_prosedur_realtime_mencatat_seluruh_tahap_dan_json_api(self):
        self.client.force_login(self.mahasiswa)
        self.client.post(
            reverse("buat_laporan"),
            {
                "nama_barang": "Laptop Sleeve Abu",
                "jenis": LaporanKehilangan.Jenis.LAINNYA,
                "deskripsi": "Tertinggal di Gedung A.",
                "lokasi": "Gedung A",
                "tanggal_kehilangan": timezone.localdate().isoformat(),
                "ciri_ciri": "Abu-abu polos.",
            },
        )
        laporan = LaporanKehilangan.objects.get(pelapor=self.mahasiswa)
        self.assertTrue(
            RiwayatLaporan.objects.filter(
                laporan=laporan, tahap=RiwayatLaporan.Tahap.DIBUAT
            ).exists()
        )

        # Security tandai menunggu, lalu cocokkan
        tandai_menunggu(None, laporan, self.security)
        barang = BarangTemuan.objects.create(
            nama_barang="Tas sleeve abu",
            jenis=BarangTemuan.Jenis.LAINNYA,
            deskripsi="Ditemukan di Gedung A.",
            nama_penemu="Petugas",
            lokasi_ditemukan="Gedung A",
            tanggal_ditemukan=timezone.localdate(),
            lokasi_penyimpanan="Pos Security",
            dicatat_oleh=self.security,
        )
        pencocokan = buat_pencocokan(None, laporan, barang, self.security, "Sesuai.")
        batalkan_pencocokan(None, pencocokan, self.security, "Cek ulang")
        buat_pencocokan(None, laporan, barang, self.security, "Terkonfirmasi cocok")

        # Klaim -> Verifikasi -> Serah terima
        klaim = ajukan_klaim(None, laporan, self.mahasiswa, "Ada gantungan kunci nama saya di dalam sleeve.")
        verifikasi_klaim(
            None,
            klaim,
            self.security,
            "sesuai",
            ["Ciri khusus yang tidak terlihat pada foto sesuai."],
            "Cocok.",
        )
        catat_serah_terima(
            None,
            klaim,
            self.security,
            "Mahasiswa Timeline",
            timezone.localdate(),
            "Diserahkan lengkap.",
        )

        # Halaman detail timeline dan JSON endpoint berfungsi lengkap
        detail_res = self.client.get(reverse("detail_laporan_mahasiswa", kwargs={"pk": laporan.pk}))
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, "data-realtime-timeline")
        self.assertContains(detail_res, "Serah terima dicatat")

        json_res = self.client.get(reverse("timeline_laporan_json", kwargs={"pk": laporan.pk}))
        self.assertEqual(json_res.status_code, 200)
        payload = json_res.json()
        self.assertEqual(payload["status"], LaporanKehilangan.Status.SELESAI)
        self.assertEqual(payload["progress_percent"], 100)
        self.assertEqual(len(payload["steps"]), 4)
        self.assertGreaterEqual(payload["event_count"], 7)
        self.assertIn("server_time_iso", payload)
        self.assertIn("WIB", payload["server_time_label"])

        # Mahasiswa lain tidak boleh mengakses timeline JSON milik orang lain
        self.client.force_login(self.mahasiswa_lain)
        self.assertEqual(
            self.client.get(reverse("timeline_laporan_json", kwargs={"pk": laporan.pk})).status_code,
            404,
        )

    def test_jam_realtime_dan_info_kampus_tampil_di_landing_dan_dasbor(self):
        # Landing page informatif & memiliki jam realtime tanpa membocorkan data sensitif
        BarangTemuan.objects.create(
            nama_barang="Jaket Hoodie Navy",
            jenis=BarangTemuan.Jenis.PAKAIAN,
            deskripsi="Ditemukan di masjid.",
            nama_penemu="Penemu Rahasia",
            kontak_penemu="08999999999",
            lokasi_ditemukan="Masjid Kampus",
            tanggal_ditemukan=timezone.localdate(),
            lokasi_penyimpanan="Lemari Rahasia B2",
            dicatat_oleh=self.security,
        )
        landing_res = self.client.get(reverse("beranda"))
        self.assertContains(landing_res, "data-realtime-clock")
        self.assertContains(landing_res, "Jaket Hoodie Navy")
        self.assertNotContains(landing_res, "Penemu Rahasia")
        self.assertNotContains(landing_res, "08999999999")
        self.assertNotContains(landing_res, "Lemari Rahasia B2")

        # Dasbor mahasiswa & status JSON
        self.client.force_login(self.mahasiswa)
        mhs_res = self.client.get(reverse("dasbor_mahasiswa"))
        self.assertContains(mhs_res, "data-realtime-clock")
        self.assertContains(mhs_res, "data-realtime-dashboard")
        mhs_json = self.client.get(reverse("dasbor_status_json"))
        self.assertEqual(mhs_json.status_code, 200)
        self.assertEqual(mhs_json.json()["role"], "mahasiswa")

        # Dasbor security & status JSON
        self.client.force_login(self.security)
        sec_res = self.client.get(reverse("dasbor_security"))
        self.assertContains(sec_res, "data-realtime-clock")
        self.assertContains(sec_res, "data-realtime-dashboard")
        self.assertContains(sec_res, reverse("daftar_klaim_security"))
        sec_json = self.client.get(reverse("dasbor_status_json"))
        self.assertEqual(sec_json.status_code, 200)
        self.assertEqual(sec_json.json()["role"], "security")
