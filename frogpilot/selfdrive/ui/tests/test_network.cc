#include "catch2/catch.hpp"

#include <functional>

#include <QApplication>

#include "selfdrive/ui/qt/network/networking.h"

const int NM_DEVICE_STATE_DEACTIVATING = 110;

const QString NM_DEVICE_PATH = NM_DBUS_PATH + "/Devices/1";

// Answers for NetworkManager, with `objects` holding what each path says by the property's or the method's name
struct NetworkManager : public QDBusVirtualObject {
  NetworkManager() {
    objects[NM_DBUS_PATH]["GetDevices"] = QVariant::fromValue(QList<QDBusObjectPath>{QDBusObjectPath(NM_DEVICE_PATH)});
    objects[NM_DEVICE_PATH]["ActiveAccessPoint"] = QVariant::fromValue(QDBusObjectPath("/"));
    objects[NM_DEVICE_PATH]["DeviceType"] = NM_DEVICE_TYPE_WIFI;

    REQUIRE(QDBusConnection::systemBus().registerVirtualObject(NM_DBUS_PATH, this, QDBusConnection::SubPath));
    REQUIRE(QDBusConnection::systemBus().registerService(NM_DBUS_SERVICE));
  }

  ~NetworkManager() {
    QDBusConnection::systemBus().unregisterService(NM_DBUS_SERVICE);
    QDBusConnection::systemBus().unregisterObject(NM_DBUS_PATH);
  }

  void activate(const QString &ssid) {
    QDBusObjectPath path(NM_DBUS_PATH + "/ActiveConnection/1");
    objects[path.path()] = {{"Connection", QVariant::fromValue(QDBusObjectPath("/" + ssid))}, {"Type", "802-11-wireless"}};
    objects[NM_DBUS_PATH]["ActiveConnections"] = QVariant::fromValue(QList<QDBusObjectPath>{path});
  }

  bool handleMessage(const QDBusMessage &message, const QDBusConnection &connection) override {
    QVariantMap answers = objects.value(message.path());

    if (message.member() == "GetAll") {
      return connection.send(message.createReply(answers));
    }

    if (message.member() == "Get") {
      QVariant property = answers.value(message.arguments().at(1).toString());
      return property.isValid() && connection.send(message.createReply(QVariant::fromValue(QDBusVariant(property))));
    }

    QVariant answer = answers.value(message.member());
    return answer.isValid() && connection.send(message.createReply(answer));
  }

  QString introspect(const QString &path) const override {
    return "";
  }

  // The strongest signal is 100
  void scan(const QMap<QString, uint> &strengths) {
    QList<QDBusObjectPath> access_points;
    for (const QString &ssid : strengths.keys()) {
      QDBusObjectPath path(NM_DBUS_PATH + "/AccessPoint/" + ssid);
      objects[path.path()] = {{"Ssid", ssid.toUtf8()}, {"Strength", strengths[ssid]}};
      access_points << path;
    }

    objects[NM_DEVICE_PATH]["GetAllAccessPoints"] = QVariant::fromValue(access_points);
  }

  QMap<QString, QVariantMap> objects;
};

// Nothing answers for these networks, so each try to delete one logs an error
struct Wifi {
  static void count_deletes(QtMsgType type, const QMessageLogContext &context, const QString &message) {
    if (message.startsWith("DBus call error:")) {
      deletes++;
    }
  }

  Wifi() {
    deletes = 0;

    for (const QString &ssid : {"Home", "Phone"}) {
      manager.knownConnections[QDBusObjectPath("/" + ssid)] = ssid;
    }

    QObject::connect(&manager, &WifiManager::wrongPassword, [this](const QString &ssid) {
      refused << ssid;
    });
  }

  void change_state(uint previous_state, uint new_state, uint reason = 0) {
    QtMessageHandler handler = qInstallMessageHandler(count_deletes);
    QMetaObject::invokeMethod(&manager, "stateChange", Q_ARG(uint, new_state), Q_ARG(uint, previous_state), Q_ARG(uint, reason));
    qInstallMessageHandler(handler);
  }

  void refresh() {
    QEventLoop loop;
    QObject::connect(&manager, &WifiManager::refreshSignal, &loop, &QEventLoop::quit);

    manager.start();
    loop.exec();
  }

