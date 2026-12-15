import textwrap

from opendbc.car.body.values import CAR as BODY
from opendbc.car.nissan.values import CAR as NISSAN
from opendbc.car.values import PLATFORMS
from openpilot.system.ui.lib.multilang import tr_noop

from openpilot.frogpilot.common import frogpilot_stats, frogpilot_variables

AUTOMATIC_UPDATES_DESCRIPTION = tr_noop(
  "<b>Download and install new versions of FrogPilot automatically while your car is off.</b> " +
  "Your device downloads them over Wi-Fi. " +
  "A phone's hotspot counts as Wi-Fi and uses your phone's data unless it is marked as metered, which makes your device wait for other Wi-Fi. " +
  "Android phones usually mark their own hotspot as metered. " +
  "You can mark any hotspot as metered or unmetered yourself in your device's network settings. " +
  "After three days without Wi-Fi, your device uses any connection it has, even a SIM card or a metered hotspot. " +
  "It restarts to install them after its screen turns off. " +
  "When this is off, updates wait until you download them on this page."
)
AUTOMATIC_UPDATES_TITLE = tr_noop("Automatically Update FrogPilot")
BRAND_SETTINGS_DESCRIPTION = tr_noop(
  "<b>Extra settings just for your make of car.</b> " +
  'You only see the ones that your car supports, and a higher "Settings Level" may show more of them.'
)
DEVICE_ID_DESCRIPTION = tr_noop(
  "<b>The ID FrogPilot stores your device's data under.</b> Give it when you ask for a copy of your data or ask for it to be deleted. " +
  'It is not the "Dongle ID" on the Device page, ' +
  "which is comma's."
)
DEVICE_ID_TITLE = tr_noop("FrogPilot Device ID")
ONLY_WHILE_DRIVING_TITLE = tr_noop("Only While Driving")
PAUSE_DRIVE_RECORDING_CARDS = tr_noop(
  "With this on, no video, sound, driving logs, or software logs are saved.\n" +
  "The cabin camera and the microphone record nothing either.\n" +
  "It stays on until you turn it off, even after a restart.\n" +
  "After an accident, you have no video of what happened.\n" +
  "It is much harder for comma or FrogPilot to help you.\n" +
  "Earlier drives stay on your device until it needs the space.\n" +
  'Earlier drives are still sent unless "Pause Uploads" is "On".\n' +
  "Software crash reports, stats, and a short startup log are still saved.\n" +
  "The startup log can include your location, and is sent like a drive.\n" +
  "Software crash reports are still sent to FrogPilot.\n" +
  '"Help Improve FrogPilot" still sends stats, settings, and nearest large city.'
)
PAUSE_DRIVE_RECORDING_TITLE = tr_noop("Pause Drive Recording")
PAUSE_UPLOADS_TITLE = tr_noop("Pause Uploads")
SHARE_DATA_ALWAYS_ON = tr_noop(
  'This is always on in "FrogPilot-Testing", because drives from the people who use it show whether new features work. ' +
  "To stop sharing, use a different version of FrogPilot, and turn this off there if it is on."
)
SHARE_DATA_DESCRIPTION = tr_noop(
  "<b>Share your driving data to help make FrogPilot better on your car.</b> Drives shared by other owners helped tune FrogPilot. " +
  "Sharing yours helps make your car, and others like it, drive more smoothly in future updates. " +
  "It also helps find and fix problems, even ones nobody reports. " +
  "And it helps get more features turned on for your model of car after real drives show they work.<br><br>" +
  "When this is on, your device sends FrogPilot's developer a detailed log of every drive. " +
  "Each log has your speed, steering, pedals, buttons, and each warning to pay attention. " +
  "It also has the messages your car's computers send each other, and what openpilot, the driving system FrogPilot is built on, " +
  "saw and decided, with any errors it had. " +
  "What it saw is sent as lanes and cars, never as pictures.<br><br>" +
  "Your device also sends your car's make and model, your FrogPilot settings, and your nearest large city, state, and country. " +
  "It sends your driving stats since you installed FrogPilot too, such as distance, set speeds, and collision alerts.<br><br>" +
  "To protect your privacy, FrogPilot removes data it does not need and all the personal details it can. " +
  "Before a log is sent, your device removes video, sound, GPS location, your email, and the part of your VIN that only your car has. " +
  "The part of your VIN that says what kind of car it is stays in. " +
  "On cars where the removal could not be checked, such as MG and Nissan, GPS location or the full VIN could still get through. " +
  "Speed and steering stay in, so someone who knows what city a drive was in could work out the route.<br><br>" +
  "FrogPilot does not sell your data. The services used to build and run FrogPilot can handle parts of it. They are listed at FrogPilot.com/privacy. " +
  "Logs are stored under your device's ID and deleted within 9 days of being sent. A copy the developer is still working with can stay longer. " +
  "If you linked your device to a FrogPilot.com account, its logs are tied to that account, and your public profile shows a badge while they come in.<br><br>" +
  "Everything is sent while your car is off. Logs also wait for Wi-Fi or Ethernet, because each hour of driving takes about 400 MB. " +
  "A phone's hotspot counts as Wi-Fi and uses your phone's data unless it is marked as metered, which makes your device wait for other Wi-Fi. " +
  "Android phones usually mark their own hotspot as metered. " +
  "You can mark any hotspot as metered or unmetered yourself in your device's network settings. " +
  "Everything except the logs takes almost no data and is sent over any connection, including a SIM card."
)
SHARE_DATA_TITLE = tr_noop("Help Improve FrogPilot")
SHARE_DATA_TURN_OFF = tr_noop(
  "If you turn this off, FrogPilot works the same, but your drives stop helping future updates improve how your car drives. " +
  "Sharing stops right away, and logs of drives made while this is off are never sent. " +
  "FrogPilot's copies of your settings, stats, and city are deleted the next time your device connects to its server. " +
  "Logs already sent are still deleted on the schedule above. " +
  "Logs still waiting to be sent stay on your device until it needs the space, " +
  'and are only sent if you turn this back on or use "FrogPilot-Testing", where it is always on.'
)
SHARE_DATA_UNCHANGED = tr_noop(
  "This switch does not change how your device signs in to FrogPilot's server, FrogPilot's software crash reports, or what your device sends to comma, the " +
  "company that makes it. Learn more at FrogPilot.com/privacy."
)


