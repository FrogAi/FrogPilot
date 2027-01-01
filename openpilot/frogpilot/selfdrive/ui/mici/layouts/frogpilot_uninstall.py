import raylib_nb as rl

from openpilot.selfdrive.ui.mici.widgets.dialog import BigConfirmationCircleButton
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets.html_render import ElementType, HtmlRenderer
from openpilot.system.ui.widgets.scroller import NavScroller

from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_uninstall
from openpilot.frogpilot.selfdrive.ui.mici.layouts import frogpilot_onboarding


class FrogPilotKeepSettingsPage(NavScroller):
  def __init__(self):
    super().__init__(horizontal=False)

    accept_button = BigConfirmationCircleButton(tr(frogpilot_uninstall.KEEP_SETTINGS_ACCEPT),
                                                gui_app.texture("icons_mici/setup/driver_monitoring/dm_check.png", 64, 64),
                                                lambda: frogpilot_uninstall.uninstall(True), exit_on_confirm=False)
    decline_button = BigConfirmationCircleButton(tr(frogpilot_uninstall.KEEP_SETTINGS_DECLINE),
                                                 gui_app.texture("icons_mici/settings/network/new/trash.png", 54, 64),
                                                 lambda: frogpilot_uninstall.uninstall(False), exit_on_confirm=False, red=True)

    text = HtmlRenderer(text=tr(frogpilot_uninstall.KEEP_SETTINGS_QUESTION), text_size={ElementType.P: 28})
    text.set_rect(rl.Rectangle(0, 0, gui_app.width, text.get_total_height(gui_app.width)))

    self._scroller.add_widgets([text, frogpilot_onboarding.new_button_row(accept_button, decline_button, self._scroller)])
