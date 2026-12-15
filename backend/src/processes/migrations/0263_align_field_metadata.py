"""Align choices / help_text in migration state with current models.

All five AlterField operations are metadata-only: they update
the Django migration autodetector state so that
``makemigrations --check`` passes.  None of them produce SQL
(verified with ``sqlmigrate``).

Discrepancies fixed:
1. FieldRuleGroupAnd.operator        — 'More than' → 'Greater than'
2. FieldTemplateRuleGroupAnd.operator — 'More than' → 'Greater than'
3. FieldSetRuleSet.message            — old help_text → new
4. FieldSetTemplateRuleSet.message    — old help_text → new
5. WorkflowEvent.type                 — codes 14/15 duplicated,
   20/21 missing → full correct choices
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('processes', '0262_merge_20261116_1118'),
    ]

    operations = [
        # 1. FieldRuleGroupAnd.operator
        migrations.AlterField(
            model_name='fieldrulegroupand',
            name='operator',
            field=models.CharField(
                choices=[
                    ('equals', 'Equal'),
                    ('not_equals', 'Not equal'),
                    ('exists', 'Exists'),
                    ('not_exists', 'Not exists'),
                    ('more_than', 'Greater than'),
                    ('less_than', 'Less than'),
                    ('contains', 'Contains'),
                    ('not_contains', 'Not contains'),
                ],
                max_length=50,
            ),
        ),
        # 2. FieldTemplateRuleGroupAnd.operator
        migrations.AlterField(
            model_name='fieldtemplaterulegroupand',
            name='operator',
            field=models.CharField(
                choices=[
                    ('equals', 'Equal'),
                    ('not_equals', 'Not equal'),
                    ('exists', 'Exists'),
                    ('not_exists', 'Not exists'),
                    ('more_than', 'Greater than'),
                    ('less_than', 'Less than'),
                    ('contains', 'Contains'),
                    ('not_contains', 'Not contains'),
                ],
                max_length=50,
            ),
        ),
        # 3. FieldSetRuleSet.message
        migrations.AlterField(
            model_name='fieldsetruleset',
            name='message',
            field=models.TextField(
                blank=True,
                help_text=(
                    'Custom error message when the sum check fails.'
                ),
                null=True,
            ),
        ),
        # 4. FieldSetTemplateRuleSet.message
        migrations.AlterField(
            model_name='fieldsettemplateruleset',
            name='message',
            field=models.TextField(
                blank=True,
                help_text=(
                    'Custom error message when the sum check fails.'
                ),
                null=True,
            ),
        ),
        # 5. WorkflowEvent.type — full correct choices
        migrations.AlterField(
            model_name='workflowevent',
            name='type',
            field=models.IntegerField(
                choices=[
                    (0, 'Workflow started'),
                    (1, 'Workflow completed'),
                    (2, 'Task started'),
                    (3, 'Task completed'),
                    (4, 'Task reverted'),
                    (9, 'Task skipped'),
                    (5, 'New comment'),
                    (6, 'Workflow ended'),
                    (7, 'Workflow snoozed from template'),
                    (17, 'Workflow snoozed'),
                    (8, 'Workflow reverted'),
                    (10, 'Workflow ended by condition'),
                    (11, 'Workflow is urgent'),
                    (12, 'Workflow is not urgent'),
                    (
                        13,
                        'Task skipped as no performers '
                        'were assigned',
                    ),
                    (14, 'Performer added to task'),
                    (15, 'Performer deleted from task'),
                    (16, 'Workflow resumed'),
                    (18, 'Due date changed'),
                    (
                        20,
                        'Performer group added to task',
                    ),
                    (
                        21,
                        'Performer group deleted from task',
                    ),
                    (22, 'Task snoozed from template'),
                    (23, 'Task delegated'),
                ],
                verbose_name='type',
            ),
        ),
    ]
