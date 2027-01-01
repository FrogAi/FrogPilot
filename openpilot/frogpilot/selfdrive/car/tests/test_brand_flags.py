from enum import IntFlag, unique

from opendbc.car.interfaces import get_interface_attr
from openpilot.common.test import OpenpilotTestCase


class TestBrandFlags(OpenpilotTestCase):
  def test_unique(self):
    for brand, attributes in get_interface_attr("__dict__").items():
      for attribute in attributes.values():
        if isinstance(attribute, type) and attribute.__module__ == f"opendbc.car.{brand}.values" and issubclass(attribute, IntFlag):
          unique(attribute)
