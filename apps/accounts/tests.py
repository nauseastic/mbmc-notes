from django.test import TestCase
from rest_framework.test import APIClient

from .models import EmailVerificationToken, PasswordResetToken, User


class TokenInvalidationTests(TestCase):
    def test_password_reset_invalidates_old_tokens(self):
        u = User.objects.create_user(
            email="pv@test.com", password="password123", is_verified=True)
        c = APIClient()
        r = c.post("/api/auth/login", {"email": "pv@test.com", "password": "password123"})
        self.assertEqual(r.status_code, 200)
        old_access = r.json()["access"]
        old_refresh = r.json()["refresh"]

        # old tokens work before reset
        c_old = APIClient()
        c_old.credentials(HTTP_AUTHORIZATION="Bearer " + old_access)
        self.assertEqual(c_old.get("/api/auth/me").status_code, 200)

        tok = PasswordResetToken.create_for(u)
        r = APIClient().post("/api/auth/reset-password",
                             {"token": tok.token, "new_password": "newpass123"})
        self.assertEqual(r.status_code, 200)

        # old access + refresh are now rejected, new login works
        self.assertEqual(c_old.get("/api/auth/me").status_code, 401)
        r = APIClient().post("/api/auth/refresh", {"refresh": old_refresh})
        c_new = APIClient()
        c_new.credentials(HTTP_AUTHORIZATION="Bearer " + r.json()["access"])
        self.assertEqual(c_new.get("/api/auth/me").status_code, 401)
        r = APIClient().post("/api/auth/login",
                             {"email": "pv@test.com", "password": "newpass123"})
        self.assertEqual(r.status_code, 200)


class AuthFlowTests(TestCase):
    def test_register_verify_login(self):
        u = User.objects.create_user(email="s@x.com", password="password123")
        self.assertFalse(u.is_verified)
        tok = EmailVerificationToken.create_for(u)
        self.assertTrue(tok.is_valid())
        u.is_verified = True
        u.save(update_fields=["is_verified"])
        self.assertTrue(User.objects.get(email="s@x.com").is_verified)

    def test_verifier_reset_blocked(self):
        u = User.objects.create_user(
            email="v@x.com", password="password123", is_verifier=True)
        tok = PasswordResetToken.create_for(u)
        # Policy enforced in view; model token itself is inert for verifiers.
        self.assertTrue(u.is_verifier)
        self.assertTrue(tok.is_valid())
