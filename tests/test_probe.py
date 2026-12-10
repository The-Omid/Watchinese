import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch import probe  # noqa: E402


class ServiceTests(unittest.TestCase):
    def test_documented_services_are_known(self):
        for uuid in ("000001ff-3c17-d293-8e48-14fe2e4da212",
                     "0000ae00-0000-1000-8000-00805f9b34fb",
                     "0000180a-0000-1000-8000-00805f9b34fb"):
            with self.subTest(uuid=uuid):
                self.assertFalse(probe.is_unknown_service(uuid))

    def test_unidentified_service_is_interesting(self):
        self.assertTrue(probe.is_unknown_service(
            "cc353442-be58-4ea2-876e-11d8d6976366"))
        self.assertTrue(probe.is_unknown_service(
            "c551c36a-0000-1000-8000-00805f9b34fb"))

    def test_interesting_services_filters_and_matches(self):
        class Service:
            def __init__(self, uuid):
                self.uuid = uuid

        services = [Service("000001ff-x"), Service("cc353442-x"),
                    Service("deadbeef-x")]
        unknown = probe.interesting_services(services)
        self.assertEqual([s.uuid for s in unknown], ["cc353442-x", "deadbeef-x"])
        matched = probe.interesting_services(services, contains="cc353442")
        self.assertEqual([s.uuid for s in matched], ["cc353442-x"])
        all_services = probe.interesting_services(services, include_known=True)
        self.assertEqual(len(all_services), 3)


if __name__ == "__main__":
    unittest.main()