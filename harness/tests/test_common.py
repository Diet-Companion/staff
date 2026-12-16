"""common.py: the fixed reason codes."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import common


class ReasonCodes(unittest.TestCase):
    def test_every_code_a_script_raises_is_listed(self):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py"):
                with open(os.path.join(folder, name), encoding="utf-8") as fh:
                    raised = set(re.findall(r'HarnessError\(\s*"([a-z_]+)"', fh.read()))
                self.assertLessEqual(raised, common.REASONS, name)


if __name__ == "__main__":
    unittest.main()
