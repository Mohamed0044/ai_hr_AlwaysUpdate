from django.core.exceptions import ValidationError
from django.test import TestCase

from core.models import Candidate


class CandidatePhoneTests(TestCase):
    def test_phone_validator_rejects_invalid_model_values(self):
        field = Candidate._meta.get_field("phone")
        for value in ("not-a-number", "+962abc", "123", "1" * 16):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                field.clean(value, None)
        for value in ("+962791234567", "0791234567"):
            self.assertEqual(field.clean(value, None), value)

    def test_candidate_api_validates_phone_before_saving(self):
        payload = {"full_name": "Test Candidate", "email": "phone-test@example.test", "phone": "not-a-number"}
        response = self.client.post("/api/candidates/", payload, content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("phone", response.json())
        self.assertFalse(Candidate.objects.exists())
        payload["phone"] = "+962791234567"
        response = self.client.post("/api/candidates/", payload, content_type="application/json")
        self.assertEqual(response.status_code, 201, response.content)
