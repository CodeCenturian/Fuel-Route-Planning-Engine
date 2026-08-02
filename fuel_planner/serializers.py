from rest_framework import serializers


class RouteRequestSerializer(serializers.Serializer):
    start = serializers.CharField(
        required=True,
        help_text="Start location: a US address/city string, or 'lat,lon'.",
    )
    finish = serializers.CharField(
        required=True,
        help_text="Finish location: a US address/city string, or 'lat,lon'.",
    )