  void refuse() {
    change_state(NM_DEVICE_STATE_CONFIG, NM_DEVICE_STATE_NEED_AUTH, NM_DEVICE_STATE_REASON_SUPPLICANT_DISCONNECT);
    change_state(NM_DEVICE_STATE_NEED_AUTH, NM_DEVICE_STATE_FAILED, NM_DEVICE_STATE_REASON_NO_SECRETS);
    change_state(NM_DEVICE_STATE_FAILED, NM_DEVICE_STATE_DISCONNECTED);
  }

  // The password is too short for NetworkManager to save, so the network isn't added to the computer this runs on
  void type_password(const QString &ssid) {
    manager.connect({ssid.toUtf8(), 0, ConnectedType::DISCONNECTED, SecurityType::WPA}, false, "short");
    manager.activateWifiConnection(ssid);
  }

  static inline int deletes = 0;

  QStringList refused;

  WifiManager manager{nullptr};
};

// A text box holds up the call that opens it, so a timer uses it and closes it
void use_text_box(const std::function<void()> &open, const std::function<void(InputDialog *)> &use) {
  QTimer::singleShot(0, [&]() {
    for (QWidget *widget : QApplication::topLevelWidgets()) {
      InputDialog *text_box = qobject_cast<InputDialog *>(widget);

      if (text_box != nullptr && text_box->isVisible()) {
        use(text_box);
        text_box->reject();
      }
    }
  });

  open();
  QApplication::processEvents();
}

TEST_CASE("AdvancedNetworking: hotspot password length") {
  WifiManager wifi(nullptr);
  AdvancedNetworking page(nullptr, &wifi);

  QString password;
  std::function<void(InputDialog *)> type_too_much = [&](InputDialog *text_box) {
    for (int i = 0; i < 70; i++) {
      emit text_box->findChild<Keyboard *>()->emitKey("a");
    }

    password = text_box->text();
  };

  std::function<void()> edit_password = [&]() {
    emit page.findChild<ButtonControl *>()->clicked();
  };

  use_text_box(edit_password, type_too_much);

  REQUIRE(password.size() == 63);
}

TEST_CASE("AdvancedNetworking: metered Wi-Fi") {
  WifiManager wifi(nullptr);
  AdvancedNetworking page(nullptr, &wifi);
  MultiButtonControl *metered = page.findChild<MultiButtonControl *>();
  QButtonGroup *choices = metered->findChild<QButtonGroup *>();

  wifi.ipv4_address = "192.168.1.2";
  page.refresh();
  bool connected = choices->button(1)->isEnabled();

  metered->setCheckedButton(1);
  wifi.ipv4_address = "";
  page.refresh();

  REQUIRE(connected);
  REQUIRE_FALSE(choices->button(1)->isEnabled());
  REQUIRE(choices->checkedId() == 0);
}

TEST_CASE("Networking: wrong password") {
  Networking page(nullptr, false);
  page.wifi->seenNetworks["Home"] = {"Home", 0, ConnectedType::DISCONNECTED, SecurityType::WPA};

  int asked = 0;
  std::function<void(InputDialog *)> count = [&](InputDialog *text_box) {
    asked++;
  };
  std::function<void()> refuse = [&]() {
    emit page.wifi->wrongPassword("Home");
  };

  use_text_box(refuse, count);
  int asked_while_hidden = asked;
  page.show();
  use_text_box(refuse, count);

  REQUIRE(asked_while_hidden == 0);
  REQUIRE(asked == 1);
}

TEST_CASE("WifiManager: forget one network and connect to another") {
  Wifi wifi;
  wifi.manager.activateWifiConnection("Phone");

  wifi.change_state(NM_DEVICE_STATE_DEACTIVATING, NM_DEVICE_STATE_DISCONNECTED, NM_DEVICE_STATE_REASON_CONNECTION_REMOVED);
  wifi.refuse();

  REQUIRE(wifi.refused == QStringList{"Phone"});
}

