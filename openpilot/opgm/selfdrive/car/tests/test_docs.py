from opendbc.car.docs import get_all_car_docs
from opendbc.car.docs_definitions import SupportType
from opendbc.car.mock.values import CAR as MOCK
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.car.docs import CARS_MD_TEMPLATE, generate_cars_md


class TestCommunityDocs(OpenpilotTestCase):
  def test_community_cars(self):
    all_cars = get_all_car_docs()

    cars_md = generate_cars_md(all_cars, CARS_MD_TEMPLATE)

    for car_docs in all_cars:
      if car_docs.support_type == SupportType.COMMUNITY:
        listed = f"|{car_docs.make}|{car_docs.model} {car_docs.years}|" in cars_md
        assert listed == (car_docs.car_fingerprint != MOCK.MOCK), car_docs.name
