from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('processes', '0261_merge_python312_django52'),
    ]

    operations = [
        migrations.AddField(
            model_name='template',
            name='starter_can_delete',
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name='workflow',
            name='starter_can_delete',
            field=models.BooleanField(default=False),
        ),
    ]
