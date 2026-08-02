from django.db import models


class FuelStation(models.Model):
    """
    A truck stop / fuel station from the OPIS price sheet, geocoded to
    lat/lon at import time (see management/commands/import_fuel_data.py).
    We never geocode at request time -- that's what keeps the per-request
    external API call count low.
    """
    opis_id = models.IntegerField(db_index=True)
    name = models.CharField(max_length=255)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=50, db_index=True)
    rack_id = models.IntegerField()
    retail_price = models.FloatField()
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        indexes = [
            models.Index(fields=["latitude", "longitude"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.city}, {self.state}) - ${self.retail_price:.3f}/gal"
