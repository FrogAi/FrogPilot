import time

from openpilot.common.time_helpers import system_time_valid
from openpilot.system.ui.lib.multilang import tr, tr_noop

MONTHS = [tr_noop("January"), tr_noop("February"), tr_noop("March"), tr_noop("April"), tr_noop("May"), tr_noop("June"), tr_noop("July"), tr_noop("August"),
          tr_noop("September"), tr_noop("October"), tr_noop("November"), tr_noop("December")]

WEEKDAYS = [tr_noop("Monday"), tr_noop("Tuesday"), tr_noop("Wednesday"), tr_noop("Thursday"), tr_noop("Friday"), tr_noop("Saturday"), tr_noop("Sunday")]


def get_date_text():
  if time.tzname[0] == "UTC" or not system_time_valid():
    return ""

  today = time.localtime()

  return tr("{weekday}, {month} {day}").format(day=today.tm_mday, month=tr(MONTHS[today.tm_mon - 1]), weekday=tr(WEEKDAYS[today.tm_wday]))
