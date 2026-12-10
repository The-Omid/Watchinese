import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arrowwatch import cloud  # noqa: E402


class QueryTests(unittest.TestCase):
    def test_body_matches_the_app_envelope_without_a_mac(self):
        query = cloud.DfuQuery(dfu_version="NJ-F3W-2.0.2",
                               product_hex="463357", lcd=1,
                               tool_version="1.2")
        body = json.loads(cloud.build_dfu_body(query))
        self.assertEqual(body["cmdID"], 5305)
        self.assertEqual(body["mac"], "")
        self.assertEqual(body["deviceType"], 100)
        self.assertEqual(body["osType"], 1)
        self.assertEqual(body["data"]["dfuVersion"], "NJ-F3W-2.0.2")
        self.assertEqual(body["data"]["hardwareInfo"],
                         "hardwareInfo=463357&lcd=1&toolVersion=1.2")

    def test_hardware_info_can_be_omitted(self):
        query = cloud.DfuQuery(dfu_version="X", include_hardware_info=False)
        body = json.loads(cloud.build_dfu_body(query))
        self.assertNotIn("hardwareInfo", body["data"])

    def test_query_from_identity_hexes_the_product(self):
        query = cloud.query_from_identity("NJ-F3W-2.0.2", b"F3W")
        self.assertEqual(query.product_hex, "463357")
        self.assertEqual(query.dfu_version, "NJ-F3W-2.0.2")


class ParseTests(unittest.TestCase):
    def test_update_flag_zero_means_update(self):
        result = cloud.parse_dfu_response({
            "success": True, "code": "9914",
            "data": {"updateFlag": 0, "url": "http://example/fw.bin",
                     "appVersion": "2.0.3", "configDial": "dial"}})
        self.assertTrue(result.update_available)
        self.assertEqual(result.update_flag, 0)
        self.assertEqual(result.url, "http://example/fw.bin")
        self.assertEqual(result.app_version, "2.0.3")

    def test_negative_update_flag_means_no_update(self):
        result = cloud.parse_dfu_response(
            {"success": True, "data": {"updateFlag": -1}})
        self.assertFalse(result.update_available)
        self.assertEqual(result.update_flag, -1)

    def test_missing_flag_is_not_an_update(self):
        result = cloud.parse_dfu_response({"success": True, "data": {}})
        self.assertIsNone(result.update_flag)
        self.assertFalse(result.update_available)

    def test_failed_envelope_is_not_an_update(self):
        result = cloud.parse_dfu_response(
            {"success": False, "data": {"updateFlag": 1}})
        self.assertFalse(result.update_available)

    def test_bare_data_object_is_accepted(self):
        result = cloud.parse_dfu_response(
            b'{"updateFlag":1,"url":"http://x"}')
        self.assertTrue(result.update_available)

    def test_non_json_is_an_error(self):
        with self.assertRaises(cloud.VendorLookupError):
            cloud.parse_dfu_response("not json")

    def test_quoted_flag_is_parsed(self):
        result = cloud.parse_dfu_response(
            {"success": True, "data": {"updateFlag": "2"}})
        self.assertEqual(result.update_flag, 2)
        self.assertTrue(result.update_available)


class NetworkTests(unittest.TestCase):
    def test_opt_in_is_required(self):
        query = cloud.DfuQuery(dfu_version="X")
        with self.assertRaises(cloud.NetworkOptInRequired):
            cloud.fetch_dfu_check(query)

    def test_fetch_posts_to_the_vendor_api(self):
        calls = []

        class Response:
            def read(self):
                return b'{"success":true,"data":{"updateFlag":1}}'
            def __enter__(self):
                return self
            def __exit__(self, *exc):
                return False

        def opener(request, timeout=0):
            calls.append((request.full_url, request.data, timeout))
            return Response()

        result = cloud.fetch_dfu_check(
            cloud.DfuQuery(dfu_version="NJ-F3W-2.0.2"),
            allow_network=True, timeout=7, opener=opener)
        self.assertTrue(result.update_available)
        self.assertEqual(calls[0][0], "http://api.microwear.com/api/")
        self.assertEqual(calls[0][2], 7)
        body = json.loads(calls[0][1])
        self.assertEqual(body["cmdID"], 5305)


if __name__ == "__main__":
    unittest.main()