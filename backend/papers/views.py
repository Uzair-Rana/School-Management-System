"""Exam papers API. Teachers: their own papers (content only while draft / returned).
Admin (composition desk): every sent paper, with download / print and an access log."""
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from academics.models import AcademicSession
from accounts.views import raise_drf
from core import vault
from core.permissions import HasRole, RequiresFeature, SubscriptionAllows

from . import services
from .models import Paper, PaperPage


class PageSerializer(serializers.ModelSerializer):
    class Meta:
        model = PaperPage
        fields = ["id", "order", "original_name", "content_type", "size"]


class PaperSerializer(serializers.ModelSerializer):
    teacher_name = serializers.CharField(source="teacher.user.display_name", read_only=True)
    section_label = serializers.CharField(source="section.__str__", read_only=True)
    subject_name = serializers.CharField(source="subject.name", read_only=True)
    exam_type_label = serializers.CharField(source="get_exam_type_display", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    page_count = serializers.SerializerMethodField()
    sealed = serializers.SerializerMethodField()

    class Meta:
        model = Paper
        fields = ["id", "teacher_name", "section", "section_label", "subject", "subject_name", "exam_type",
                  "exam_type_label", "title", "exam_date", "total_marks", "duration_minutes", "kind", "status",
                  "status_label", "note_to_composer", "admin_note", "composed_name", "page_count", "sealed",
                  "submitted_at", "ready_at", "created_at", "updated_at"]
        read_only_fields = ["kind", "status", "admin_note", "composed_name", "submitted_at", "ready_at"]

    def get_page_count(self, obj):
        return obj.pages.count()

    def get_sealed(self, obj):
        return not obj.editable_by_teacher


class PaperViewSet(viewsets.ModelViewSet):
    serializer_class = PaperSerializer
    permission_classes = [IsAuthenticated, SubscriptionAllows, HasRole("TEACHER", "ADMIN"),
                          RequiresFeature("paper_vault")]
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        qs = Paper.objects.select_related("teacher__user", "section__class_level", "subject")
        u = self.request.user
        if u.role == "TEACHER":
            return qs.filter(teacher__user=u)
        qs = qs.exclude(status=Paper.Status.DRAFT)  # the desk only sees sent papers
        p = self.request.query_params
        for f in ("status", "exam_type", "subject", "section"):
            if v := p.get(f):
                qs = qs.filter(**{f: v})
        return qs

    # ---- detail: the teacher sees content only while it is a draft / returned; the Admin always (logged)
    def retrieve(self, request, *args, **kwargs):
        paper = self.get_object()
        data = PaperSerializer(paper).data
        show = request.user.role == "ADMIN" or paper.editable_by_teacher
        if show:
            data["pages"] = PageSerializer(paper.pages.all(), many=True).data
            data["content"] = services.read_content(paper) if paper.kind == Paper.Kind.COMPOSED else None
            if request.user.role == "ADMIN":
                services.log(paper, request.user, "VIEW")
                data["access_log"] = [{"user": a.user.display_name if a.user else "-", "action": a.action,
                                       "detail": a.detail, "at": a.at} for a in paper.access_log.select_related("user")[:100]]
        return Response(data)

    def create(self, request):
        s = PaperSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        session = AcademicSession.objects.filter(is_current=True).first()
        if session is None:
            raise ValidationError({"session": "No current academic session."})
        d = dict(s.validated_data)
        try:
            paper = services.create(request.user, kind=request.data.get("kind"), session=session, **d)
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return Response(PaperSerializer(paper).data, status=201)

    def partial_update(self, request, *args, **kwargs):
        paper = self.get_object()
        s = PaperSerializer(paper, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        try:
            services.update(request.user, paper, content=request.data.get("content"), **s.validated_data)
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return self.retrieve(request)

    def update(self, request, *args, **kwargs):
        return self.partial_update(request, *args, **kwargs)

    def destroy(self, request, *args, **kwargs):
        try:
            services.delete_draft(request.user, self.get_object())
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return Response(status=204)

    # ---- pages (camera photos / gallery / PDF / Word)
    @action(detail=True, methods=["post"])
    def pages(self, request, pk=None):
        files = request.FILES.getlist("files")
        if not files:
            raise ValidationError({"files": "Choose photos or files."})
        try:
            services.add_pages(request.user, self.get_object(), files)
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        return self.retrieve(request)

    @action(detail=True, methods=["post"], url_path="pages/order")
    def order(self, request, pk=None):
        try:
            services.reorder(request.user, self.get_object(), request.data.get("ids") or [])
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return self.retrieve(request)

    @action(detail=True, methods=["delete"], url_path=r"pages/(?P<page_id>\d+)")
    def remove_page(self, request, pk=None, page_id=None):
        paper = self.get_object()
        try:
            services.remove_page(request.user, paper, get_object_or_404(PaperPage, pk=page_id, paper=paper))
        except DjangoPermissionDenied as e:
            raise_drf(e)
        return self.retrieve(request)

    @action(detail=True, methods=["get"], url_path=r"pages/(?P<page_id>\d+)/file")
    def page_file(self, request, pk=None, page_id=None):
        paper = self.get_object()
        if request.user.role == "TEACHER" and not paper.editable_by_teacher:
            raise PermissionDenied("This paper is sealed.")
        page = get_object_or_404(PaperPage, pk=page_id, paper=paper)
        if request.user.role == "ADMIN":
            services.log(paper, request.user, "DOWNLOAD" if request.query_params.get("download") else "VIEW",
                         page.original_name)
        return _file(vault.load(page.storage_key), page.content_type, page.original_name,
                     attachment=bool(request.query_params.get("download")))

    # ---- teacher sends it
    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._do(services.submit, request)

    # ---- composition desk
    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self._do(services.start, request)

    @action(detail=True, methods=["post"], url_path="return")
    def return_(self, request, pk=None):
        return self._do(services.return_for_changes, request, request.data.get("note", ""))

    @action(detail=True, methods=["post"])
    def ready(self, request, pk=None):
        return self._do(services.mark_ready, request)

    @action(detail=True, methods=["post"])
    def final(self, request, pk=None):
        f = request.FILES.get("file")
        if not f:
            raise ValidationError({"file": "Choose the typed paper file."})
        return self._do(services.upload_final, request, f)

    @action(detail=True, methods=["get"], url_path="final/file")
    def final_file(self, request, pk=None):
        paper = self.get_object()
        if request.user.role != "ADMIN" or not paper.composed_key:
            raise PermissionDenied("Not available.")
        services.log(paper, request.user, "DOWNLOAD", paper.composed_name)
        return _file(vault.load(paper.composed_key), paper.composed_type, paper.composed_name, attachment=True)

    @action(detail=True, methods=["post"], url_path="log")
    def log_action(self, request, pk=None):
        """The desk records prints and Word downloads made in the browser."""
        if request.user.role != "ADMIN":
            raise PermissionDenied("Only the Admin.")
        act = request.data.get("action")
        if act not in ("PRINT", "DOWNLOAD"):
            raise ValidationError({"action": "PRINT or DOWNLOAD"})
        services.log(self.get_object(), request.user, act, request.data.get("detail", ""))
        return Response({"ok": True})

    def _do(self, fn, request, *args):
        paper = self.get_object()
        try:
            fn(request.user, paper, *args)
        except (DjangoValidationError, DjangoPermissionDenied) as e:
            raise_drf(e)
        paper.refresh_from_db()
        return Response(PaperSerializer(paper).data)


def _file(data, ctype, name, attachment=False):
    resp = HttpResponse(data, content_type=ctype or "application/octet-stream")
    resp["Content-Disposition"] = f'{"attachment" if attachment else "inline"}; filename="{name}"'
    resp["Cache-Control"] = "no-store"
    return resp

