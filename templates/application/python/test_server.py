import unittest
from unittest.mock import patch
from server import response


class Routes(unittest.TestCase):
    @patch.dict('os.environ', REVISION='test')
    def test_identity(self):
        self.assertEqual(response('/'), (200, {'service': '__NAME__', 'revision': 'test'}))

    def test_probes(self):
        for path in ('/readyz', '/healthz'):
            self.assertEqual(response(path), (200, {'status': 'ok'}))

    def test_missing(self):
        self.assertEqual(response('/missing')[0], 404)
