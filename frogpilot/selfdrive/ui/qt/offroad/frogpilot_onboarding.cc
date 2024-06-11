#include "frogpilot/selfdrive/ui/qt/offroad/frogpilot_onboarding.h"

#include <QLabel>
#include <QPushButton>
#include <QVBoxLayout>

#include "selfdrive/ui/qt/widgets/scrollview.h"

#include "frogpilot/selfdrive/ui/frogpilot_ui.h"

const int BUTTON_MARGIN = 36;

const int TEXT_MARGIN = 100;
const int TITLE_MARGIN = 22;

static void add_text(QVBoxLayout *layout, const QString &text, const QString &style, int spacing) {
  QVBoxLayout *text_layout = new QVBoxLayout();
  text_layout->setSpacing(spacing);
  layout->addLayout(text_layout);

  for (const QString &group : text.split("<br><br>")) {
    QLabel *label = new QLabel(group);
    label->setStyleSheet(style);
    label->setWordWrap(true);
    text_layout->addWidget(label);
  }
}

FrogPilotShareDataPage::FrogPilotShareDataPage(QWidget *parent) : QFrame(parent) {
  QWidget *text = new QWidget(this);
  text->setStyleSheet("background-color: transparent;");
  QVBoxLayout *text_layout = new QVBoxLayout(text);
  text_layout->setContentsMargins(TEXT_MARGIN, TITLE_MARGIN, TEXT_MARGIN, 0);
  text_layout->setSpacing(0);

  add_text(text_layout, tr("Help Improve FrogPilot?"), "font-size: 80px; font-weight: 700; color: white;", 0);
  text_layout->addSpacing(20);
  add_text(text_layout, tr("Drives shared by other owners helped tune FrogPilot. Sharing yours helps:<br><br>"
                           "• Make your car, and others like it, drive more smoothly in future updates<br>"
                           "• Find and fix problems, even ones nobody reports<br>"
                           "• Get more features turned on for your model of car after real drives show they work<br><br>"
                           "To protect your privacy, FrogPilot removes data it does not need and all the personal details it can.<br><br>"
                           "If you say no, none of this is shared and FrogPilot works the same, but your drives will not help future updates improve how your "
                           "car drives. You can change your answer anytime in Settings."),
           "font-size: 38px; font-weight: 500; color: white;", 14);
  text_layout->addSpacing(28);
  add_text(text_layout, tr("If you say yes, your device sends FrogPilot's developer a log of every drive from now on, with your speed, steering, pedals, other "
                           "car data, any openpilot errors, and each warning to pay attention. Your settings, lifetime driving stats, and nearest large city "
                           "are sent too.<br><br>"
                           "Your device first removes video, sound, GPS location, your email, and the part of your VIN that only your car has. On cars where "
                           "this could not be checked, such as MG and Nissan, location or the full VIN could still get through. Speed and steering stay in, so "
                           "someone who knows what city a drive was in could work out the route. Learn more at FrogPilot.com/privacy.<br><br>"
                           "FrogPilot does not sell your data. The services used to build and run FrogPilot can handle parts of it. Logs are stored under your "
                           "device's ID and deleted within 9 days of being sent, or later if the developer still needs them. Logs are only sent while your car "
                           "is off, about 400 MB per hour of driving, over Ethernet or Wi-Fi, including phone hotspots not marked as metered."),
           "font-size: 32px; font-weight: 400; color: #C8C8C8;", 10);
  text_layout->addStretch();

  QPushButton *accept_button = new QPushButton(tr("Help Improve FrogPilot"));
  QPushButton *decline_button = new QPushButton(tr("No Thanks"));

  QHBoxLayout *button_layout = new QHBoxLayout();
  button_layout->setContentsMargins(BUTTON_MARGIN, 0, BUTTON_MARGIN, BUTTON_MARGIN);
  button_layout->setSpacing(BUTTON_MARGIN);
  button_layout->addWidget(decline_button, 1);
  button_layout->addWidget(accept_button, 1);

  QVBoxLayout *main_layout = new QVBoxLayout(this);
  main_layout->setMargin(0);
  main_layout->setSpacing(0);
  main_layout->addWidget(new ScrollView(text, this), 1);
  main_layout->addLayout(button_layout);

  setStyleSheet(R"(
    FrogPilotShareDataPage {
      background-color: black;
    }
    QPushButton {
      height: 120px;
      font-size: 55px;
      font-weight: 400;
      border-radius: 10px;
      color: white;
      background-color: #333333;
    }
    QPushButton:pressed {
      background-color: #444444;
    }
  )");

  QObject::connect(accept_button, &QPushButton::clicked, [this]() {
    answer(true);
  });
  QObject::connect(decline_button, &QPushButton::clicked, [this]() {
    answer(false);
  });
}

void FrogPilotShareDataPage::answer(bool share) {
  params.putBool("ShareFrogPilotData", share);

  request_toggles_update();

  emit answered();
}
