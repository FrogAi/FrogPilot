import raylib_nb as rl

from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.widgets.html_render import ElementType, HtmlRenderer
from openpilot.system.ui.widgets.scroller import NavScroller

from openpilot.frogpilot.selfdrive.ui.layouts.settings import frogpilot_error_log

FONT_SIZE = 28  # the size of the comma four's offroad alerts


class FrogPilotErrorLogPage(NavScroller):
  def __init__(self):
    super().__init__(horizontal=False)

    # the scroller only draws the errors on the screen
    for error_text in frogpilot_error_log.get_error_texts():
      text = HtmlRenderer(text=error_text, text_size={ElementType.P: FONT_SIZE})
      text.set_rect(rl.Rectangle(0, 0, gui_app.width, text.get_total_height(gui_app.width)))

      self._scroller.add_widget(text)
