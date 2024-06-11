#pragma once

#include <QCoreApplication>
#include <QTranslator>

// The runner's test translation replaces every text, and these cases tell theirs apart by the English in the code
class EnglishTranslator : public QTranslator {
public:
  EnglishTranslator() {
    QCoreApplication::installTranslator(this);
  }

  bool isEmpty() const override {
    return false;
  }

  QString translate(const char *context, const char *source_text, const char *disambiguation = nullptr, int n = -1) const override {
    return source_text;
  }
};

// English with the thousands and decimal marks swapped, as in German
class SwappedMarksTranslator : public EnglishTranslator {
public:
  QString translate(const char *context, const char *source_text, const char *disambiguation = nullptr, int n = -1) const override {
    if (strcmp(source_text, ",") == 0) {
      return ".";
    } else if (strcmp(source_text, ".") == 0) {
      return ",";
    } else {
      return source_text;
    }
  }
};
