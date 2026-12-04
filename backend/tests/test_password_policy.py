import unittest
from datetime import datetime, timedelta, timezone

from app.domain.password_policy import password_expired, validate_password


class PasswordPolicyTests(unittest.TestCase):
    def test_password_length_and_bcrypt_byte_limit(self):
        validate_password("Abc1!x")
        validate_password("Aa1!" + "é" * 34)
        for password in (
            "Ab1!x", "abcdef1!", "ABCDEF1!", "Abcdef!!", "Abcdef12",
            "Abcde1  ", "Aa1!" + "é" * 35, "Aa1!\ud800",
        ):
            with self.subTest(password=password), self.assertRaises(ValueError):
                validate_password(password)

    def test_expiration_at_the_exact_boundary(self):
        changed = datetime(2026, 1, 1, tzinfo=timezone.utc)
        boundary = changed + timedelta(days=90)
        self.assertFalse(password_expired(changed, boundary - timedelta(microseconds=1), 90))
        self.assertTrue(password_expired(changed, boundary, 90))
        self.assertTrue(password_expired(changed, boundary.astimezone(timezone(timedelta(hours=2))), 90))

    def test_invalid_configuration_or_naive_timestamps_are_rejected(self):
        now = datetime.now(timezone.utc)
        with self.assertRaises(ValueError):
            password_expired(now, now, 0)
        with self.assertRaises(ValueError):
            password_expired(now.replace(tzinfo=None), now, 90)


if __name__ == "__main__":
    unittest.main()
