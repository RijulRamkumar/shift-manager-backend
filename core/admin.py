from django.contrib import admin
from .models import *

admin.site.register(Hospital)
admin.site.register(User)
admin.site.register(Job)
admin.site.register(Department)
admin.site.register(Team)
admin.site.register(Employee)
admin.site.register(Shift)
admin.site.register(ShiftStaffingRequirements)
admin.site.register(ShiftAssignment)
admin.site.register(ShiftSwapRequest)
admin.site.register(TimeOffRequest)
admin.site.register(AdminProfile)
admin.site.register(Notification)