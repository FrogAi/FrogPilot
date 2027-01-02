from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.widgets import DialogResult
from openpilot.system.ui.widgets.list_view import ButtonAction
from openpilot.system.ui.widgets.option_dialog import MultiOptionDialog


class FrogPilotPickerControl(ButtonAction):
  def __init__(self, params, row):
    super().__init__(tr("SELECT"))

    self._row = row

    self._params = params

    self._pick = self._params.get(row["key"])

    self._button.set_click_callback(self._open_groups)

  def _on_group(self, groups, group):
    if group in groups:
      options = groups[group]

      if self._pick in options.values():
        current = self.value
      else:
        current = ""

      self._open_list(current, lambda name: self._save(options[name]), list(options), self._row["options_title"])
    elif self._pick is not None:
      self._save(None)

  def _open_groups(self):
    groups = self._row["options"]()

    self._open_list("", lambda group: self._on_group(groups, group), [tr(self._row["no_pick"]), *groups], self._row["group_title"])

  def _open_list(self, current, on_select, options, title):
    def on_close(result):
      # Check enabled again in case openpilot engaged while the list was open
      if result == DialogResult.CONFIRM and self.enabled:
        on_select(dialog.selection)

    dialog = MultiOptionDialog(tr(title), options, current, callback=on_close)

    gui_app.push_widget(dialog)

  def _save(self, pick):
    self._pick = pick

    if pick is None:
      self._params.remove(self._row["key"])
    else:
      self._params.put(self._row["key"], pick, block=True)
      self._params.remove(self._row["notice"])

    self._params.put_bool("OnroadCycleRequested", True, block=True)

  @property
  def value(self):
    if self._pick is None:
      return tr(self._row["no_pick"])

    return self._pick["name"]
