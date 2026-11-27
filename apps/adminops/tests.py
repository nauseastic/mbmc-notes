from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Faculty, Folder, Semester, Subject
from apps.moderation.models import ModerationLog, ModeratorScope


class AdminOpsTests(TestCase):
    def setUp(self):
        fac = Faculty.objects.create(name="Sci", code="SCI")
        self.fac = fac
        sem = Semester.objects.create(faculty=fac, number=1)
        self.subject = Subject.objects.create(semester=sem, name="Physics", code="PHY101")
        self.folders = list(Folder.objects.filter(subject=self.subject))
        self.admin = User.objects.create_superuser(
            email="a@test.com", password="password123")
        self.user = User.objects.create_user(
            email="u@test.com", password="password123", is_verified=True)
        self.c = APIClient()
        self.c.force_authenticate(user=self.admin)

    def test_grant_revoke_verifier_clears_scopes(self):
        r = self.c.post("/api/admin/verifiers/grant", {"user_id": self.user.id})
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_verifier)
        self.c.post("/api/admin/scopes/grant",
                    {"user_id": self.user.id,
                     "folder_ids": [self.folders[0].id]}, format="json")
        self.assertEqual(ModeratorScope.objects.filter(user=self.user).count(), 1)
        self.c.post("/api/admin/verifiers/revoke", {"user_id": self.user.id})
        self.user.refresh_from_db()
        self.assertFalse(self.user.is_verifier)
        self.assertEqual(ModeratorScope.objects.filter(user=self.user).count(), 0)

    def test_grant_subject_and_queue_stats(self):
        self.c.post("/api/admin/verifiers/grant", {"user_id": self.user.id})
        r = self.c.post("/api/admin/scopes/grant-subject",
                        {"user_id": self.user.id, "subject_id": self.subject.id})
        self.assertEqual(r.json()["granted"], 2)  # notes + assignments
        r = self.c.get("/api/admin/scopes", {"user_id": self.user.id})
        self.assertEqual(len(r.json()), 2)
        r = self.c.get("/api/admin/queue-stats")
        self.assertEqual(r.json()["pending_count"], 0)
        self.assertIn("limit", r.json())

    def test_grant_faculty_bulk(self):
        self.c.post("/api/admin/verifiers/grant", {"user_id": self.user.id})
        r = self.c.post("/api/admin/scopes/grant-faculty",
                        {"user_id": self.user.id, "faculty_id": self.fac.id})
        self.assertEqual(r.json()["granted"], 2)
        r2 = self.c.post("/api/admin/scopes/grant-faculty",
                         {"user_id": self.user.id, "faculty_id": self.fac.id})
        self.assertEqual(r2.json()["granted"], 0)  # idempotent
        self.assertEqual(r2.json()["total"], 2)

    def test_reset_verifier_password(self):
        self.c.post("/api/admin/verifiers/grant", {"user_id": self.user.id})
        r = self.c.post("/api/admin/verifiers/reset-password",
                        {"user_id": self.user.id, "new_password": "newpass123"})
        self.assertEqual(r.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("newpass123"))
        # non-verifier reset rejected
        plain = User.objects.create_user(email="p@test.com", password="password123")
        r = self.c.post("/api/admin/verifiers/reset-password",
                        {"user_id": plain.id, "new_password": "newpass123"})
        self.assertEqual(r.status_code, 400)

    def test_non_staff_forbidden(self):
        c = APIClient()
        c.force_authenticate(user=self.user)
        self.assertEqual(
            c.post("/api/admin/verifiers/grant", {"user_id": self.user.id}).status_code, 403)

    def test_delete_guard_and_audit_retention(self):
        import os
        import shutil
        import tempfile

        from django.conf import settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import override_settings

        from apps.submissions.models import Submission

        tmp = tempfile.mkdtemp(prefix="mbmc-admin-del-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        with override_settings(MEDIA_ROOT=tmp):
            # uploader submits, then it is approved (simulated via DB)
            c = APIClient()
            c.force_authenticate(user=self.user)
            pdf = SimpleUploadedFile("a.pdf", b"%PDF-1.4 " + b"x" * 20,
                                     content_type="application/pdf")
            r = c.post(f"/api/folders/{self.folders[0].id}/submissions",
                       {"title": "keepme", "files": [pdf]}, format="multipart")
            self.assertEqual(r.status_code, 201)
            sub_id = r.json()["id"]
            Submission.objects.filter(id=sub_id).update(status="approved")
            sub = Submission.objects.get(id=sub_id)
            rel = sub.files.first().file.name
            abs_path = os.path.join(tmp, rel)
            self.assertTrue(os.path.exists(abs_path))
            log = ModerationLog.objects.create(
                submission=sub, submission_ref=sub.id, submission_title=sub.title,
                reviewer=self.admin, action="approve")

            # delete blocked without force
            r = self.c.delete(f"/api/admin/subjects/{self.subject.id}/")
            self.assertEqual(r.status_code, 409)
            self.assertEqual(r.json()["code"], "HAS_CONTENT")
            self.assertTrue(Submission.objects.filter(id=sub_id).exists())

            # forced delete cascades, removes files from disk, keeps audit log
            r = self.c.delete(f"/api/admin/subjects/{self.subject.id}/?force=true")
            self.assertEqual(r.status_code, 204)
            self.assertFalse(Submission.objects.filter(id=sub_id).exists())
            self.assertFalse(os.path.exists(abs_path))
            log.refresh_from_db()
            self.assertIsNone(log.submission_id)
            self.assertEqual(log.submission_ref, sub_id)
            self.assertEqual(log.submission_title, "keepme")

    def test_verifier_reset_invalidates_old_tokens(self):
        self.c.post("/api/admin/verifiers/grant", {"user_id": self.user.id})
        r = APIClient().post("/api/auth/login",
                             {"email": "u@test.com", "password": "password123"})
        self.assertEqual(r.status_code, 200)
        old_access = r.json()["access"]
        c_old = APIClient()
        c_old.credentials(HTTP_AUTHORIZATION="Bearer " + old_access)
        self.assertEqual(c_old.get("/api/auth/me").status_code, 200)

        r = self.c.post("/api/admin/verifiers/reset-password",
                        {"user_id": self.user.id, "new_password": "newpass123"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(c_old.get("/api/auth/me").status_code, 401)
