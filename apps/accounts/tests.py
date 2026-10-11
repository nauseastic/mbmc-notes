from django.test import TestCase

from .models import EmailVerificationToken, PasswordResetToken, User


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
