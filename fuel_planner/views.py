import hashlib
from requests import RequestException
# pyrefly: ignore [missing-import]
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from django.conf import settings
from django.core.cache import cache

from fuel_planner.serializers import RouteRequestSerializer
from fuel_planner.services.geocode import GeocodeError
from fuel_planner.services.optimizer import InfeasibleRouteError
from fuel_planner.services.planner import plan_route
from fuel_planner.services.routing import RoutingError


class RoutePlanView(APIView):
    """
    POST /api/route/
    Body: {"start": "Chicago, IL", "finish": "Dallas, TX"}
      (or {"start": "41.8781,-87.6298", "finish": "32.7767,-96.7970"} to skip geocoding)

    Returns the route geometry, the optimal fuel stops along it, and the
    total projected fuel cost.
    """

    def post(self, request):
        serializer = RouteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        start = serializer.validated_data["start"].strip()
        finish = serializer.validated_data["finish"].strip()

        raw_key = f"{start.lower()}:{finish.lower()}"
        cache_key = f"route_{hashlib.md5(raw_key.encode('utf-8')).hexdigest()}"
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)

        try:
            result = plan_route(start, finish)
        except GeocodeError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except RoutingError as e:
            return Response({"error": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except InfeasibleRouteError as e:
            return Response({"error": str(e)}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        except RequestException as e:
            return Response(
                {"error": f"An upstream mapping/geocoding service failed: {e}"},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        cache.set(cache_key, result, settings.ROUTE_CACHE_TTL_SECONDS)
        return Response(result, status=status.HTTP_200_OK)