def get_car_picks():
  # comma gives this Leaf no name. Picked as the other Leaf, its seat belt reads as unbuckled even while buckled
  cars: list[tuple[str, str]] = [("Nissan Leaf 2018-23 (seat belt alert while buckled)", NISSAN.NISSAN_LEAF_IC)]
  for platform in PLATFORMS.values():
    if platform != BODY.COMMA_BODY:
      for name in platform.config.names_before_init + [car_docs.name for car_docs in platform.config.car_docs]:
        cars.append((name.replace("Š", "S"), platform))  # the Asian languages' fonts have no "Š"

  # The first platform with a name keeps it
  picks: dict[str, dict[str, dict]] = {}
  for name, platform in sorted(cars, key=lambda car: car[0].lower()):
    picks.setdefault(name.split()[0], {}).setdefault(name, {"name": name, "platform": platform})

  return picks


def get_device_id_text(params):
  return " ".join(textwrap.wrap(params.get("FrogPilotDongleId") or "", 4))


def get_share_data_texts(params):
  if frogpilot_variables.is_sharing_always_on(params):
    return SHARE_DATA_DESCRIPTION, SHARE_DATA_ALWAYS_ON, SHARE_DATA_UNCHANGED
  else:
    return SHARE_DATA_DESCRIPTION, SHARE_DATA_TURN_OFF, SHARE_DATA_UNCHANGED


STATS_ROWS: list[dict] = []
for heading, keys in frogpilot_stats.STATS_GROUPS.items():
  STATS_ROWS.append({"heading": heading})

  for title, key, names in frogpilot_stats.get_rows(keys):
    STATS_ROWS.append({
      "description": lambda stats, key=key: frogpilot_stats.get_description(key, stats),
      "title": title,
      "value": lambda is_metric, stats, key=key, names=names: frogpilot_stats.get_text(is_metric, key, names, stats),
    })

