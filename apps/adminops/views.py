from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.catalog.models import Faculty, Folder, Subject
from apps.moderation.models import ModeratorScope
from apps.submissions.models import QueueCounter, Submission
from core.permissions import IsAdminUserOnly
from core.storage import QUEUE_LIMIT_BYTES


def _get_user(user_id):
    try:
        return User.objects.get(id=user_id)
    except (User.DoesNotExist, ValueError, TypeError):
        return None


class GrantVerifierView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        user.is_verifier = True
        user.save(update_fields=["is_verifier"])
        return Response({"id": user.id, "is_verifier": True})


class RevokeVerifierView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        user.is_verifier = False
        user.save(update_fields=["is_verifier"])
        ModeratorScope.objects.filter(user=user).delete()
        return Response({"id": user.id, "is_verifier": False})


class ResetVerifierPasswordView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        if not user.is_verifier:
            return Response({"detail": "Not a verifier."}, status=400)
        new_password = request.data.get("new_password") or ""
        try:
            validate_password(new_password, user)
        except DjangoValidationError as e:
            return Response({"code": "VALIDATION_ERROR", "detail": list(e.messages)},
                            status=400)
        user.set_password(new_password)
        user.token_version += 1  # invalidate all previously issued JWTs
        user.save(update_fields=["password", "token_version"])
        return Response({"detail": "Password updated."})


class GrantScopesView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        folder_ids = request.data.get("folder_ids") or []
        folders = list(Folder.objects.filter(id__in=folder_ids))
        if len(folders) != len(set(folder_ids)):
            return Response({"code": "VALIDATION_ERROR",
                             "detail": "Unknown folder id."}, status=400)
        created = 0
        for f in folders:
            _, was_created = ModeratorScope.objects.get_or_create(
                user=user, folder=f,
                defaults={"granted_by": request.user})
            created += was_created
        return Response({"granted": created,
                         "total": ModeratorScope.objects.filter(user=user).count()})


class GrantSubjectScopesView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        try:
            subject = Subject.objects.get(id=request.data.get("subject_id"))
        except (Subject.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Subject not found."}, status=404)
        created = 0
        for f in Folder.objects.filter(subject=subject):
            _, was_created = ModeratorScope.objects.get_or_create(
                user=user, folder=f, defaults={"granted_by": request.user})
            created += was_created
        return Response({"granted": created,
                         "total": ModeratorScope.objects.filter(user=user).count()})


class GrantFacultyScopesView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        try:
            faculty = Faculty.objects.get(id=request.data.get("faculty_id"))
        except (Faculty.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Faculty not found."}, status=404)
        created = 0
        folders = Folder.objects.filter(subject__semester__faculty=faculty)
        for f in folders:
            _, was_created = ModeratorScope.objects.get_or_create(
                user=user, folder=f, defaults={"granted_by": request.user})
            created += was_created
        return Response({"granted": created,
                         "total": ModeratorScope.objects.filter(user=user).count()})


class RevokeScopesView(APIView):
    permission_classes = [IsAdminUserOnly]

    def post(self, request):
        user = _get_user(request.data.get("user_id"))
        if user is None:
            return Response({"detail": "User not found."}, status=404)
        folder_ids = request.data.get("folder_ids") or []
        deleted, _ = ModeratorScope.objects.filter(
            user=user, folder_id__in=folder_ids).delete()
        return Response({"revoked": deleted})


class ListScopesView(APIView):
    permission_classes = [IsAdminUserOnly]

    def get(self, request):
        user = _get_user(request.query_params.get("user_id"))
        if user is None:
            return Response({"detail": "User not found. Pass ?user_id=."}, status=404)
        scopes = (ModeratorScope.objects.filter(user=user)
                  .select_related("folder__subject__semester__faculty"))
        return Response([{"folder_id": s.folder_id, "path": str(s.folder)} for s in scopes])


class QueueStatsView(APIView):
    permission_classes = [IsAdminUserOnly]

    def get(self, request):
        counter = QueueCounter.objects.filter(id=1).first()
        return Response({
            "pending_bytes": counter.pending_bytes if counter else 0,
            "pending_count": Submission.objects.filter(status="pending").count(),
            "limit": QUEUE_LIMIT_BYTES,
        })
