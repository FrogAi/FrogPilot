from enum import IntFlag, unique

from openpilot.selfdrive.car.interfaces import get_interface_attr


class TestBrandFlags:
  def test_unique(self):
    for brand, attributes in get_interface_attr("__dict__").items():
      for attribute in attributes.values():
        if isinstance(attribute, type) and attribute.__module__ == f"openpilot.selfdrive.car.{brand}.values" and issubclass(attribute, IntFlag):
          unique(attribute)
