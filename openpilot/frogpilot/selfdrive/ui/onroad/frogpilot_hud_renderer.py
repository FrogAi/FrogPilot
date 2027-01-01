from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.multilang import tr

from openpilot.frogpilot.common import frogpilot_utilities


def get_set_speed_label():
  if ui_state.CP is not None and frogpilot_utilities.holds_one_speed(ui_state.CP):
    return tr("SET")
  else:
    return tr("MAX")
