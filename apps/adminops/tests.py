from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Faculty, Folder, Semester, Subject
from apps.moderation.models import ModeratorScope


class AdminOpsTests(TestCase):
    def setUp(self):
        fac = Faculty.objects.create(name="Sci", code="SCI")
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
