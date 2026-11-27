"""Queue-cap concurrency test.

select_for_update() is a silent no-op on SQLite, so this test only runs on
Postgres (has_select_for_update) — use docker-compose.yml to spin one up:

    docker compose up -d db
    POSTGRES_DB=mbmcnotes POSTGRES_USER=mbmcnotes \
    POSTGRES_PASSWORD=mbmcnotes python manage.py test apps.submissions
"""
from concurrent.futures import ThreadPoolExecutor

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import close_old_connections
from django.test import TransactionTestCase, skipUnlessDBFeature
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Faculty, Folder, Semester, Subject
from core.storage import QUEUE_LIMIT_BYTES

from .models import QueueCounter, Submission

PDF_BODY = b"%PDF-1.4 " + b"x" * 43  # deterministic 52 bytes
FILE_SIZE = len(PDF_BODY)


def make_pdf():
    return SimpleUploadedFile("race.pdf", PDF_BODY, content_type="application/pdf")


@skipUnlessDBFeature("has_select_for_update")
class QueueRaceTests(TransactionTestCase):
    def setUp(self):
        fac = Faculty.objects.create(name="Sci", code="SCI")
        sem = Semester.objects.create(faculty=fac, number=1)
        sub = Subject.objects.create(semester=sem, name="Physics", code="PHY101")
        self.folder = Folder.objects.get(subject=sub, type="notes")
        self.user = User.objects.create_user(
            email="race@test.com", password="password123", is_verified=True)
        # Only room for exactly 2 more submissions of FILE_SIZE.
        QueueCounter.objects.update_or_create(
            id=1, defaults={"pending_bytes": QUEUE_LIMIT_BYTES - 2 * FILE_SIZE - 1})

    def _attempt(self):
        close_old_connections()
        try:
            c = APIClient()
            c.force_authenticate(user=self.user)
            r = c.post(f"/api/folders/{self.folder.id}/submissions",
                       {"title": "race", "files": [make_pdf()]}, format="multipart")
            return r.status_code
        finally:
            close_old_connections()

    def test_cap_not_exceeded_under_concurrency(self):
        with ThreadPoolExecutor(max_workers=8) as ex:
            codes = list(ex.map(lambda _: self._attempt(), range(8)))

        self.assertTrue(all(c in (201, 503) for c in codes), codes)
        self.assertEqual(codes.count(201), 2, codes)
        self.assertEqual(codes.count(503), 6, codes)
        counter = QueueCounter.objects.get(id=1)
        self.assertLessEqual(counter.pending_bytes, QUEUE_LIMIT_BYTES)
        self.assertEqual(counter.pending_bytes, QUEUE_LIMIT_BYTES - 1)
        self.assertEqual(Submission.objects.count(), 2)
