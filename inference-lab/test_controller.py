"""Check actual timeout/reaping and containment without loading native libraries."""
import subprocess
import unittest
from pathlib import Path

from cpu_baseline import LOCAL, bounded, owned


class ControllerTests(unittest.TestCase):
    def test_timeout_reaps_native_worker(self):
        children = Path('/proc/self/task') / str(__import__('os').getpid()) / 'children'
        before = children.read_text()
        with self.assertRaises(subprocess.TimeoutExpired):
            bounded(LOCAL / 'venvs/baseline-py312/bin/python',
                    dict(action='fixtures', directory=str(LOCAL / 'fixtures')), timeout=0.0001)
        self.assertEqual(children.read_text(), before)

    def test_external_output_is_rejected(self):
        with self.assertRaises(ValueError):
            owned('/tmp/wamf-output-outside-qa.json')


if __name__ == '__main__':
    unittest.main()
