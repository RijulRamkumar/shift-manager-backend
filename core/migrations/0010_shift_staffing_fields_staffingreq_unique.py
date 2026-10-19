import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0009_user_expo_push_token_notification'),
    ]

    operations = [
        # 1. Add staffing_requirement FK to Shift
        migrations.AddField(
            model_name='shift',
            name='staffing_requirement',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='shifts',
                to='core.shiftstaffingrequirements',
            ),
        ),
        # 2. Add required_count snapshot to Shift
        migrations.AddField(
            model_name='shift',
            name='required_count',
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        # 3. Fix ShiftStaffingRequirements unique_together to include day_type
        migrations.AlterUniqueTogether(
            name='shiftstaffingrequirements',
            unique_together={('department', 'team', 'job_role', 'shift_category', 'day_type')},
        ),
    ]
