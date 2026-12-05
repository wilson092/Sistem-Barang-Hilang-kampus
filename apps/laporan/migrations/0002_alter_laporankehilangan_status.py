from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("laporan", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="laporankehilangan",
            name="status",
            field=models.CharField(
                choices=[
                    ("diajukan", "Diajukan"),
                    ("menunggu", "Menunggu"),
                    ("cocok", "Cocok"),
                    ("menunggu_diambil", "Menunggu diambil"),
                    ("diambil", "Diambil"),
                    ("selesai", "Selesai"),
                ],
                db_index=True,
                default="diajukan",
                max_length=20,
            ),
        ),
    ]
