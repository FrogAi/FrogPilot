#include "frogpilot/selfdrive/ui/qt/onroad/frogpilot_annotated_camera.h"

QString get_set_speed_label() {
  if (uiState()->frogpilot_toggles["holds_one_speed"].toBool()) {
    return AnnotatedCameraWidget::tr("SET");
  } else {
    return AnnotatedCameraWidget::tr("MAX");
  }
}