TEST_CASE("WifiManager: joins a network by itself") {
  NetworkManager network_manager;
  network_manager.activate("Home");
  network_manager.scan({{"Home", 100}, {"Phone", 100}});

  Wifi wifi;
  wifi.change_state(NM_DEVICE_STATE_DISCONNECTED, NM_DEVICE_STATE_PREPARE);
  wifi.refresh();
  ConnectedType joining = wifi.manager.seenNetworks["Home"].connected;

  wifi.change_state(NM_DEVICE_STATE_CONFIG, NM_DEVICE_STATE_ACTIVATED);
  wifi.refresh();

  REQUIRE(joining == ConnectedType::CONNECTING);
  REQUIRE(wifi.manager.seenNetworks["Home"].connected == ConnectedType::CONNECTED);
  REQUIRE(wifi.manager.seenNetworks["Phone"].connected == ConnectedType::DISCONNECTED);
}

TEST_CASE("WifiManager: joins the tapped network") {
  NetworkManager network_manager;
  network_manager.activate("Home");

  Wifi wifi;
  wifi.manager.activateWifiConnection("Phone");
  wifi.change_state(NM_DEVICE_STATE_DISCONNECTED, NM_DEVICE_STATE_PREPARE);
  wifi.refuse();

  REQUIRE(wifi.refused == QStringList{"Phone"});
}

TEST_CASE("WifiManager: network goes away") {
  Wifi wifi;

  wifi.manager.activateWifiConnection("Home");
  wifi.change_state(NM_DEVICE_STATE_NEED_AUTH, NM_DEVICE_STATE_FAILED, NM_DEVICE_STATE_REASON_NO_SECRETS);
  int saved_deletes = wifi.deletes;

  wifi.type_password("Phone");
  wifi.change_state(NM_DEVICE_STATE_NEED_AUTH, NM_DEVICE_STATE_FAILED, NM_DEVICE_STATE_REASON_NO_SECRETS);

  REQUIRE(saved_deletes == 0);
  REQUIRE(wifi.deletes == 1);
  REQUIRE(wifi.refused == QStringList{"Home", "Phone"});
}

TEST_CASE("WifiManager: new network connected before") {
  Wifi wifi;
  wifi.type_password("Phone");
  wifi.change_state(NM_DEVICE_STATE_CONFIG, NM_DEVICE_STATE_ACTIVATED);

  wifi.manager.activateWifiConnection("Phone");
  wifi.refuse();

  REQUIRE(wifi.deletes == 0);
  REQUIRE(wifi.refused == QStringList{"Phone"});
}

TEST_CASE("WifiManager: no active connection") {
  NetworkManager network_manager;
  network_manager.scan({{"Cafe", 100}});

  Wifi wifi;
  wifi.refresh();

  REQUIRE(wifi.manager.seenNetworks["Cafe"].connected == ConnectedType::DISCONNECTED);
}

TEST_CASE("WifiManager: refusal after the tap failed") {
  Wifi wifi;
  wifi.manager.activateWifiConnection("Home");
  wifi.change_state(NM_DEVICE_STATE_FAILED, NM_DEVICE_STATE_DISCONNECTED);

  wifi.refuse();

  REQUIRE(wifi.refused.isEmpty());
}

TEST_CASE("WifiManager: saved networks first") {
  NetworkManager network_manager;
  network_manager.scan({{"Cafe", 100}, {"Home", 20}});

  Wifi wifi;
  wifi.refresh();

  REQUIRE(compare_by_strength(wifi.manager.seenNetworks["Home"], wifi.manager.seenNetworks["Cafe"]));
}

TEST_CASE("WifiManager: switch networks") {
  Wifi wifi;
  wifi.manager.activateWifiConnection("Phone");

  wifi.change_state(NM_DEVICE_STATE_DEACTIVATING, NM_DEVICE_STATE_DISCONNECTED, NM_DEVICE_STATE_REASON_NEW_ACTIVATION);
  wifi.change_state(NM_DEVICE_STATE_DISCONNECTED, NM_DEVICE_STATE_NEED_AUTH, NM_DEVICE_STATE_REASON_SUPPLICANT_DISCONNECT);
  QStringList late_refusal = wifi.refused;
  wifi.refuse();

  REQUIRE(late_refusal.isEmpty());
  REQUIRE(wifi.refused == QStringList{"Phone"});
}
