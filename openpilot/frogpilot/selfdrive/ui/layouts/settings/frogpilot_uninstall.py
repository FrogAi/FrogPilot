from openpilot.common.params import Params
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.widgets import DialogResult
from openpilot.system.ui.widgets.confirm_dialog import ConfirmDialog

from openpilot.frogpilot.common import frogpilot_paths, frogpilot_settings_copy

KEEP_SETTINGS_ACCEPT = tr_noop("Keep")
KEEP_SETTINGS_DECLINE = tr_noop("Erase")
KEEP_SETTINGS_QUESTION = tr_noop(
  "Keep your FrogPilot settings and stats for the next time you install FrogPilot? " +
  'Choose "Erase" if someone else will use this device.'
)


def show_keep_settings_question():
  gui_app.push_widget(ConfirmDialog(callback=lambda result: uninstall(result == DialogResult.CONFIRM), cancel_text=tr(KEEP_SETTINGS_DECLINE),
                                    confirm_text=tr(KEEP_SETTINGS_ACCEPT), text=tr(KEEP_SETTINGS_QUESTION)))


def uninstall(keep_settings):
  if ui_state.engaged:
    return

  if keep_settings:
    frogpilot_settings_copy.update(ui_state.params, Params(frogpilot_paths.settings_copy_dir()))
  else:
    frogpilot_settings_copy.erase()

  ui_state.params.put_bool("DoUninstall", True, block=True)
