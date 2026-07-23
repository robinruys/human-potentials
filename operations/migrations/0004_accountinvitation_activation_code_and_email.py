from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("operations", "0003_crminteraction_leaverequest_organizationbranch_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="accountinvitation",
            name="activation_code_hash",
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name="accountinvitation",
            name="email_sent_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
