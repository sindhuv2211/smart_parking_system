from django.contrib import admin
from .models import Slot, ParkingRecord

@admin.register(Slot)
class SlotAdmin(admin.ModelAdmin):
    list_display  = ['slot_id', 'zone', 'spot_size', 'status']
    list_filter   = ['status', 'zone', 'spot_size']
    search_fields = ['slot_id']

@admin.register(ParkingRecord)
class ParkingRecordAdmin(admin.ModelAdmin):
    list_display  = ['vehicle_number', 'vehicle_type', 'slot', 'entry_time',
                     'exit_time', 'duration_hours', 'fee', 'payment_status',
                     'electric_vehicle', 'parking_violation']
    list_filter   = ['vehicle_type', 'payment_status', 'electric_vehicle',
                     'parking_violation', 'slot__zone']
    search_fields = ['vehicle_number']
