from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("monitoring", "0009_chatexchange"),
    ]

    operations = [
        migrations.AddField(
            model_name="chatexchange",
            name="guest_response_id",
            field=models.UUIDField(null=True, unique=True),
        ),
    ]
