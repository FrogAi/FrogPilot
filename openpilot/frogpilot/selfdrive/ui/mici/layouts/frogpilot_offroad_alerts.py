from openpilot.selfdrive.ui.mici.layouts.offroad_alerts import MiciOffroadAlerts
from openpilot.selfdrive.ui.mici.widgets.dialog import BigConfirmationDialog
from openpilot.system.ui.lib.application import gui_app

from openpilot.frogpilot.common import frogpilot_utilities
from openpilot.frogpilot.selfdrive.ui.mici.layouts.frogpilot_uninstall import FrogPilotKeepSettingsPage


class FrogPilotMiciOffroadAlerts(MiciOffroadAlerts):
  def __init__(self):
    super().__init__()

    self._pedal_missing_item = next(item for item in self.alert_items if item.alert_data.key == "Offroad_PedalMissing")
    self._pedal_missing_item.set_click_callback(self._confirm_forget_pedal)

  def _confirm_forget_pedal(self):
    icon = gui_app.texture("icons_mici/setup/driver_monitoring/dm_check.png", 64, 64)
    gui_app.push_widget(BigConfirmationDialog("slide to use\nwithout pedal", icon, self._forget_pedal))

  def _confirm_uninstall(self):
    icon = gui_app.texture("icons_mici/settings/device/uninstall.png", 64, 64)
    gui_app.push_widget(BigConfirmationDialog("slide to\nuninstall", icon, lambda: gui_app.push_widget(FrogPilotKeepSettingsPage())))

  def _forget_pedal(self):
    frogpilot_utilities.forget_pedal(self.params)

    self._pedal_missing_item.alert_data.visible = False
    self._pedal_missing_item.update_alert_data(self._pedal_missing_item.alert_data)
