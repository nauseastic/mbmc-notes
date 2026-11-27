from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import EmailVerificationToken, User


class HealthTests(TestCase):
    def test_health_ok(self):
        r = APIClient().get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")


class CleanupTokensTests(TestCase):
    def test_cleanup_removes_stale_keeps_fresh(self):
        u = User.objects.create_user(email="t@test.com", password="password123")
        stale = EmailVerificationToken.create_for(u)
        EmailVerificationToken.objects.filter(id=stale.id).update(
            expires_at=timezone.now() - timedelta(days=31))
        fresh = EmailVerificationToken.create_for(u)
        used_old = EmailVerificationToken.create_for(u)
        EmailVerificationToken.objects.filter(id=used_old.id).update(
            used_at=timezone.now() - timedelta(days=8))

        call_command("cleanup_tokens")

        self.assertFalse(EmailVerificationToken.objects.filter(id=stale.id).exists())
        self.assertFalse(EmailVerificationToken.objects.filter(id=used_old.id).exists())
        self.assertTrue(EmailVerificationToken.objects.filter(id=fresh.id).exists())
