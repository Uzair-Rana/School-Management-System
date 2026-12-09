"""Read-only Explore API: the agency class-wise, section-wise and teacher-wise (Owner and Admin)."""
from django.shortcuts import get_object_or_404
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import HasRole, SubscriptionAllows

from . import explore
from .models import Section, StaffProfile


class _Base(APIView):
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("OWNER", "ADMIN")]


class ClassesView(_Base):
    def get(self, request):
        return Response(explore.classes_overview(request.query_params.get("month")))


class SectionView(_Base):
    def get(self, request, pk):
        section = get_object_or_404(Section.objects.select_related("class_level", "incharge__user"), pk=pk)
        return Response(explore.section_detail(section, request.query_params.get("month")))


class TeachersView(_Base):
    def get(self, request):
        return Response(explore.teachers_overview(request.query_params.get("month")))


class TeacherView(_Base):
    def get(self, request, pk):
        staff = get_object_or_404(StaffProfile.objects.select_related("user", "campus"), pk=pk, user__role="TEACHER")
        return Response(explore.teacher_detail(staff, request.query_params.get("month")))
