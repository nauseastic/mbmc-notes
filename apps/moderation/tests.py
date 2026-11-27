import os
import shutil
import tempfile
from datetime import timedelta

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User
from apps.catalog.models import Faculty, Folder, Semester, Subject
from apps.submissions.models import QueueCounter, Submission

from .models import ModerationLog, ModeratorScope


def mod_token(user):
    t = AccessToken.for_user(user)
    t["mode"] = "moderator"
    t["is_verifier"] = True
    return str(t)


def normal_token(user):
    t = AccessToken.for_user(user)
    t["mode"] = "normal"
    return str(t)


def pdf(name="a.pdf"):
    return SimpleUploadedFile(name, b"%PDF-1.4 " + b"x" * 50,
                              content_type="application/pdf")


class ModerationTests(TestCase):
    def setUp(self):
        # Isolate file storage per test so media/ leftovers never interfere.
        self._tmp_media = tempfile.mkdtemp(prefix="mbmc-test-media-")
        self.addCleanup(shutil.rmtree, self._tmp_media, ignore_errors=True)
        self._media_override = override_settings(MEDIA_ROOT=self._tmp_media)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)

        fac = Faculty.objects.create(name="Sci", code="SCI")
        sem = Semester.objects.create(faculty=fac, number=1)
        sub = Subject.objects.create(semester=sem, name="Physics", code="PHY101")
        self.folder_a = Folder.objects.get(subject=sub, type="notes")
        self.folder_b = Folder.objects.get(subject=sub, type="assignments")
        self.uploader = User.objects.create_user(
            email="up@test.com", password="password123", is_verified=True)
        self.verifier = User.objects.create_user(
            email="mod@test.com", password="password123",
            is_verified=True, is_verifier=True)
        ModeratorScope.objects.create(user=self.verifier, folder=self.folder_a)
        self.vc = APIClient()
        self.vc.credentials(HTTP_AUTHORIZATION="Bearer " + mod_token(self.verifier))

    def _submit(self, folder, n=1):
        c = APIClient()
        c.force_authenticate(user=self.uploader)
        files = [pdf(f"f{i}.pdf") for i in range(n)]
        r = c.post(f"/api/folders/{folder.id}/submissions",
                   {"title": "T", "files": files}, format="multipart")
        self.assertEqual(r.status_code, 201)
        return r.json()["id"]

    def test_queue_scoped(self):
        ida = self._submit(self.folder_a)
        self._submit(self.folder_b)
        r = self.vc.get("/api/moderation/queue")
        self.assertEqual(r.status_code, 200)
        results = r.json()["results"]
        ids = [x["id"] for x in results]
        self.assertIn(ida, ids)
        self.assertEqual(len(ids), 1)
        item = [x for x in results if x["id"] == ida][0]
        self.assertIn("SCI/", item["directory_path"])
        self.assertEqual(item["uploader"], "up@test.com")

    def test_detail_out_of_scope_404(self):
        idb = self._submit(self.folder_b)
        self.assertEqual(
            self.vc.get(f"/api/moderation/submissions/{idb}").status_code, 404)

    def test_mode_and_verifier_enforced(self):
        ida = self._submit(self.folder_a)
        # non-verifier with moderator token -> 403
        plain = User.objects.create_user(
            email="p@test.com", password="password123", is_verified=True)
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION="Bearer " + mod_token(plain))
        self.assertEqual(c.get("/api/moderation/queue").status_code, 403)
        # verifier in normal mode -> 403
        c2 = APIClient()
        c2.credentials(HTTP_AUTHORIZATION="Bearer " + normal_token(self.verifier))
        self.assertEqual(
            c2.post(f"/api/moderation/submissions/{ida}/approve").status_code, 403)

    def test_approve_moves_files_and_frees_queue(self):
        ida = self._submit(self.folder_a)
        before = QueueCounter.objects.get(id=1).pending_bytes
        self.assertGreater(before, 0)
        old_rel = Submission.objects.get(id=ida).files.first().file.name
        self.assertTrue(old_rel.startswith("pending/"))
        old_abs = os.path.join(settings.MEDIA_ROOT, old_rel)
        r = self.vc.post(f"/api/moderation/submissions/{ida}/approve")
        self.assertEqual(r.status_code, 200)
        sub = Submission.objects.get(id=ida)
        self.assertEqual(sub.status, "approved")
        new_rel = sub.files.first().file.name
        self.assertTrue(new_rel.startswith("published/"))
        self.assertFalse(os.path.exists(old_abs))
        self.assertEqual(QueueCounter.objects.get(id=1).pending_bytes, before - sub.files.first().size)
        self.assertEqual(ModerationLog.objects.filter(
            submission=sub, action="approve").count(), 1)
        # visible in published items; second approve -> 404
        items = self.vc.get(f"/api/folders/{self.folder_a.id}/items").json()["results"]
        self.assertEqual(len(items), 1)
        self.assertEqual(
            self.vc.post(f"/api/moderation/submissions/{ida}/approve").status_code, 404)

    def test_decisions_email_uploader(self):
        from django.core import mail
        ida = self._submit(self.folder_a)
        mail.outbox.clear()
        self.vc.post(f"/api/moderation/submissions/{ida}/approve")
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("approved", mail.outbox[0].subject)
        self.assertEqual(mail.outbox[0].to, ["up@test.com"])

        id2 = self._submit(self.folder_a)
        mail.outbox.clear()
        self.vc.post(f"/api/moderation/submissions/{id2}/reject", {"reason": "dup"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("rejected", mail.outbox[0].subject)
        self.assertIn("dup", mail.outbox[0].body)

    def test_reject_requires_reason_and_sets_purge(self):
        ida = self._submit(self.folder_a)
        r = self.vc.post(f"/api/moderation/submissions/{ida}/reject", {"reason": ""})
        self.assertEqual(r.status_code, 400)
        r = self.vc.post(f"/api/moderation/submissions/{ida}/reject",
                         {"reason": "blurry scan"})
        self.assertEqual(r.status_code, 200)
        sub = Submission.objects.get(id=ida)
        self.assertEqual(sub.status, "rejected")
        self.assertEqual(sub.reject_reason, "blurry scan")
        self.assertIsNotNone(sub.purge_at)
        delta = sub.purge_at - timezone.now()
        self.assertTrue(timedelta(days=2) < delta < timedelta(days=4))
        self.assertEqual(QueueCounter.objects.get(id=1).pending_bytes, 0)
        # files kept until purge; uploader sees reason
        self.assertTrue(os.path.exists(
            os.path.join(settings.MEDIA_ROOT, sub.files.first().file.name)))
        c = APIClient()
        c.force_authenticate(user=self.uploader)
        mine = c.get(f"/api/me/submissions/{ida}").json()
        self.assertEqual(mine["reject_reason"], "blurry scan")

    def test_purge_command(self):
        ida = self._submit(self.folder_a)
        self.vc.post(f"/api/moderation/submissions/{ida}/reject", {"reason": "dup"})
        sub = Submission.objects.get(id=ida)
        rel = sub.files.first().file.name
        Submission.objects.filter(id=ida).update(
            purge_at=timezone.now() - timedelta(seconds=1))
        from django.core.management import call_command
        call_command("purge_rejected")
        self.assertFalse(Submission.objects.filter(id=ida).exists())
        self.assertFalse(os.path.exists(os.path.join(settings.MEDIA_ROOT, rel)))

    def test_approve_rollback_keeps_files_pending(self):
        import unittest.mock as mock

        ida = self._submit(self.folder_a, n=2)
        sub = Submission.objects.get(id=ida)
        self.assertEqual(sub.files.count(), 2)
        before = QueueCounter.objects.get(id=1).pending_bytes
        from core.storage import move_file_to_published as real_move

        calls = {"n": 0}

        def flaky(sf):
            calls["n"] += 1
            if calls["n"] == 2:
                raise RuntimeError("simulated disk failure")
            return real_move(sf)

        with mock.patch("apps.moderation.views.move_file_to_published",
                        side_effect=flaky):
            with self.assertRaises(RuntimeError):
                self.vc.post(f"/api/moderation/submissions/{ida}/approve")

        sub.refresh_from_db()
        self.assertEqual(sub.status, "pending")
        self.assertEqual(QueueCounter.objects.get(id=1).pending_bytes, before)
        for f in sub.files.all():
            self.assertTrue(f.file.name.startswith("pending/"))
            self.assertTrue(os.path.exists(
                os.path.join(settings.MEDIA_ROOT, f.file.name)))
        self.assertFalse(os.path.exists(
            os.path.join(settings.MEDIA_ROOT, "published", str(ida))))
