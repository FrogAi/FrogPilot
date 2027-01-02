import json
import os

os.environ["RAYLIB_BACKEND"] = "headless"

from fontTools.ttLib import TTFont
from pathlib import Path

from openpilot.common.basedir import BASEDIR
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.translations.potools import extract_strings, parse_po
from openpilot.system.ui.lib.application import FONT_DIR, NOTO_FONTS
from openpilot.system.ui.lib.multilang import LANGUAGES_FILE, PLURAL_SELECTORS, TRANSLATIONS_DIR

from openpilot.frogpilot.common import frogpilot_paths

CATALOG_DIR = Path(str(TRANSLATIONS_DIR))

LANGUAGES = json.loads(LANGUAGES_FILE.read_text(encoding="utf-8")).values()


class TestTranslations(OpenpilotTestCase):
  def test_every_text_translated(self):
    _, template = parse_po(CATALOG_DIR / "app.pot")

    for language in set(LANGUAGES) - {"en"}:
      _, entries = parse_po(CATALOG_DIR / f"app_{language}.po")

      translated = {entry.msgid for entry in entries if entry.msgstr or (entry.msgstr_plural and all(entry.msgstr_plural.values()))}
      assert translated == {entry.msgid for entry in template}, language

  def test_font_characters(self):
    for language in LANGUAGES:
      _, entries = parse_po(CATALOG_DIR / f"app_{language}.po")

      text = "".join([entry.msgstr + "".join(entry.msgstr_plural.values()) for entry in entries])

      characters = TTFont(str(FONT_DIR / NOTO_FONTS.get(language, "Inter-Regular.ttf"))).getBestCmap()
      assert characters and set(map(ord, text)) <= {ord("\n"), *characters}, language

  def test_frogpilot_text_listed(self):
    _, template = parse_po(CATALOG_DIR / "app.pot")

    files = [str(path) for path in Path(frogpilot_paths.FROGPILOT_DIR).rglob("*.py")]
    assert {entry.msgid for entry in extract_strings(files, BASEDIR)} <= {entry.msgid for entry in template}

  def test_plural_rules(self):
    assert set(LANGUAGES) <= PLURAL_SELECTORS.keys()
