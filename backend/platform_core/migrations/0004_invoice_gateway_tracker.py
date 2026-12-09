from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("platform_core", "0003_agency_slug_and_plan_cards"),
    ]

    operations = [
        migrations.AddField(
            model_name="invoice",
            name="gateway_tracker",
            field=models.CharField(blank=True, db_index=True, max_length=100),
        ),
    ]
