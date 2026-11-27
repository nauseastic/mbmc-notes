from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Faculty, Folder, Semester, Subject
from core.storage import (
    MAX_TOTAL_PER_SUBMISSION,
    PER_FILE_LIMITS,
    QUEUE_LIMIT_BYTES,
    FileValidationError,
    validate_file,
    validate_submission_files,
)

from .models import QueueCounter, Submission


def make_folder():
    f = Faculty.objects.create(name="Sci", code="SCI")
    sem = Semester.objects.create(faculty=f, number=1)
    sub = Subject.objects.create(semester=sem, name="Physics", code="PHY101")
    return Folder.objects.get(subject=sub, type="notes")


def make_user(email, verified=True):
    return User.objects.create_user(
        email=email, password="password123", is_verified=verified)


def pdf_file(name="a.pdf", size=100):
    return SimpleUploadedFile(name, b"%PDF-1.4 " + b"x" * size,
                              content_type="application/pdf")


def png_file(name="a.png", size=100):
    return SimpleUploadedFile(name, b"\x89PNG\r\n\x1a\n" + b"x" * size,
                              content_type="image/png")


def exe_file(name="a.exe"):
    return SimpleUploadedFile(name, b"MZ" + b"x" * 100,
                              content_type="application/octet-stream")


class ValidationUnitTests(TestCase):
    def test_per_file_image_cap(self):
        with self.assertRaises(FileValidationError):
            validate_file("a.png", "image/png",
                          PER_FILE_LIMITS["image"] + 1, b"\x89PNG\r\n\x1a\n")

    def test_total_cap(self):
        with self.assertRaises(FileValidationError):
            validate_submission_files([
                {"name": "a.pdf", "size": MAX_TOTAL_PER_SUBMISSION},
                {"name": "b.pdf", "size": 1},
            ])

    def test_magic_mismatch(self):
        with self.assertRaises(FileValidationError):
            validate_file("a.pdf", "application/pdf", 100, b"NOTAPDF!!!")


class SubmitApiTests(TestCase):
    def setUp(self):
        self.folder = make_folder()
        self.user = make_user("s@test.com")
        self.client = APIClient()
        self.client.force_authenticate(user=self.user)
        self.url = f"/api/folders/{self.folder.id}/submissions"

    def test_submit_ok(self):
        r = self.client.post(
            self.url, {"title": "Ch1", "files": [pdf_file()]}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content[:300])
        sub = Submission.objects.get(id=r.json()["id"])
        self.assertEqual(sub.status, "pending")
        self.assertEqual(sub.files.count(), 1)
        self.assertTrue(sub.files.first().file.name.startswith("pending/"))
        counter = QueueCounter.objects.get(id=1)
        self.assertGreater(counter.pending_bytes, 0)

    def test_reject_bad_type(self):
        r = self.client.post(
            self.url, {"title": "X", "files": [exe_file()]}, format="multipart")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["code"], "VALIDATION_ERROR")
        self.assertEqual(Submission.objects.count(), 0)

    def test_reject_mime_mismatch(self):
        bad = SimpleUploadedFile("x.pdf", b"%PDF-1.4 xx", content_type="image/png")
        r = self.client.post(
            self.url, {"title": "X", "files": [bad]}, format="multipart")
        self.assertEqual(r.status_code, 422)

    def test_reject_too_many_files(self):
        files = [pdf_file(f"a{i}.pdf") for i in range(6)]
        r = self.client.post(
            self.url, {"title": "X", "files": files}, format="multipart")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(Submission.objects.count(), 0)

    def test_queue_full(self):
        QueueCounter.objects.update_or_create(id=1, defaults={"pending_bytes": QUEUE_LIMIT_BYTES - 10})
        r = self.client.post(
            self.url, {"title": "X", "files": [pdf_file(size=100)]}, format="multipart")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.json()["code"], "QUEUE_FULL")
        self.assertEqual(Submission.objects.count(), 0)

    def test_unverified_blocked(self):
        u = make_user("u@test.com", verified=False)
        c = APIClient()
        c.force_authenticate(user=u)
        r = c.post(self.url, {"title": "X", "files": [pdf_file()]}, format="multipart")
        self.assertEqual(r.status_code, 403)


class ListingTests(TestCase):
    def setUp(self):
        self.folder = make_folder()
        self.alice = make_user("a@test.com")
        self.bob = make_user("b@test.com")

    def test_my_submissions_isolation_and_items(self):
        c = APIClient()
        c.force_authenticate(user=self.alice)
        url = f"/api/folders/{self.folder.id}/submissions"
        r = c.post(url, {"title": "A1", "files": [png_file()]}, format="multipart")
        self.assertEqual(r.status_code, 201)
        sub_id = r.json()["id"]

        # bob sees none of alice's
        cb = APIClient()
        cb.force_authenticate(user=self.bob)
        self.assertEqual(cb.get("/api/me/submissions").json()["results"], [])
        # bob gets 404 on alice's detail (no leak)
        self.assertEqual(cb.get(f"/api/me/submissions/{sub_id}").status_code, 404)
        # alice sees hers
        self.assertEqual(len(c.get("/api/me/submissions").json()["results"]), 1)
        self.assertEqual(c.get(f"/api/me/submissions/{sub_id}").status_code, 200)

        # pending not in published items
        self.assertEqual(
            c.get(f"/api/folders/{self.folder.id}/items").json()["results"], [])
        Submission.objects.filter(id=sub_id).update(status="approved")
        items = c.get(f"/api/folders/{self.folder.id}/items").json()["results"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["status"], "approved")


class DownloadTests(TestCase):
    def setUp(self):
        self.folder = make_folder()
        self.alice = make_user("a@test.com")
        self.bob = make_user("b@test.com")
        c = APIClient()
        c.force_authenticate(user=self.alice)
        r = c.post(f"/api/folders/{self.folder.id}/submissions",
                   {"title": "D", "files": [pdf_file()]},
                   format="multipart")
        self.assertEqual(r.status_code, 201)
        self.sub_id = r.json()["id"]
        self.file_id = r.json()["files"][0]["id"]
        self.assertEqual(r.json()["files"][0]["url"], f"/api/files/{self.file_id}")

    def _get(self, user=None, token=None):
        c = APIClient()
        if token:
            c.credentials(HTTP_AUTHORIZATION="Bearer " + token)
        elif user:
            c.force_authenticate(user=user)
        return c.get(f"/api/files/{self.file_id}")

    def test_pending_hidden_from_others_owner_allowed(self):
        self.assertEqual(self._get(user=self.bob).status_code, 404)
        r = self._get(user=self.alice)
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"%PDF", b"".join(r.streaming_content))

    def test_approved_visible_to_any_verified(self):
        Submission.objects.filter(id=self.sub_id).update(status="approved")
        r = self._get(user=self.bob)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Disposition"], "attachment; filename=\"a.pdf\"")

    def test_scoped_moderator_can_preview_pending(self):
        from rest_framework_simplejwt.tokens import AccessToken

        from apps.moderation.models import ModeratorScope
        mod = make_user("m@test.com")
        mod.is_verifier = True
        mod.save(update_fields=["is_verifier"])
        ModeratorScope.objects.create(user=mod, folder=self.folder)
        t = AccessToken.for_user(mod)
        t["mode"] = "moderator"
        self.assertEqual(self._get(token=str(t)).status_code, 200)

    def test_unverified_forbidden(self):
        u = make_user("u@test.com", verified=False)
        self.assertEqual(self._get(user=u).status_code, 403)
