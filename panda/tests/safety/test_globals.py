#!/usr/bin/env python3
import re
import unittest
from pathlib import Path

from panda import BASEDIR


class TestGlobals(unittest.TestCase):
  # only enter_controls() allows controls, so every engagement resets the heartbeat mismatches
  def test_controls_allowed_writes(self):
    writes = {}
    for f in (Path(BASEDIR) / "board").rglob("safety*.h"):
      n = len(re.findall(r"\bcontrols_allowed\s*[|&^]?=(?!=|\s*false;)", f.read_text()))
      if n:
        writes[f.name] = n
    self.assertEqual(writes, {"safety.h": 1})


if __name__ == "__main__":
  unittest.main()
