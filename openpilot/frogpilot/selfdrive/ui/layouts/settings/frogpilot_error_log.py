import datetime
import html

from openpilot.selfdrive.ui.layouts.settings import software
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.widgets.html_render import HtmlModal

from openpilot.frogpilot.common import frogpilot_crash_reports

ERROR_LOG_DESCRIPTION = tr_noop(
  "<b>See the last errors openpilot ran into.</b> The newest is at the top. " +
  "When you ask for help with a problem, a photo of the log shows what went wrong. " +
  "Private details such as your location and VIN are removed, but an error can name your car's model."
)
ERROR_LOG_TITLE = tr_noop("Error Log")


def get_error_texts():
  texts = []
  for error in frogpilot_crash_reports.read_error_log():
    last_happened = datetime.datetime.fromtimestamp(error["timestamp"], datetime.UTC)
    title = f"{error['process']}, {software.time_ago(last_happened)}"

    # line breaks fit more on a screen than a paragraph for each line would
    lines = "&#10;".join(html.escape(line) for line in [error["build"], error["message"], *error["calls"]])

    texts.append(f"<b>{html.escape(title)}</b><p>{lines}</p>")

  return texts or [tr("There are no errors to show.")]


def show_error_log():
  gui_app.push_widget(HtmlModal(text="<br>".join(get_error_texts())))
