from opendbc.car.fingerprints import _FINGERPRINTS, FALLBACK_FINGERPRINTS
from opendbc.car.gm.values import CAR
from opendbc.car.interfaces import get_interface_attr
from opendbc.car.values import PLATFORMS
from openpilot.common.test import OpenpilotTestCase


class TestRecognition(OpenpilotTestCase):
  def test_listed_cars(self):
    known = {*_FINGERPRINTS, *FALLBACK_FINGERPRINTS, *get_interface_attr("FW_VERSIONS", combine_brands=True, ignore_none=True)}
    listed = {platform for platform in PLATFORMS.values() if platform.config.car_docs}

    assert listed - known == {CAR.CHEVROLET_TRAILBLAZER}  # recognized as a Silverado
