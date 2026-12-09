from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import live


class LiveView(APIView):
    """GET /api/live -> {"attendance": 12, "timetable": 3, ...}. Cheap; polled by every open screen."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(live.versions())
