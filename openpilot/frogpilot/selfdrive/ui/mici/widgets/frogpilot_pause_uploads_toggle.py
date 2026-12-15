from openpilot.common.params import Params
from openpilot.selfdrive.ui.mici.widgets.button import BigMultiToggle
from openpilot.system.ui.lib.multilang import tr

from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_menu


class FrogPilotPauseUploadsToggle(BigMultiToggle):
  def __init__(self):
    description = tr(
      '"On" sends no drives to comma connect or FrogPilot.\n' +
      '"Only While Driving" sends drives on Wi-Fi after you turn the car off.\n' +
      "Your choice stays until you change it, even after a restart.\n" +
      "Your drives are saved on your device until it needs the space.\n" +
      'After you pick "Off", saved drives are sent to comma connect.\n' +
      'With "On", your only video of an accident is on your device.\n' +
      'With "On", it is harder for comma or FrogPilot to help you.\n' +
      "Software crash reports and files comma connect asks for are always sent.\n" +
      '"On" keeps your location out of new software logs, which are still sent.\n' +
      "comma can get your location during a drive.\n" +
      "Navigation sends your location too, if you use it.\n" +
      '"Pause Drive Recording" stops saving drives and software logs.\n' +
      '"Help Improve FrogPilot" still sends stats, settings, and nearest large city.'
    )

    super().__init__(tr(frogpilot_menu.PAUSE_UPLOADS_TITLE), [tr("Off"), tr("On"), tr(frogpilot_menu.ONLY_WHILE_DRIVING_TITLE)],
                     description=description, select_callback=self._on_choice_selected)

    self._params = Params()

  def _on_choice_selected(self, choice):
    self._params.put_bool("DisableOnroadUploads", choice == self._options[2], block=True)
    self._params.put_bool("NoUploads", choice != self._options[0], block=True)

  def _title_width_hint(self):
    return super()._title_width_hint() - self._txt_enabled_toggle.width + self.LABEL_HORIZONTAL_PADDING

  def show_event(self):
    super().show_event()

    if not self._params.get_bool("NoUploads"):
      self.set_value(self._options[0])
    elif self._params.get_bool("DisableOnroadUploads"):
      self.set_value(self._options[2])
    else:
      self.set_value(self._options[1])
