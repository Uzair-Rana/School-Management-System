import json

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from academics.models import TimetableEntry
from academics.services import teacher_section_ids
from core import vault
from core.audit import audit

from .models import Paper, PaperAccessLog, PaperPage
from .sanitize import clean_html

ALLOWED_TYPES = {
    "image/jpeg", "image/png", "image/webp", "image/heic", "image/heif", "application/pdf",
    "application/msword", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}
MAX_FILE = 15 * 1024 * 1024
MAX_PAGES = 40
QUESTION_TYPES = {"MCQ", "TRUE_FALSE", "FILL", "SHORT", "LONG"}


def log(paper, user, action, detail=""):
    PaperAccessLog.objects.create(paper=paper, user=user, action=action, detail=detail[:200])


def teacher_can_use_section(user, section):
    staff = getattr(user, "staff_profile", None)
    if staff is None:
        return False
    return (section.id in teacher_section_ids(user) or section.incharge_id == staff.id
            or TimetableEntry.objects.filter(section=section, teacher=staff).exists())


def _own(user, paper):
    if user.role != "TEACHER" or paper.teacher.user_id != user.id:
        raise PermissionDenied("This is not your paper.")


def _editable(user, paper):
    _own(user, paper)
    if not paper.editable_by_teacher:
        raise PermissionDenied("This paper has been sent and is sealed. Ask the Admin to return it for changes.")


# ---------------------------------------------------------------- written-in-app content
def clean_content(content):
    """Validate the paper builder's JSON: {"sections": [{"title", "instructions", "questions": [...]}]}."""
    if not isinstance(content, dict) or not isinstance(content.get("sections"), list):
        raise ValidationError({"content": "Invalid paper content."})
    total = 0
    for s in content["sections"]:
        if not isinstance(s.get("questions", []), list):
            raise ValidationError({"content": "Invalid section."})
        s["title"] = clean_html(s.get("title", ""))[:300]
        s["instructions"] = clean_html(s.get("instructions", ""))[:2000]
        for q in s.get("questions", []):
            q["text"] = clean_html(q.get("text", ""))
            q["options"] = [clean_html(o)[:500] for o in (q.get("options") or [])][:8]
            if q.get("type") not in QUESTION_TYPES:
                raise ValidationError({"content": f"Unknown question type {q.get('type')}."})
            try:
                total += float(q.get("marks") or 0)
            except (TypeError, ValueError):
                raise ValidationError({"content": "Marks must be numbers."})
    content["total_marks"] = total
    return content


def read_content(paper):
    return json.loads(vault.decrypt_text(paper.content_enc)) if paper.content_enc else {"sections": []}


# ---------------------------------------------------------------- teacher
@transaction.atomic
def create(user, *, section, subject, kind, session, **meta):
    if user.role != "TEACHER":
        raise PermissionDenied("Only teachers send papers.")
    if not teacher_can_use_section(user, section):
        raise PermissionDenied("You can only send papers for classes you teach.")
    if kind not in Paper.Kind.values:
        raise ValidationError({"kind": "UPLOAD or COMPOSED."})
    paper = Paper.objects.create(teacher=user.staff_profile, section=section, subject=subject, kind=kind,
                                 session=session, **meta)
    return paper


@transaction.atomic
def update(user, paper, *, content=None, **meta):
    _editable(user, paper)
    if "section" in meta and not teacher_can_use_section(user, meta["section"]):
        raise PermissionDenied("You can only send papers for classes you teach.")
    for k, v in meta.items():
        setattr(paper, k, v)
    if content is not None:
        if paper.kind != Paper.Kind.COMPOSED:
            raise ValidationError({"content": "Only papers written in the app have content."})
        content = clean_content(content)
        paper.content_enc = vault.encrypt_text(json.dumps(content))
        if content["total_marks"]:
            paper.total_marks = int(content["total_marks"]) if float(content["total_marks"]).is_integer() else paper.total_marks
    paper.save()
    return paper


@transaction.atomic
def add_pages(user, paper, files):
    _editable(user, paper)
    if paper.pages.count() + len(files) > MAX_PAGES:
        raise ValidationError({"files": f"Up to {MAX_PAGES} pages per paper."})
    start = (paper.pages.order_by("-order").values_list("order", flat=True).first() or 0) + 1
    out = []
    for i, f in enumerate(files):
        ctype = (f.content_type or "").lower()
        if ctype not in ALLOWED_TYPES:
            raise ValidationError({"files": f"{f.name}: use photos (JPG/PNG), PDF or Word files."})
        if f.size > MAX_FILE:
            raise ValidationError({"files": f"{f.name} is larger than 15 MB."})
        key = vault.store(f.read())
        out.append(PaperPage.objects.create(paper=paper, order=start + i, storage_key=key,
                                            original_name=f.name[:200], content_type=ctype, size=f.size))
    paper.save(update_fields=["updated_at"])
    return out