SECTIONS: list[dict] = [
  {
    "description": tr_noop(
      "<b>Change how openpilot drives.</b> " +
      'You only see settings that your car supports, and a higher "Settings Level" may show more of them.'
    ),
    "icon": "icon_steering.png",
    "pages": [
      {
        "button": tr_noop("GAS / BRAKE"),
        "rows": [
          {
            "description": tr_noop(
              "<b>Small extras for how openpilot controls your speed, such as how far one tap of a cruise button moves your max speed.</b> " +
              'Pick the ones you want in "MANAGE".<br><br>' +
              "This switch turns all of them off at once, and keeps your choices for when you turn it back on."
            ),
            "icon": "icon_quality_of_life.png",
            "key": "QOLLongitudinal",
            "kind": "toggle",
            "rows": [
              {
                "description": tr_noop(
                  "<b>A quick tap of the + or - cruise button moves your max speed to the next multiple of 5, instead of changing it by 1.</b> " +
                  "From 63, + goes to 65 and - goes to 60. " +
                  "Where it is available, holding the button is swapped too. " +
                  "It first moves to the next multiple of 5, then changes your max speed by 1 at a time instead of by 5. " +
                  "If holding still changes it by 5, turn this setting off to pick a speed such as 63. " +
                  "Some cars ignore this setting, and their buttons work as before."
                ),
                "key": "ReverseCruise",
                "kind": "toggle",
                "title": tr_noop("Reverse Cruise Increase"),
              },
            ],
            "title": tr_noop("Quality of Life"),
          },
        ],
      },
    ],
    "title": tr_noop("Driving Controls"),
  },
  {
    "description": tr_noop(
      "<b>Manage your device and your FrogPilot data.</b> " +
      'A higher "Settings Level" may show more settings.'
    ),
    "icon": "icon_system.png",
    "pages": [
      {
        "button": tr_noop("DATA"),
        "rows": [
          {
            "buttons": [
              {
                "button": tr_noop("RESET"),
                "callback": frogpilot_stats.reset,
                "confirm_text": tr_noop("Reset"),
                "question": tr_noop("Reset all FrogPilot stats on this device to zero? This cannot be undone."),
              },
              {
                "button": tr_noop("VIEW"),
                "rows": STATS_ROWS,
              },
            ],
            "description": tr_noop(
              "<b>See how much you've driven with FrogPilot installed, or start counting again from zero.</b> " +
              "Stats can only be reset while the car is off. " +
              'They stay on your device unless "Help Improve FrogPilot" is on or you use FrogPilot.com to move them to another device. ' +
              '"ALL TIME" and "PAST WEEK" on your home screen are kept by comma, and "RESET" does not change them.'
            ),
            "title": tr_noop("FrogPilot Stats"),
          },
        ],
      },
      {
        "button": tr_noop("DEVICE CONTROLS"),
        "rows": [
          {
            "description": tr_noop(
              "<b>Change what your device does with your drives.</b> " +
              'Pick what you want in "MANAGE".<br><br>' +
              'Turning this switch off only locks "MANAGE". ' +
              '"Pause Drive Recording" and "Pause Uploads" keep working the way you set them.'
            ),
            "icon": "icon_device.png",
            "key": "DeviceManagement",
            "kind": "toggle",
            "rows": [
              {
                "description": tr_noop(
                  "<b>Stop your device from recording your drives for as long as this is on.</b> " +
                  "It stays on after a restart, until you turn it off. " +
                  "No video, sound, driving logs, or software logs are saved, " +
                  "even if you turned on recording for the cabin camera or the microphone. " +
                  "openpilot drives the same.<br><br>" +
                  "A drive that was not recorded cannot be brought back. " +
                  "After an accident, there is no video of it on your device or in comma connect. " +
                  "It is also much harder for comma and FrogPilot to help you with a problem, because there is no record of your drive.<br><br>" +
                  "Drives you already recorded stay on your device until it needs the space, and they are still sent as usual. " +
                  'If you do not want them sent, also turn on "Pause Uploads", without "Only While Driving". ' +
                  "Software logs that were already saved are sent either way.<br><br>" +
                  "A change takes effect right away, even during a drive. " +
                  "What was recorded before you turned this on is kept. " +
                  "After you turn it off, your device records your drives again.<br><br>" +
                  "Some things are still saved while this is on. " +
                  "Your device keeps your stats, software crash reports, and a short log each time it starts. " +
                  "It can also keep your car's last known location, which that log includes. " +
                  'The log is sent to comma connect the same way as a drive, so "Pause Uploads" holds it back too. ' +
                  "FrogPilot still gets the crash reports, and also your stats, settings, and nearest large city " +
                  'if "Help Improve FrogPilot" is on.'
                ),
                "key": "NoLogging",
                "kind": "toggle",
                "title": PAUSE_DRIVE_RECORDING_TITLE,
              },
              {
                "description": tr_noop(
                  "<b>Stop your device from sending your drives to comma connect or FrogPilot by itself for as long as this is on.</b> " +
                  "It stays on after a restart, until you turn it off. " +
                  "This covers the video, sound, and driving logs of every drive.<br><br>" +
                  "Your drives are still saved on your device, and the oldest ones are deleted when it needs the space. " +
                  "You cannot watch them in comma connect, so after an accident, your only video of it is on your device. " +
                  "It is also harder for comma and FrogPilot to help you with a problem, because they cannot see your drive.<br><br>" +
                  "After you turn this off, the drives that are still on your device are sent to comma connect. " +
                  "FrogPilot never gets the driving logs of drives you started and finished while this was on.<br><br>" +
                  'With "Only While Driving", uploads only wait until you turn the car off. ' +
                  'Your device then sends everything as usual, and also driving logs for FrogPilot if "Help Improve FrogPilot" is on. ' +
                  "It needs Wi-Fi or Ethernet for that, at home or anywhere else, " +
                  "and a phone's hotspot counts as Wi-Fi unless it is marked as metered.<br><br>" +
                  "Some things are still sent while this is on. " +
                  "comma connect gets your device's software logs, which are notes on how the software runs. " +
                  "Logs saved while this is on leave out your car's location, but earlier ones, " +
                  'and ones saved with "Only While Driving", can include it. ' +
                  '"Pause Drive Recording" stops new drives and software logs from being saved. ' +
                  "comma connect also gets any file it asks your device for, such as video you request there of an earlier drive. " +
                  "It can also get your car's location the same way. " +
                  "FrogPilot gets software crash reports, and also your stats, settings, and nearest large city " +
                  'if "Help Improve FrogPilot" is on.'
                ),
                "key": "NoUploads",
                "kind": "toggle",
                "title": PAUSE_UPLOADS_TITLE,
                "toggles": [
                  {
                    "button": ONLY_WHILE_DRIVING_TITLE,
                    "key": "DisableOnroadUploads",
                  },
                ],
              },
            ],
            "title": tr_noop("Device Settings"),
          },
        ],
      },
    ],
    "title": tr_noop("System Settings"),
  },
  {
    "description": tr_noop(
      "<b>Change how openpilot looks and sounds.</b> " +
      'A higher "Settings Level" may show more settings.'
    ),
    "icon": "icon_display.png",
    "pages": [
      {
        "button": tr_noop("THEME"),
        "rows": [
          {
            "description": tr_noop(
              "<b>Give openpilot a theme with its own look and sounds, " +
              "and an animation that crosses the screen while your turn signal is on.</b><br><br>" +
              "On the driving screen, the lane lines, the path, and the marker on the car ahead change color. " +
              "In the sidebar on the left, the top and bottom buttons get new pictures and the white stripes on the status boxes change color. " +
              "openpilot also makes different sounds when it takes control and when it gives it back.<br><br>" +
              "The buttons still do the same things. " +
              "Where openpilot controls your speed, the path still turns toward green when it speeds up and toward red when it brakes. " +
              "Alerts look the same and are never covered, and every other sound stays the same.<br><br>" +
              "The animation crosses again and again toward the side you are signaling. " +
              "While your turn signal is on, the face icon for driver monitoring is hidden, but driver monitoring keeps working.<br><br>" +
              "If openpilot can read your car's blind spot monitoring, " +
              "a picture replaces the animation when it reports a vehicle on the side you are signaling. " +
              "It stays in the bottom corner where the animation starts, on the opposite side from the vehicle. " +
              "For a vehicle on your left, that is the bottom right. " +
              "Even without this picture, the lane may not be clear."
            ),
            "key": "CustomThemes",
            "kind": "toggle",
            "title": tr_noop("Custom Themes"),
          },
        ],
      },
    ],
    "title": tr_noop("Theme and Appearance"),
  },
  {
    "description": tr_noop(
      "<b>Change how openpilot works with your car.</b> " +
      'You only see settings that your car supports, and a higher "Settings Level" may show more of them.'
    ),
    "icon": "icon_vehicle.png",
    "pages": [
      {
        "button": tr_noop("VEHICLE SETTINGS"),
        "rows": [
          {
            "description": tr_noop(
              "<b>WARNING: Selecting the wrong car can make openpilot steer, speed up, or brake too much or too little, " +
              "so only select your exact make, model, and year.</b> " +
              "Until you select your car here, openpilot only records your drives, because it does not recognize your car. " +
              "With some cars in the list, openpilot only records your drives even after you select them, and the list does not mark those." +
              '<br><br>If your exact car is not in the list, select "Detect automatically". openpilot then only records your drives. ' +
              "Do not select a similar car from the same maker instead, even if openpilot can drive with it." +
              '<br><br>If your screen says "Unknown Vehicle Variant", you probably selected the wrong car, and openpilot will not drive. ' +
              "A wrong car from the same maker, or from its sister brand, may not show this message, so read your selection again before you drive." +
              "<br><br>openpilot stops using your selection when it recognizes your car by itself, such as after an update adds your car. " +
              "This setting is then hidden, but your selection stays saved." +
              "<br><br>Default: Detect automatically."
            ),
            "group_title": tr_noop("Select your car's make"),
            "key": "PickedCar",
            "kind": "picker",
            "needs_restart": True,
            "no_pick": tr_noop("Detect automatically"),
            "notice": "Offroad_PickCar",
            "options": get_car_picks,
            "options_title": tr_noop("Select your car's exact model and year"),
            "title": tr_noop("Car Model"),
          },
          {
            "description": BRAND_SETTINGS_DESCRIPTION,
            "rows": [
              {
                "description": tr_noop(
                  "<b>WARNING: This lets openpilot turn the steering wheel with more force (torque), past the safety limit set by comma, the company " +
                  "that makes openpilot.</b> comma could also ban you for this from its online services, such as comma connect, where you see your " +
                  "past drives." +
                  "<br><br>Without this setting, openpilot can run out of force in a tight turn, and your car moves toward the outside of the turn. " +
                  "The extra force helps your car turn tighter. It is up to 42% more below 25 mph (40 km/h). It drops to 22% more the moment you reach " +
                  "that speed, so speeding up in a tight turn can make your car move outward. Steering in gentle curves gets stronger too, most of all " +
                  "at low speed." +
                  "<br><br>If openpilot steers the wrong way, the extra force makes that stronger too. Below 25 mph (40 km/h), the force also builds " +
                  "up as much as five times faster. The steering wheel can move suddenly, and you have less time to react. At any speed, you have to " +
                  "push the steering wheel about 40% harder before openpilot gives way. The same goes for starting a lane change, and for answering a " +
                  '"Touch Steering Wheel" alert. The brake pedal still turns openpilot off, the same as before.' +
                  "<br><br>Your car can still move toward the outside of a tight turn, and then you have to steer. Below 22 mph (35 km/h), openpilot " +
                  "does not warn you when that happens. This setting does not slow your car down for turns, and it does not turn at intersections for " +
                  "you." +
                  "<br><br>The name comes from a drive in 2022, where comma's own engineers gave a Kia EV6 this much force."
                ),
                "key": "TacoTorqueHack",
                "kind": "toggle",
                "needs_restart": True,
                "title": tr_noop('"Taco Bell Run" Steering Torque Hack'),
              },
            ],
            "title": tr_noop("Hyundai/Kia/Genesis Settings"),
          },
          {
            "description": BRAND_SETTINGS_DESCRIPTION,
            "rows": [
              {
                "description": tr_noop(
                  "<b>Let your car pull away from a stop by itself when the car ahead does.</b>" +
                  "<br><br>Your car's cruise control already stops behind other cars. After a few seconds, you have to press the resume button or " +
                  "the gas pedal to go again. With a hand-lever parking brake, cruise control turns off instead. This setting keeps it on " +
                  "and ready to go while openpilot is engaged and there is a car ahead." +
                  "<br><br>Your car can start moving at a red light if the car ahead goes, and it may not wait for someone crossing. openpilot " +
                  "does not warn you first, so be ready to brake."
                ),
                "key": "SubaruSNG",
                "kind": "toggle",
                "title": tr_noop("Stop and Go"),
              },
            ],
            "title": tr_noop("Subaru Settings"),
          },
          {
            "description": BRAND_SETTINGS_DESCRIPTION,
            "rows": [
              {
                "description": tr_noop(
                  "<b>Your car locks all its doors each time you shift out of Park, and unlocks them each time you shift into Park.</b> " +
                  'Tap "Lock" or "Unlock" to turn either one off or on, or turn both off at once with the switch. ' +
                  "The buttons do not lock or unlock the doors right away.<br><br>" +
                  "Some cars may ignore this without telling you, so check your doors before you rely on it. " +
                  "You still have to lock the car when you leave it.<br><br>" +
                  "After the doors unlock, anyone outside can open one while you wait in the car. " +
                  'If you do not want that, turn "Unlock" off.<br><br>' +
                  "If you drive off right after turning the car on, the doors lock a few seconds later. " +
                  "If someone unlocks a door during the drive, openpilot does not lock it again until the next time you shift out of Park.<br><br>" +
                  'This also works when openpilot is not driving, as long as "Enable openpilot" is on. ' +
                  "It does not change your car's own automatic door locks."
                ),
                "key": "ToyotaDoors",
                "kind": "toggle",
                "title": tr_noop("Automatically Lock/Unlock Doors"),
                "toggles": [
                  {
                    "button": tr_noop("Lock"),
                    "key": "LockDoors",
                  },
                  {
                    "button": tr_noop("Unlock"),
                    "key": "UnlockDoors",
                  },
                ],
              },
              {
                "description": tr_noop(
                  "<b>WARNING: Without a DSU re-route harness in your car, turning this on stops openpilot from working " +
                  "and can disable your car's Automatic Emergency Braking (AEB).</b><br><br>" +
                  "The DSU is the computer that runs your car's own cruise control and AEB. " +
                  "The harness is a wiring adapter that you build and install yourself. " +
                  "It sends the DSU's messages through your openpilot device.<br><br>" +
                  "After you install the harness, turn this on. openpilot then controls your car's gas and brakes at any speed, in place of the DSU. " +
                  "The DSU's other messages, AEB included, still reach your car. This has not been tested on a real drive yet.<br><br>" +
                  "If you take the harness out, turn this off. " +
                  'With the harness out and this on, you cannot engage openpilot and your screen shows "Harness Relay Malfunction". ' +
                  'With the harness in and this off, you cannot engage it either, and your screen shows "Unknown Vehicle Variant".'
                ),
                "key": "ToyotaDSUBypass",
                "kind": "toggle",
                "needs_restart": True,
                "title": tr_noop("DSU Re-Route Harness"),
              },
              {
                "description": tr_noop(
                  "<b>WARNING: This can lock your keys, a child, or a pet in the car, so take them with you, even for a quick stop.</b> " +
                  "openpilot only notices a driver whose face the cabin camera can see, and nobody else.<br><br>" +
                  "When you turn the car off, the device's screen goes dark after about 30 seconds. " +
                  "openpilot then waits for the time you choose here and locks all the doors, once for each time you turn the car off. " +
                  "The wait only runs while the side doors are closed and the camera sees nobody in the driver's seat. If that changes, it starts over. " +
                  "openpilot does not notice an open trunk or hatch.<br><br>" +
                  "The device's cameras stay on until the doors are locked or 15 minutes have passed, and then openpilot stops trying. " +
                  "It does not save or send what they see for this. Keeping them on uses a little of your car's battery.<br><br>" +
                  "Still lock the car yourself when you leave it. This may not work on your car, and the device can shut down before the time is up.<br><br>" +
                  'This works even when "Enable openpilot" is off.<br><br>' +
                  "Default: Never."
                ),
                "key": "LockDoorsTimer",
                "kind": "number",
                "maximum": 5 * 60,
                "minimum": 0,
                "step": 5,
                "title": tr_noop("Lock Doors After Turning the Car Off"),
                "unit": tr_noop(" s"),
                "warning": tr_noop(
                  "WARNING: openpilot cannot tell if a child, a pet, or your keys are still in the car. " +
                  "Always take them with you, and keep a spare key outside the car."
                ),
                "zero_text": tr_noop("Never"),
              },
            ],
            "title": tr_noop("Toyota/Lexus Settings"),
          },
        ],
      },
    ],
    "title": tr_noop("Vehicle Settings"),
  },
]
