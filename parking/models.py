from django.db import models

class Slot(models.Model):
    slot_id    = models.CharField(max_length=10, unique=True)
    status     = models.CharField(max_length=20, default='Available')
    zone       = models.CharField(max_length=10, default='Zone A')
    spot_size  = models.CharField(max_length=20, default='Medium')

    def __str__(self):
        return f"{self.slot_id} ({self.zone}) - {self.status}"

    class Meta:
        ordering = ['id']


class ParkingRecord(models.Model):
    vehicle_number        = models.CharField(max_length=20)
    slot                  = models.ForeignKey(Slot, on_delete=models.CASCADE, to_field='slot_id')
    entry_time            = models.DateTimeField()
    exit_time             = models.DateTimeField(null=True, blank=True)
    duration_hours        = models.IntegerField(null=True, blank=True)
    fee                   = models.FloatField(null=True, blank=True)
    vehicle_type          = models.CharField(max_length=30, default='Car')
    payment_status        = models.CharField(max_length=20, default='Unpaid')
    occupancy_status      = models.CharField(max_length=20, default='Occupied')
    electric_vehicle      = models.BooleanField(default=False)
    reserved_status       = models.BooleanField(default=False)
    parking_violation     = models.BooleanField(default=False)
    weather_temperature   = models.FloatField(null=True, blank=True)
    weather_precipitation = models.FloatField(null=True, blank=True)
    traffic_level         = models.CharField(max_length=20, null=True, blank=True)
    dynamic_pricing       = models.FloatField(null=True, blank=True)
    proximity_to_exit     = models.FloatField(null=True, blank=True)
    user_type             = models.CharField(max_length=20, null=True, blank=True)

    def __str__(self):
        return f"{self.vehicle_number} - {self.slot.slot_id}"

    class Meta:
        ordering = ['-entry_time']
