import raylib_nb as rl

from openpilot.selfdrive.ui.ui_state import device, ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.button import Button
from openpilot.system.ui.widgets.label import UnifiedLabel
from openpilot.system.ui.widgets.scroller_tici import Scroller

from openpilot.frogpilot.common import frogpilot_variables

BUTTON_HEIGHT = 120
BUTTON_MARGIN = 36

PART_SPACING = 28
REASON_SPACING = 24

TEXT_MARGIN = 100
TITLE_MARGIN = 22

SHARE_DATA_ACCEPT = tr_noop("Help Improve FrogPilot")
SHARE_DATA_CLOSE = tr_noop("Close")
SHARE_DATA_DECLINE = tr_noop("No Thanks")
SHARE_DATA_DETAILS = tr_noop(
  'When "Help Improve FrogPilot" is on, ' +
  "your device sends FrogPilot's developer a log of every drive, with your speed, steering, pedals, other car data, any " +
  "openpilot errors, and each warning to pay attention. Your settings, lifetime driving stats, and nearest large city are sent too.<br><br>" +
  "Your device first removes video, sound, GPS location, your email, and the part of your VIN that only your car has. " +
  "On cars where this could not be checked, such as MG and Nissan, location or the full VIN could still get through. " +
  "Speed and steering stay in, so someone who knows what city a drive was in could work out the route. Learn more at FrogPilot.com/privacy.<br><br>" +
  "FrogPilot does not sell your data. The services used to build and run FrogPilot can handle parts of it. " +
  "Logs are stored under your device's ID and deleted within 9 days of being sent, or later if the developer still needs them. " +
  "Logs are only sent while your car is off, about 400 MB per hour of driving, over Ethernet or Wi-Fi, including phone hotspots not marked as metered."
)
SHARE_DATA_NOTICE = tr_noop(
  '"FrogPilot-Testing" gets new features first, and drives from the people who use it show whether they work. ' +
  'That is why "Help Improve FrogPilot" is always on here, even if you said no before. ' +
  'If you do not want to share your drives, do not use "FrogPilot-Testing".<br><br>' +
  "You can object to this data sharing at any time. FrogPilot.com/privacy says how."
)
SHARE_DATA_NOTICE_TITLE = tr_noop("FrogPilot-Testing Shares Your Drives")
SHARE_DATA_QUESTION = tr_noop("Help Improve FrogPilot?")
SHARE_DATA_REASONS = tr_noop(
  "Drives shared by other owners helped tune FrogPilot. Sharing yours helps:<br><br>" +
  "• Make your car, and others like it, drive more smoothly in future updates<br>" +
  "• Find and fix problems, even ones nobody reports<br>" +
  "• Get more features turned on for your model of car after real drives show they work<br><br>" +
  "To protect your privacy, FrogPilot removes data it does not need and all the personal details it can."
)
SHARE_DATA_REFUSAL = tr_noop(
  "If you say no, none of this is shared and FrogPilot works the same, but your drives will not help future updates improve how your car drives. " +
  "You can change your answer anytime in Settings."
)


class FrogPilotShareDataPage(Widget):
  def __init__(self):
    super().__init__()

    title_text, *reason_texts = get_share_data_page_texts()

    details = new_labels([SHARE_DATA_DETAILS], 10, 32, FontWeight.NORMAL, rl.Color(200, 200, 200, 255))
    reasons = new_labels(reason_texts, REASON_SPACING, 38, FontWeight.MEDIUM, rl.WHITE)
    title = new_labels([title_text], 20, 80, FontWeight.BOLD, rl.WHITE)

    reasons[-1].rect.height += PART_SPACING - REASON_SPACING

    if frogpilot_variables.is_sharing_always_on(ui_state.params):
      self._buttons = [Button(tr(SHARE_DATA_CLOSE), click_callback=self._on_close)]
    else:
      self._buttons = [Button(tr(SHARE_DATA_DECLINE), click_callback=lambda: self._answer(False)),
                       Button(tr(SHARE_DATA_ACCEPT), click_callback=lambda: self._answer(True))]

    self._scroller = self._child(Scroller(title + reasons + details, spacing=0))

  def _answer(self, share):
    save_share_data_answer(share)

    gui_app.pop_widget()

  def _on_close(self):
    save_share_data_notice()

    gui_app.pop_widget()

  def _render(self, rect):
    button_width = (rect.width - BUTTON_MARGIN) / len(self._buttons) - BUTTON_MARGIN
    button_y = rect.y + rect.height - BUTTON_HEIGHT - BUTTON_MARGIN
    text_y = rect.y + TITLE_MARGIN

    self._scroller.render(rl.Rectangle(rect.x + TEXT_MARGIN, text_y, rect.width - 2 * TEXT_MARGIN, button_y - text_y))

    for i, button in enumerate(self._buttons):
      button.render(rl.Rectangle(rect.x + BUTTON_MARGIN + i * (button_width + BUTTON_MARGIN), button_y, button_width, BUTTON_HEIGHT))

  def hide_event(self):
    super().hide_event()
    device.set_override_interactive_timeout(None)

  def show_event(self):
    super().show_event()
    device.set_override_interactive_timeout(5 * 60)


def get_share_data_page_texts():
  if frogpilot_variables.is_sharing_always_on(ui_state.params):
    return SHARE_DATA_NOTICE_TITLE, SHARE_DATA_NOTICE, SHARE_DATA_REASONS
  else:
    return SHARE_DATA_QUESTION, SHARE_DATA_REASONS, SHARE_DATA_REFUSAL


def is_share_data_page_due():
  if frogpilot_variables.is_sharing_always_on(ui_state.params):
    return not frogpilot_variables.get_share_data(ui_state.params)
  else:
    return ui_state.params.get("ShareFrogPilotData") is None


def new_labels(texts, spacing, font_size, font_weight, color):
  labels = []
  for text in texts:
    for group in tr(text).split("<br><br>"):
      label = UnifiedLabel(group.replace("<br>", "\n"), font_size, font_weight, color, max_width=gui_app.width - 2 * TEXT_MARGIN)
      label.rect.height += spacing

      labels.append(label)

  return labels


def save_share_data_answer(share):
  ui_state.params.put_bool("ShareFrogPilotData", share, block=True)
  ui_state.request_toggles_update()


def save_share_data_notice():
  seen_descriptions = ui_state.params.get("SeenDescriptions", return_default=True)

  ui_state.params.put("SeenDescriptions", [*seen_descriptions, frogpilot_variables.SHARE_DATA_NOTICE_NAME], block=True)
  ui_state.request_toggles_update()