@transaction.atomic
def remove_page(user, paper, page):
    _editable(user, paper)
    vault.remove(page.storage_key)
    page.delete()


@transaction.atomic
def reorder(user, paper, ids):
    _editable(user, paper)
    pages = {str(p.id): p for p in paper.pages.all()}
    for i, pid in enumerate(ids):
        if str(pid) in pages:
            pages[str(pid)].order = i + 1
            pages[str(pid)].save(update_fields=["order"])


@transaction.atomic
def submit(user, paper):
    _editable(user, paper)
    if paper.kind == Paper.Kind.UPLOAD and not paper.pages.exists():
        raise ValidationError({"pages": "Add at least one photo or file."})
    if paper.kind == Paper.Kind.COMPOSED and not any(s.get("questions") for s in read_content(paper)["sections"]):
        raise ValidationError({"content": "Add at least one question."})
    paper.status = Paper.Status.SUBMITTED
    paper.submitted_at = timezone.now()
    paper.admin_note = ""
    paper.save()
    log(paper, user, "SUBMIT")
    audit(user, "SEND_PAPER", f"{paper.section} {paper.subject}", exam=paper.exam_type)
    transaction.on_commit(lambda: _notify_admins(paper))
    return paper


@transaction.atomic
def delete_draft(user, paper):
    _own(user, paper)
    if paper.status != Paper.Status.DRAFT:
        raise PermissionDenied("Only drafts can be deleted.")
    for p in paper.pages.all():
        vault.remove(p.storage_key)
    paper.delete()


# ---------------------------------------------------------------- composition desk (Admin)
def _admin(user):
    if user.role != "ADMIN":
        raise PermissionDenied("Only the Admin works on submitted papers.")


@transaction.atomic
def start(user, paper):
    _admin(user)
    if paper.status != Paper.Status.SUBMITTED:
        raise ValidationError("Only newly sent papers can be started.")
    paper.status = Paper.Status.IN_PROGRESS
    paper.save()
    log(paper, user, "START")
    transaction.on_commit(lambda: _notify_teacher(paper, "is being composed"))
    return paper


@transaction.atomic
def return_for_changes(user, paper, note):
    _admin(user)
    if paper.status not in (Paper.Status.SUBMITTED, Paper.Status.IN_PROGRESS, Paper.Status.READY):
        raise ValidationError("This paper is not with the composition desk.")
    if not (note or "").strip():
        raise ValidationError({"note": "Tell the teacher what to change."})
    paper.status = Paper.Status.RETURNED
    paper.admin_note = note.strip()
    paper.save()
    log(paper, user, "RETURN", note)
    transaction.on_commit(lambda: _notify_teacher(paper, f"was returned for changes: {paper.admin_note}"))
    return paper


@transaction.atomic
def upload_final(user, paper, f):
    _admin(user)
    if paper.status in (Paper.Status.DRAFT, Paper.Status.RETURNED):
        raise ValidationError("The teacher has not sent this paper yet.")
    ctype = (f.content_type or "").lower()
    if ctype not in ALLOWED_TYPES or f.size > MAX_FILE:
        raise ValidationError({"file": "Upload the typed paper as Word, PDF or an image (max 15 MB)."})
    if paper.composed_key:
        vault.remove(paper.composed_key)
    paper.composed_key = vault.store(f.read())
    paper.composed_name = f.name[:200]
    paper.composed_type = ctype
    if paper.status == Paper.Status.SUBMITTED:
        paper.status = Paper.Status.IN_PROGRESS
    paper.save()
    log(paper, user, "UPLOAD_FINAL", f.name)
    return paper


@transaction.atomic
def mark_ready(user, paper):
    _admin(user)
    if paper.status not in (Paper.Status.SUBMITTED, Paper.Status.IN_PROGRESS):
        raise ValidationError("Only papers with the composition desk can be marked ready.")
    paper.status = Paper.Status.READY
    paper.ready_at = timezone.now()
    paper.save()
    log(paper, user, "READY")
    transaction.on_commit(lambda: _notify_teacher(paper, "is composed and ready for the exam"))
    return paper


# ---------------------------------------------------------------- notifications
def _label(paper):
    return f"{paper.get_exam_type_display()} · {paper.subject} · {paper.section}"


def _notify_admins(paper):
    from accounts.models import User
    from notifications.services import notify

    for admin in User.objects.filter(role="ADMIN", is_active=True):
        notify("paper_submitted", {"title": "New paper for composition", "body": f"{paper.teacher.user.display_name} "
                                   f"sent {_label(paper)}.", "teacher": paper.teacher.user.display_name,
                                   "paper": _label(paper)}, user=admin)


def _notify_teacher(paper, what):
    from notifications.services import notify

    notify("paper_status", {"title": "Your exam paper", "body": f"Your paper {_label(paper)} {what}.",
                            "paper": _label(paper), "status": what}, user=paper.teacher.user)
