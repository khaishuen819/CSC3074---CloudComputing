import unittest

from app import create_app


class HealthCheckTest(unittest.TestCase):
    def test_load_balancer_probe(self):
        client = create_app().test_client()
        response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_data(as_text=True), "OK")


if __name__ == "__main__":
    unittest.main()
