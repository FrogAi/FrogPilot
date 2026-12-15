<div align="center">

<h1>FrogPilot 🐸</h1>

<a href="https://frogpilot.com"><picture><source media="(max-width: 700px)" srcset="https://frogpilot.com/images/frogpilot-welcome-card-basics-phone.jpg"><img src="https://frogpilot.com/images/frogpilot-welcome-card-basics.jpg" alt="FrogPilot. We may have gotten carried away with the frogs. Can keep you in your lane. Can slow down with traffic. Works in cars openpilot doesn't. The frog mascot, in a chauffeur's uniform, tips his cap beside a car with a FrogPilot license plate." width="800"></picture></a>

[![Ask FrogBot](https://img.shields.io/badge/Ask-FrogBot-green)](https://frogpilot.com/frogbot/)
[![Blog](https://img.shields.io/badge/Blog-FrogPilot-green)](https://frogpilot.com/blog/)
[![Discord](https://img.shields.io/discord/1137853399715549214?label=Discord)](https://discord.frogpilot.com)
[![Last Updated](https://img.shields.io/github/last-commit/FrogAi/FrogPilot?label=Last%20Updated)](https://github.com/FrogAi/FrogPilot/releases/latest)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Wiki](https://img.shields.io/badge/Wiki-FrogPilot-blue?logo=wiki)](https://frogpilot.com/wiki/)

**Your copilot is a frog. You're still the captain.**

</div>

FrogPilot is free software that helps drive the car you already have. It steers to keep you in your lane, and on many cars it can also slow down and speed up with traffic.

> [!IMPORTANT]
> **This is FrogPilot-Testing, an early version of the new FrogPilot. It has the basics, but most driving features aren't in it yet.** It's being rebuilt from scratch on a newer openpilot, 1.0, and most features come back one by one, with no set dates.
>
> **Pressing the brake turns it all off, steering included,** until you turn it back on. Always On Lateral, which keeps it steering, isn't in yet. Also missing: Conditional Experimental Mode, Curve Speed Controller, Speed Limit Controller, picking your driving model, and [everything else on this list](#not-in-yet).
>
> **Want those today?** If you have a comma 3 or 3X, get the full [FrogPilot](https://github.com/FrogAi/FrogPilot/tree/FrogPilot) instead. [Here's how to switch](#versions). If FrogPilot isn't on your device yet, type `FrogPilot.download` when you [install it](#how-to-install). The full one doesn't run on a comma four, or on some newer comma 3Xs, so this is the version for those.
>
> **This version shares logs of your drives, without video or sound, with FrogPilot's developer.** It's an early one, and real drives show what works and what doesn't. So **Help Improve FrogPilot** is always on here, even if you said no before. See [what it sends](#what-leaves-your-device). If you don't want to share your drives, don't use this version.
>
> **Were you on FrogPilot-Testing before?** An automatic update moved you to this new version of it, so those features are gone and most of your settings started over. Look through your settings before you drive.

FrogPilot runs on a comma device, a small computer with cameras that goes on your windshield. The company that makes it is called comma. It also makes openpilot, the software FrogPilot is built on. FrogPilot works in some cars openpilot doesn't, and keeps the older comma 3 going.

You're still driving: eyes on the road, hands ready to take over at any second.

**[See if your car is on the list](docs/CARS.md)** · **[Install it](#how-to-install)** · **[Get help](#getting-help)**

<a id="new-to-openpilot"></a>

What is openpilot?
------

openpilot is driver assistance software from [comma](https://comma.ai). It's free, it works on [hundreds of cars](docs/CARS.md), and its code is public, so anyone can check it.

<p align="center"><picture><source media="(max-width: 700px) and (prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-in-your-car-phone-dark.svg"><source media="(max-width: 700px)" srcset="https://frogpilot.com/images/frogpilot-in-your-car-phone.svg"><source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-in-your-car-dark.svg"><img src="https://frogpilot.com/images/frogpilot-in-your-car.svg" alt="A car from the side, with a small device on its windshield. 1: Its cameras watch the road ahead. 2: The device decides what to do, with openpilot and FrogPilot's extras. 3: Your car does it. It steers, and on many cars it speeds up and brakes, too. The device also checks that you're watching the road, and warns you if you look away too long." width="800"></picture></p>

FrogPilot is a *fork* of openpilot, which means a copy that someone else builds on. It starts with what openpilot does, then adds its own features and settings. comma doesn't make, test, or support it. FrogsGoMoo does, with help from the people who drive with it.

It runs on the **comma 3**, **comma 3X**, and **comma four**.

Want to see openpilot drive? These videos are from openpilot's own page, without FrogPilot: back roads in a Toyota Corolla, 100 miles sped up, and a trip to Taco Bell.

<p align="center">
<a href="https://youtu.be/NmBfgOanCyk"><img src="https://github.com/commaai/openpilot/assets/8762862/2f7112ae-f748-4f39-b617-fabd689c3772" alt="Video by Greer Viau: a Toyota Corolla driving on back roads with openpilot." width="265"></a>
<a href="https://youtu.be/VHKyqZ7t8Gw"><img src="https://github.com/commaai/openpilot/assets/8762862/92351544-2833-40d7-9e0b-7ef7ae37ec4c" alt="Video by Logan LeGrand: 100 miles with openpilot, sped up." width="265"></a>
<a href="https://youtu.be/SUIZYzxtMQs"><img src="https://github.com/commaai/openpilot/assets/8762862/05ceefc5-2628-439c-a9b2-89ce77dc6f63" alt="Video by comma: a drive to Taco Bell with openpilot." width="265"></a>
</p>

✨ What FrogPilot adds
------

On a comma 3 or 3X, you pick what's on, in **Settings → FrogPilot** on the device's screen. On a comma four, this version doesn't have that page, so most of FrogPilot's settings stay the way they start. You can still pause recording your drives, and sending them, in **Settings → Device**.

### <picture><img src="https://frogpilot.com/images/frogpilot-icon-more-cars.svg" width="36" height="36" align="absmiddle" alt=""></picture> More cars: it does extra in some of them

openpilot treats some cars better than others. FrogPilot tries to even things out. Yours can work without being here, too: the [car list](docs/CARS.md) has most of them.

| Your car | What FrogPilot adds |
| :- | :- |
| **Any car marked "openpilot available"** on the car list | It can control the gas and brakes, too, once you turn on **openpilot Longitudinal Control (Alpha)**. In Chevrolets and GMCs without adaptive cruise control, it can only change the cruise speed, so you do the braking |
| **Buick, Cadillac, Chevrolet, or GMC** with adaptive cruise control | When it controls the gas and brakes, it gives more gas uphill. Downhill, it gives less gas or brakes more. Your speed should change less, but nobody has seen how well that works yet. There's no switch for it |
| **Chevrolet or GMC** without adaptive cruise control, the kind that slows for the car ahead: some Bolts, Equinoxes, Suburbans, and Yukons | It steers. openpilot doesn't work in these at all |
| **Chevrolet Volt** 2017 with adaptive cruise control and an OBD-II harness (it isn't on the car list) | It should pull away with traffic after a stop, without you pressing resume. Nobody has seen it do that yet, and there's no switch for it |
| **Honda Clarity** Plug-in Hybrid 2018-21 | It steers, and controls the gas and brakes |
| **Honda or Acura,** many older ones, with a comma pedal, an add-on part that lets it press the gas | It follows traffic all the way to a stop |
| **Hyundai** Kona 2022-23 (the gas model), **Peugeot** 208 2019-25, or **Tesla** Model X 2024 (with HW4) | It steers, but nobody has shown yet how well. openpilot only records your drives in these |
| **Hyundai, Kia, or Genesis,** many newer ones | It can steer harder in tight turns. Off at first |
| **Mazda** CX-5 2017-21, CX-9 2016-20, Mazda 3 2017-18, or Mazda 6 2017-20 | It steers above about 32 mph (52 km/h), but nobody has shown yet how well. openpilot only records your drives in these |
| **Ram 1500** 2019-24, many of them | It keeps steering down to about 6 mph (10 km/h). openpilot quits at 32 (51 km/h) |
| **Ram** 2500 2020-24, or 3500 2019-22 | It steers above about 36 mph (58 km/h), but nobody has shown yet how well. openpilot only records your drives in these |
| **Subaru** Crosstrek 2020-23, Forester 2019-21, Impreza 2020-22, or XV 2020-21, but not the hybrids | It pulls away with traffic after a stop, so you don't have to press resume |
| **Subaru** Ascent 2019-21, Crosstrek 2018-19, Impreza 2017-19, or XV 2018-19 | It should pull away with traffic after a stop, too, but nobody has seen it do that yet |
| **Subaru** Crosstrek 2018-19, Impreza 2017-19, Legacy 2020-22, Outback 2020-22, or XV 2018-19 | It steers harder in tight curves. You can't turn that off |
| **Subaru** Forester 2017-18, Legacy 2015-18, or Outback 2015-19 | It steers, but nobody has shown yet how well. openpilot only records your drives in these |
| **Toyota or Lexus** | It can lock your doors when you drive off, and unlock them when you park |
| **Toyota or Lexus,** many older ones, if you've added a part for it | It controls the gas and brakes, too |

**If yours is here, know these first:**

- **Gas and brake control:** in many cars, **openpilot Longitudinal Control (Alpha)** turns off your car's own automatic emergency braking, even while you do the driving. It stays off for as long as the setting is on. FrogPilot can't brake that hard.
- **Chevrolets and GMCs without adaptive cruise control:** FrogPilot only works while cruise control is set, at 24 mph (39 km/h) or faster. You brake for traffic, Bolts included. A Bolt with a comma pedal works at any speed, but FrogPilot still can't use its brakes.
- **Older Toyotas and Lexuses with an added part:** don't count on your car's own emergency braking. One setup takes it away, and it isn't proven with the others.
- **Cars openpilot only records your drives in:** the car list leaves them out. Nobody has shown yet that this version steers them well. Start on an easy road, keep your hands on the wheel, and [tell us](#getting-help) how it went.
- **Cars that pull away by themselves:** they can go at a red light or while someone is crossing, with no warning. Be ready to brake. Some Chevrolets and GMCs with a comma pedal do it, too.
- **Cars that steer harder:** they go past comma's safety limit, by up to 50% in the Subarus. That limit is there so a car can't turn faster than you can react. You can still turn the wheel yourself, but it takes more effort. In the Hyundai, Kia, and Genesis cars, it takes about 40% more, and the wheel can move suddenly. Going past the limit could also get you banned from comma's online services, such as comma connect. The device would still work.
- **Toyota and Lexus doors:** they stay unlocked after you park until you lock up, so anyone outside can open one.

<details>
<summary><b>More about each car</b></summary>

<br>

Unless it says otherwise, a setting named here is under your car's brand, such as **Subaru Settings**, in **Settings → FrogPilot → Vehicle Settings → VEHICLE SETTINGS**. If you don't see one, raise **Settings Level**, at the top of **Settings → FrogPilot**.

**Cars marked "openpilot available"**

- The setting is **openpilot Longitudinal Control (Alpha)**, in **Settings → Developer**. A comma four calls it "alpha longitudinal". openpilot's release version hides it.

**Chevrolet and GMC without adaptive cruise control**

- The [car list](docs/CARS.md) has the years, and notes to read first.
- **With openpilot Longitudinal Control (Alpha) on,** FrogPilot follows traffic by changing the cruise speed. It can't use the brakes. At about 24 mph (39 km/h) it all turns off, even on the way to a red light or stopped traffic. It can be too late, so brake early.
- **Bolts with a comma pedal:** it works at any speed, and slows down by easing off the gas. It only turns on in L or with one-pedal driving on. It can be too late here, too.

**Chevrolet Volt 2017-18 with adaptive cruise control**

- What it does depends on the harness. With the OBD-II harness, FrogPilot steers, and controls the gas and brakes. With a harness at the camera, it does that only if you have a comma pedal. Without one, it only records your drives. With a harness at the car's own cruise computer, it only steers.
- After a stop, a 2018 should pull away by itself only with a harness at the camera and a comma pedal. Nobody has seen it do that yet.

**Honda and Acura**

- **With a comma pedal:** in most of them, FrogPilot stops steering before the car stops, at 12 to 23 mph (19 to 37 km/h). You steer from there.
- **If someone already changed the car's steering software:** FrogPilot can still steer many of them, such as an Accord 2018-22, Civic 2016-21, CR-V 2017-22, or Insight 2019-22. In openpilot, a car like that only records drives. You don't need to change yours.

**Hyundai, Kia, and Genesis**

- The setting is **"Taco Bell Run" Steering Torque Hack**, on a comma 3 or 3X. It shows up only if your car can use it. It's strongest below about 25 mph (40 km/h), so the car can drift wide as you speed up out of a tight turn.

**Mazda 3 and 6, CX-5 2017-21, and CX-9 2016-20**

- It starts steering at about 32 mph (52 km/h), and quits below about 28 mph (45 km/h).

**Peugeot, and the Opel Corsa and Mokka**

- FrogPilot only steers, and it can't turn off the car's own cruise control. If FrogPilot turns off by itself, cruise control stays on, and the screen tells you to steer. Take the wheel right away, and brake to turn off cruise control, too.

**Ram 1500**

- It needs Ram's newer steering software. It has to start steering above 32 mph (51 km/h) first. Shift out of Drive or turn the wheel all the way, and it has to do that again. Some trucks quit steering at 9 mph (14 km/h), not 6.

**Subaru**

- The one that pulls away by itself is called **Stop and Go**, in **Subaru Settings**. It's on from the start, and you can turn it off on a comma 3 or 3X.

**Toyota and Lexus**

- **Doors:** some cars don't respond, so check yours the first time. On a comma 3 or 3X, you can turn off locking, unlocking, or both. You can also have it lock up after you leave, which is off at first. That only watches the driver's seat, so it can lock in the keys, a child, or a pet.
- **Older ones with an added part:** in many from before 2020, a computer called the DSU runs the cruise control and the emergency braking. If you've done one of these, FrogPilot can control the gas and brakes:
  - **SmartDSU:** update its software before you drive with it. With an old version, FrogPilot lets go of everything about 71 minutes after you start the car, with no early warning. The car's emergency braking can stop working, too. A SmartDSU does nothing for a Lexus GS F, IS, LS, or RC. A Camry, a C-HR, or a RAV4 2022-25 also needs openpilot Longitudinal Control (Alpha) turned on. In a Camry, be ready to brake below 15 mph (24 km/h), because it may not slow down there.
  - **Radar CAN filter** (C-HR 2017-22, Camry 2018-20, and RAV4 2022-25): turn on openpilot Longitudinal Control (Alpha), too. If the car ever gives a collision warning, FrogPilot quits for that drive, and the emergency braking may be off until you restart the car. In a 4-cylinder Camry L, LE, or SE, be ready to brake below 15 mph (24 km/h), because it may not slow down there.
  - **DSU re-route harness** (Avalon 2019-21, NX 2018-19, Prius 2016-20, and RX 2016-19): nobody has tested this one on a real drive yet. Turn on the setting named **DSU Re-Route Harness** only with the harness in. Without the harness, FrogPilot won't turn on, and the car's emergency braking can stop working. With the harness in and the setting off, FrogPilot won't turn on either, and a comma four can't turn the setting on.
  - **DSU unplugged:** the car has no emergency braking of its own, and nothing on the screen says so. Don't unplug it in a Lexus GS F, IS, LS, or RC: you'd lose that and gain nothing.

</details>

### <picture><img src="https://frogpilot.com/images/frogpilot-icon-stats.svg" width="36" height="36" align="absmiddle" alt=""></picture> FrogPilot Stats: how far have you driven in reverse?

Now you can find out. It adds up your miles, your full stops, how far around the Earth you've gone, and, because somebody had to, your miles in reverse.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-stats-dark.svg"><img src="https://frogpilot.com/images/frogpilot-stats.svg" alt="Example numbers for your drives so far: 15,306 miles, 61% of the way around the Earth, 5,600 full stops, 12 miles in reverse, and a favorite set speed of 70 mph." width="400"></picture></p>

On a comma 3 or 3X, you'll find them in **Settings → FrogPilot → System Settings → DATA**. On a comma four, swipe right from the home screen for your drives, miles, and hours. It doesn't show the rest. [Help Improve FrogPilot](#what-leaves-your-device) shares them with FrogPilot's developer, and they also leave your device if you move them to another one.

openpilot vs **FrogPilot**
------

A ✅ works from the start, unless the table says otherwise. Where it says **off at first**, you turn it on in the settings. A comma four only has two of those: pausing the recording of your drives, and pausing sending them.

| | openpilot | FrogPilot |
| :- | :-: | :-: |
| Steers to keep you in your lane | ✅ | ✅ |
| Runs on the older comma 3 | ❌ | ✅ |
| Works with a comma pedal and other parts some owners add | ❌ | ✅<br><sub>some cars</sub> |
| Still starts after weeks of driving without internet | ❌ | ✅ |
| Lets you pause recording your drives | ❌ | ✅<br><sub>off at first</sub> |
| Lets you pause sending your drives | ❌ | ✅<br><sub>off at first</sub> |
| Shows the name of its driving model, the AI it drives with, on the home screen. It's called Crumbly Cheddar | ❌ | ✅ |
| Has a theme, with its own colors and sounds, and an animation while your turn signal is on | ❌ | ✅ |
| ***When it also controls the gas and brakes*** (in most cars, you turn that on first) | | |
| Can slow for curves, and slow or stop for traffic, red lights, and stop signs | ✅ | ✅ |
| Moves the speed you set to the next multiple of 5 with each tap | ❌ | ✅<br><sub>Toyota and Lexus,<br>off at first</sub> |
| ***On a comma 3 or 3X*** | | |
| Adds up your miles, your full stops, and your miles in reverse | ❌ | ✅ |
| Lets you pick your car from the car list if it isn't recognized | ❌ | ✅ |
| Hides the settings your car can't use, and lets you pick how many of the rest you see | ❌ | ✅ |
| Writes in Duck, Frog, Pirate, Caveman, or Shakespearean | ❌ | ✅<br><sub>off at first,<br>thankfully</sub> |

Does it control the gas and brakes in your car? The [car list](docs/CARS.md) says. In most cars where it can, you have to turn on **openpilot Longitudinal Control (Alpha)** first, in **Settings → Developer**. A comma four has it there, too, and calls it "alpha longitudinal".

**In many of those cars, that setting turns off your car's own automatic emergency braking, even while you do the driving.** It stays off for as long as the setting is on. FrogPilot can't brake that hard.

**Before you count on any of it:**

- It goes by what its cameras see. It can miss a light, a sign, a curve, a stopped car, or a person, and it can brake for nothing.
- When it changes lanes, it only knows about a car beside you if your car has blind spot monitoring it can read. Look before you signal.
- While it's on, it can drive off from a stop by itself, so be ready to brake.

<details>
<summary><b>Where to find each setting</b></summary>

<br>

The ones in **Settings → FrogPilot** are on a comma 3 or 3X. Where a comma four has one, too, it says so. If a setting is missing, your car may not support it, or it may need **openpilot Longitudinal Control (Alpha)** turned on first. **Settings Level**, at the top of **Settings → FrogPilot**, may also be too low to show it.

- **Car Model:** picks your car. It only shows if FrogPilot doesn't recognize yours. In **Settings → FrogPilot → Vehicle Settings → VEHICLE SETTINGS**.
- **Custom Themes:** changes the colors on the driving screen and the sounds FrogPilot makes when it turns on and off. It also plays an animation while your turn signal is on. If FrogPilot can read your car's blind spot monitoring, and it reports a vehicle on that side, a picture takes the animation's place. It's in the bottom corner on the other side from the vehicle. Even without the picture, something can be there, so always look. On from the start, unless you had it off in an older version. In **Settings → FrogPilot → Theme and Appearance → THEME**. A comma four has the theme, too, but no setting to turn it off.
- **Error Log:** shows the last 10 different errors the software ran into, newest first. They stay there through restarts and updates. In **Settings → Software**, on every device.
- **FrogPilot Device ID:** the code FrogPilot keeps your device's data under. You only need it to [ask for a copy of that data](#what-leaves-your-device), or to have it deleted. Your device gets one by itself once it's online. In **Settings → Software**, or in **Settings → Device** on a comma four.
- **FrogPilot Stats:** your miles, stops, and more. In **Settings → FrogPilot → System Settings → DATA**. A comma four shows your drives, miles, and hours when you swipe right from the home screen.
- **Languages:** Duck, Frog, and the others are in the same list as the usual ones, in **Settings → Device → Change Language**. They only change the words on screen. Nothing quacks out loud.
- **Pause Drive Recording** (it used to be called **Disable Logging**): while it's on, your device doesn't save video, sound, or logs of your drives. It still saves your stats, reports of software crashes, and [a short log each time it starts](#what-leaves-your-device), which can include where your car was last. After an accident, there's no video of it to look back at. It's also much harder to help you with a problem. Drives it already recorded stay on it until it needs the space. Your device still sends those, and the short logs, by itself. To stop that, too, turn on **Pause Uploads**, and leave **Only While Driving** off. Off at first, but it can be on already if you came from another version. In **Settings → FrogPilot → System Settings → DEVICE CONTROLS → Device Settings**. A comma four has it, too, in **Settings → Device**.
- **Pause Uploads** (it used to be called **Disable Uploads**): while it's on, your device doesn't send your drives by itself, to comma or to FrogPilot. Turn on **Only While Driving**, too (it used to be called **Disable Onroad Only**), and it only waits. Your drives then go out once the car is off and the device is on Wi-Fi. Either way, comma can still have your device send a drive, or say where your car is during a drive. [Reports of software crashes and software logs](#what-leaves-your-device) still go out, too. Software logs from while it's on leave out where your car is. Earlier ones, and ones from while **Only While Driving** is on, can include it. If you turn **Pause Uploads** off later, the drives still on your device go to comma. Off at first, but it can be on already if you came from another version. In **Settings → FrogPilot → System Settings → DEVICE CONTROLS → Device Settings**. A comma four has it, too, in **Settings → Device**, with **Only While Driving** as one of its choices.
- **Reverse Cruise Increase:** for Toyota and Lexus. Each tap of the cruise + or - moves the speed you set to the next multiple of 5, such as from 63 to 65. In some cars, the buttons still change it by 1. Off at first. In **Settings → FrogPilot → Driving Controls → GAS / BRAKE → Quality of Life**.
- **Settings Level:** picks how many settings you see. FrogPilot picks a level the first time you open **Settings → FrogPilot** with the car off. It goes by your driving hours and the settings you've changed, and tells you what it picked. If you're new, it's Minimal, which hides some of the settings named here. You can change it any time. If you come from the full FrogPilot, which calls it **Tuning Level**, it keeps the level you had there. While a setting is hidden, it works the way it started. Show it again, and your choice is back. The two Pause settings always show.
- **Your car's own settings:** under its brand, in **Settings → FrogPilot → Vehicle Settings → VEHICLE SETTINGS**.

Tap a setting's name to read what it does. The first time you open a page, the first sentence about each setting already shows.

</details>

<a id="not-in-yet"></a>

🚧 What isn't in yet
------

What it does now: it steers, and above 20 mph (32 km/h), it changes lanes when you signal and nudge the wheel. Look first, because it may not know about a car beside you. In cars where it controls the gas and brakes, it also follows traffic. It can slow for curves, too, and slow or stop for red lights and stop signs.

Everything below is in the full FrogPilot, and not in this version. So don't count on it here, even if you've seen it in a video.

**Steering**

- **Always On Lateral:** keeps steering when you press the brake. Without it, braking turns the steering off, too.
- **Automatic Lane Changes:** changes lanes when you signal, with no nudge on the wheel. You can also pick how fast you have to be going.
- **Neural Network Feedforward (NNFF):** an extra AI for smoother steering.
- **Pause Steering Below:** leaves the steering in slow turns to you.

**Gas and brakes**

- **Acceleration Profile** and **Deceleration Profile:** pick how quickly it speeds up and slows down.
- **Conditional Experimental Mode:** cruises at the speed you set, and only reacts to lights and stop signs when it thinks one is coming.
- **Curve Speed Controller:** takes curves at your pace, not openpilot's.
- **Driving Personalities** and **Traffic Mode:** set your own gaps to the car ahead.
- **Force Stop at "Detected" Stop Lights/Signs:** waits at a light or stop sign until you press the gas.
- **Human-Like Acceleration** and **Human-Like Following:** gentler starts, and earlier, softer braking.
- **Increase Stopped Distance:** stops farther back from the car ahead.
- **Speed Limit Controller:** changes speed with the speed limit.
- **Weather Condition Offsets:** leaves more room in rain, snow, and fog.

**Everything else**

- **Alerts:** a chime when the light turns green, the car ahead leaves, or the speed limit changes, and how loud every sound is.
- **Backups** of FrogPilot and your settings.
- **Driving models:** pick the AI that drives.
- **Extra tools:** a screen recorder, sharper drive videos, saving the last minute as a video, and bug reports sent from the device.
- **Screen extras:** the speed limit, a red lane for your blind spot, and a screen that goes dark while you drive.
- **The Pond:** change settings and watch your drives from your phone.
- **Themes:** picking from more than one, the holidays, the rainbow, and the joke alerts.
- **Tuning by hand,** for experts.
- **Wheel buttons:** pick what the distance button and the lane-keeping button do.
- **ZSS,** a steering sensor some Toyota owners add.

The full FrogPilot also has navigation and older driving models. Those aren't planned for this version, only for [FrogPilot-Staging](#versions), which doesn't have them yet.

<a id="how-to-install"></a>

📥 How to install
------

You don't need a computer, and you don't have to be good with them. You tap and type on the device itself.

Not sure how your insurance or warranty sees it? Ask before you buy anything.

<p align="center"><img src="https://frogpilot.com/images/frogpilot-on-the-windshield.webp" alt="The view from the driver's seat, with a small device hanging under the mirror. Label: comma device." width="500"></p>

**You need three things:**

1. **A car on the [car list](docs/CARS.md),** with the options the list names for it.
2. **A comma device.** [comma's shop](https://comma.ai/shop) sells the comma four and shows its price. The older comma 3 and 3X work, too, but the shop doesn't sell them.
3. **A car harness,** the cable that connects the device to your car. It comes with the comma four when you pick your car in the shop. If you already have a device, you can buy just the harness.

**Before you pick a device:** the full FrogPilot needs a comma 3 or 3X. So do the features marked "on a comma 3 or 3X".

<details>
<summary><b>How to read the car list</b></summary>

<br>

ACC is short for adaptive cruise control, the kind that slows for the car ahead. The ACC column says who does what:

| If the ACC column says | Gas and brakes | Lights, signs, and curves |
| :- | :- | :- |
| openpilot | FrogPilot does | FrogPilot helps, and you still watch |
| openpilot available | Your car's own cruise control does. FrogPilot does if you turn on **openpilot Longitudinal Control (Alpha)**, in **Settings → Developer** | You do. With that setting on, FrogPilot helps |
| Stock | Your car's own cruise control does | You do |
| None | Cruise control holds your speed, and you brake | You do |

In many cars, that setting turns off the car's own automatic emergency braking for as long as it's on, even while you do the driving.

**Cars marked "No ACC" are different.** Their cruise control only holds your speed. Even with that setting on, FrogPilot can't use their brakes, so you brake.

Two other columns matter, too:

- **No ACC accel below:** under that speed, cruise control turns off, so it can't creep along in traffic.
- **No ALC below:** under that speed, it doesn't steer. The edge of the screen turns gray to show it. On a comma four, the round picture that turns with your steering wheel gets darker instead.

</details>

**Already running FrogPilot?** [Switch versions](#versions) instead. That doesn't erase the device.

**Already running openpilot?** You have to uninstall it first, which erases everything on the device, including drives it hasn't uploaded yet. You do that in **Settings → Software**.

**Then:**

1. Mount the device and plug in the harness. [comma's guide](https://comma.ai/setup) shows how.
2. On the device, choose custom software. comma warns you that it hasn't tested it, that it may not meet safety standards, and that it could damage your device or car.
3. Connect to Wi-Fi.
4. Type this address, which gets you this version:
   ```
   testing.FrogPilot.download
   ```
5. When FrogPilot starts, accept [comma's terms](https://comma.ai/terms). They cover the drives your device sends to comma.
6. Go through the training on the screen. It also asks whether comma can have video of you. Everything works the same if you say no, and you can change your answer later. Then a page tells you that this version [shares logs of your drives with FrogPilot](#what-leaves-your-device). That starts once you close the page.
7. Read [what it does, and what you do](#what-you-do). It's short, and it matters most.
8. Buckle up, keep your hands ready, and start it like cruise control: switch it on, then set a speed.

<a id="versions"></a>

🔀 Versions and updates
------

There are three versions, and they're all free. One is the full FrogPilot. The other two are the new FrogPilot, rebuilt from scratch on two versions of openpilot. If you're not sure, get the full one, which is just called FrogPilot. If you have a comma four, get FrogPilot-Testing. If your comma 3X is too new for the full one, its screen tells you, and FrogPilot-Testing is the one to get.

| Version, and the address you type on the device | Get it if |
| :- | :- |
| **FrogPilot**<br>`FrogPilot.download` | You want every feature, and the most tested version. For the comma 3 and most comma 3Xs |
| **FrogPilot-Staging**<br>`staging.FrogPilot.download` | You want to help try the new FrogPilot on the older openpilot, 0.9.7. Most features aren't in it yet, and a bug can change how it drives. For the comma 3 and most comma 3Xs |
| **FrogPilot-Testing,** this one<br>`testing.FrogPilot.download` | You have a comma four, or you want to help try the new FrogPilot on the newer openpilot, 1.0. Most features aren't in it yet, and a bug can change how it drives. It always shares [logs of your drives](#what-leaves-your-device) with FrogPilot. For the comma 3, 3X, and four |

This version updates by itself, and so does FrogPilot-Staging. Neither has a switch for that. When there's an update, it all happens while your car is off: your device downloads it, and restarts after its screen goes dark. It waits for Wi-Fi, and a phone's hotspot counts as Wi-Fi unless it's marked as metered. Android phones usually mark theirs. After three days without Wi-Fi, your device uses whatever connection it has, even a SIM card, which can use up your mobile data. If you'd rather pick when, get the full FrogPilot, if it runs on your device.

If an update can't start, the error on the screen may come with a **Restore** button. It brings back the version you had, with its settings. After that, your device doesn't update by itself again until you've downloaded an update once, in **Settings → Software**. Wait for a newer one first, or you can get the same broken update again.

An update can change how it drives. [The blog](https://frogpilot.com/blog/) says what changed.

**To switch versions,** park somewhere with Wi-Fi, because the download can be big, and turn the car off.

1. In **Settings → Software**, tap **SELECT** beside **Target Branch**, and pick the version you want by its name, such as FrogPilot. The list has others, too. Leave those alone unless you know what they are.
2. Tap **DOWNLOAD** when it shows up, and then **INSTALL**. Your device restarts to switch.

On a comma four, the buttons are called **target branch**, **download update**, and **install now**.

If the one you pick can't run on your device, it isn't installed. Your device tells you, and stays on the one it has. Switching this way doesn't erase the device. If you come to this version from the full FrogPilot, though, most of your FrogPilot settings start over. It keeps your stats, your choice about uploads and recording, and a few other settings, such as door locks. Look through your settings before you drive.

If that doesn't work for a version your device can run, there's one more way. It erases the device, though, including any drives it hasn't uploaded yet. Uninstall the version you have in **Settings → Software**, then type the address of the one you want, from the table above. This version asks first whether to keep your FrogPilot settings and stats for the next time you install FrogPilot. Choose **Keep**, or **Erase** if someone else will use the device.

<a id="what-you-do"></a>

⚠️ What it does, and what you do
------

FrogPilot isn't self-driving. You're the driver the whole way, and following your local laws is up to you.

| FrogPilot | You |
| :- | :- |
| Steers to keep you in your lane | Watch the road, hands ready |
| In cars where it controls the gas and brakes, can slow for traffic, lights, signs, and curves | Brake when it doesn't. In other cars, lights, signs, and curves are always yours |
| Changes lanes above 20 mph (32 km/h) when you signal and nudge the wheel | Look first. Once it starts, it won't stop for another car |
| Warns you when you look away | Look back at the road |

- **To take over,** steer, brake, or press the gas, any time.
- **To turn it off,** brake or press cancel. That stops the steering, too. In a Tesla, a firm turn of the wheel also does it. After you steer any other way, or press the gas, it carries on.
- **It can't brake as hard as your car can.** In an emergency, hit the brakes yourself.
- **After a stop, it can drive off by itself,** even on red.
- **It can turn off without warning.** Then it's all you.
- **It can miss things.** It may not react to stopped or slow cars, people, animals, cones, or cross traffic. Rain, snow, glare, faded lane lines, and construction make that worse.
- **FrogPilot changes some of openpilot's safety code,** so it can work in more cars, and steer harder in some.

comma has its own pages on openpilot's [limits](docs/LIMITATIONS.md) and [safety](docs/SAFETY.md).

❓ Common questions
------

<details>
<summary><b>Is FrogPilot free?</b></summary>

<br>

Yes, and there's no subscription. The comma device and the harness aren't free. [comma's shop](https://comma.ai/shop) has the prices.

</details>

<details>
<summary><b>Does it drive the car by itself?</b></summary>

<br>

No. It steers, and on many cars it also slows down and speeds up, but you're the driver the whole time. The captain doesn't get to nap.

</details>

<details>
<summary><b>What happens if I look away?</b></summary>

<br>

It warns you, and each warning is stronger than the last. If you keep ignoring them, it slows the car down, in cars where it controls the gas and brakes. Then it can refuse to turn back on for a while.

It checks you with the camera that faces you. It can miss that you're distracted, so don't wait for a warning.

</details>

<details>
<summary><b>Will it work with my car?</b></summary>

<br>

If your car is on the [car list](docs/CARS.md), normally yes. How much it does depends on the car, so see how to read the list under [How to install](#how-to-install). Not sure? Ask on [Discord](https://discord.frogpilot.com) before you buy anything.

A few cars need something more. Without it, FrogPilot only records your drives:

- **CUPRA Born or Volkswagen ID.4:** the harness the list names, not one that plugs in at the camera.
- **Tesla Model 3, X, or Y:** recent software from Tesla. If yours is from before about April 2026, update the car. If FrogPilot still only records after that, it may not know the new version yet, so [tell us](#getting-help).

This version also steers some cars that aren't on the list, such as a Chevrolet Trax and many older Mazdas and Subarus. Nobody has shown yet that it steers those well, so go easy, and tell us how it went.

With a comma 3, many newer Fords, Hondas, Hyundais, Kias, Genesis cars, and Volkswagen's electric cars also need comma's CAN FD kit, an add-on box. The list doesn't say which ones, so ask about that, too.

</details>

<details>
<summary><b>What if it doesn't recognize my car?</b></summary>

<br>

Then it doesn't steer. It only records your drives. If your exact car is on the car list, you can pick it yourself on a comma 3 or 3X, in **Settings → FrogPilot → Vehicle Settings → VEHICLE SETTINGS**.

<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-pick-your-car-dark.svg"><img src="https://frogpilot.com/images/frogpilot-pick-your-car.svg" alt="The list on the device, headed: Select your car's exact model and year. It shows Toyota RAV4 2017-18, Toyota RAV4 2019-21, which is chosen, and Toyota RAV4 2022. Labels: Not recognized? It only records drives. Pick your exact car, and it can steer." width="400"></picture></p>

Only pick your exact make, model, and year, never one that's close. The wrong one can make it steer, speed up, or brake too much or too little.

</details>

<details>
<summary><b>Can I go back to openpilot?</b></summary>

<br>

Yes, any time. Uninstall FrogPilot in **Settings → Software**, which erases the device, then choose openpilot. FrogPilot asks first whether to keep its settings and stats, in case you come back. If someone else will use the device, choose **Erase**. openpilot's newer versions don't run on a comma 3.

</details>

<details>
<summary><b>What data does it share?</b></summary>

<br>

Your drives go to comma, as they do with openpilot. FrogPilot gets a code that identifies your device, what kind it is, its software version, and a report when the software crashes. This version also sends it logs of your drives, without the video or sound. See [what leaves your device](#what-leaves-your-device).

</details>

<a id="what-leaves-your-device"></a>

🔒 What leaves your device
------

| Who gets it | What | Can you stop it? |
| :- | :- | :- |
| comma | Your drives: road video, location, your car's data, and logs | Mostly. With **Pause Uploads** on, your device doesn't send them by itself. comma can still have it send one, or say where your car is during a drive. comma also still gets the device's software logs, the notes its software keeps while it runs. New ones leave out where your car is, unless **Only While Driving** is on, too |
| comma | Video of you, and sound, from your drives | It's off unless you turn it on. The live view is separate: see below |
| comma | Your device's serial number, and the number that identifies its cell modem (IMEI), when it first signs up | No |
| FrogPilot | What kind of device you have, its software version, and its **FrogPilot Device ID**, a code that identifies it. Also a report when the software crashes or freezes, with no drives or location in it, through a service called Sentry | No |
| FrogPilot | Detailed logs of your drives, your settings, your stats, and your nearest large city | Not in this version. **Pause Uploads**, without **Only While Driving**, stops the logs, but not the rest |

Don't want new drives saved? Turn on **Pause Drive Recording**. It stops new video, sound, and logs, software logs included. Your device still saves your stats, reports of software crashes, and a short log each time it starts. That log can include where your car was last. Drives it already recorded stay on it until it needs the space. Your device still sends those, and the short logs, by itself. To stop that, turn on **Pause Uploads**, too, but not **Only While Driving**. comma can still have your device send a drive, and software logs it already saved still go out.

**Help Improve FrogPilot** is the one that sends logs. Your drives help FrogPilot drive cars like yours more smoothly, fix problems nobody reports, and bring your car more features. In FrogPilot-Testing, it's always on, even if you said no before, because real drives show whether what's new works. If it wasn't on already, it starts once you close the page about it on your device's screen. If you don't want to share your drives, don't use FrogPilot-Testing. You can also object to this sharing at any time, and [FrogPilot's privacy policy](https://frogpilot.com/privacy/#testing) says how.

It sends a log of every drive, your car's make and model, your settings, your stats, and your nearest large city, state, and country. Video, sound, your exact location, your email, and the part of the VIN that's only your car's are taken out first. Some makes, such as MG and Nissan, couldn't be checked, so there your location or full VIN could get through. On any car, the city, speed, and steering together could give away your route.

**If you link your device to a comma account,** people signed in to that account can open a live view of its cameras while you're parked. That includes the camera facing you, and no setting turns it off. If you don't want it, don't link your device. If it's linked already, choose **Unpair** in its settings on comma connect, which also cancels comma prime.

<details>
<summary><b>All the details</b></summary>

<br>

**Sent to comma**

- By its terms, comma owns the drives your device uploads and may use them as it likes. It may also share personal information with business partners and others.
- With no internet, nothing uploads. The drives still on the device go once it's online again. It's the same with **Pause Uploads**: turn it off, and the drives still on the device go to comma.
- During setup, comma asks whether you'd send it video of you, to improve how it checks your attention. You can change that later, with **Record and Upload Cabin Camera**. It's in **Settings → Toggles** on a comma 3 or 3X, and in **Settings → Device** on a comma four. Saying no doesn't turn off the live view.
- The logs hold what the attention check works out: where your face points, whether your eyes are open, and whether it sees a phone or sleep. They never hold a picture of you. They do hold a small picture of the road, once a minute.

**Sent to FrogPilot**

- Your device checks in when it starts, after each drive, and when sharing starts. That's also when your settings, your stats, and your nearest large city go.
- When FrogPilot's software crashes or freezes, a report goes to Sentry, a service that collects such errors. It leaves out your drives, your location, and your VIN, but it can name your car's model.
- Want a copy of what FrogPilot has from your device, or want it deleted? Email the address in [FrogPilot's privacy policy](https://frogpilot.com/privacy/), and give your **FrogPilot Device ID**.

**Sent by Help Improve FrogPilot**

- On a comma 3 or 3X, the switch is in **Settings → Software**. On a comma four, it's in **Settings → Device**. In FrogPilot-Testing, it stays on, and you can't turn it off. To stop sharing, switch to another version, and make sure it's off there. If your device can't run another version, uninstall FrogPilot.
- The logs take about 400 MB for each hour of driving. They wait for Wi-Fi or Ethernet, with the car off. A phone's hotspot counts as Wi-Fi unless it's marked as metered. Android phones usually mark theirs.
- Each log holds every warning you got to pay attention.
- With **Pause Drive Recording** on, your device has no new logs to share this way. Your settings, your stats, and your nearest large city still go.
- With **Pause Uploads** on, and **Only While Driving** off, it doesn't share any logs. Your settings, your stats, and your nearest large city still go.
- If you link the device to a FrogPilot.com account, the logs are tied to it. Your public profile shows a badge while they come in.
- FrogPilot doesn't sell them. They're deleted within 9 days of being sent, or later if the developer still needs them.

**Also**

- Your FrogPilot Stats leave the device if you use FrogPilot.com to move them to another one.
- While you install, the device sends its serial number and what kind of device it is to the address you typed.
- It checks GitHub for updates.

Read the whole policies: [comma's](https://comma.ai/terms) and [FrogPilot's](https://frogpilot.com/privacy/).

</details>

<a id="getting-help"></a>

💬 Bugs, ideas, and help
------

This version gets better because the people who drive with it speak up. comma doesn't support it, so ask here:

- **A quick question?** [Ask FrogBot](https://frogpilot.com/frogbot/), day or night. It's an AI, so it can be wrong.
- **Something broke?** Post in [#bug-reports](https://discord.com/channels/1137853399715549214/1162100167110053888) on [Discord](https://discord.frogpilot.com).
- **Got an idea?** Post in [#feature-requests](https://discord.com/channels/1137853399715549214/1160318669839147259).
- **Found a security problem?** [Report it here](https://frogpilot.com/security/), not in public.

Tell us your car and its year, which device you have, that you're on FrogPilot-Testing, and what happened. Photos and videos help a lot. If the software crashed, open **Error Log** in **Settings → Software**, and add a photo of it.

🤝 Contributing
------

Want to send code? Open a pull request to the [`MAKE-PRS-HERE`](https://github.com/FrogAi/FrogPilot/tree/MAKE-PRS-HERE) branch. Ones to any other branch close by themselves. For a big change, talk it over on [Discord](https://discord.frogpilot.com) first. GitHub's Issues are turned off, so bugs go to Discord, too.

🙏 Special thanks
------

FrogPilot is made by FrogsGoMoo ([FrogAi](https://github.com/FrogAi) on GitHub), on top of the work of a lot of other people. Thank you to comma and everyone who works on openpilot. Thank you to OPGM, the community project behind the Chevrolets and GMCs without adaptive cruise control. Thank you to RealFast, the one behind the Ram 1500's low-speed steering. And thank you to everyone here, whose work is in FrogPilot:

<table>
<tr><td><sub><a href="https://github.com/adeebshihadeh">adeebshihadeh</a></sub></td><td><sub><a href="https://github.com/alexandresato">alexandresato</a></sub></td><td><sub><a href="https://github.com/atawi44">atawi44</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/baninfelipe">baninfelipe</a></sub></td><td><sub><a href="https://github.com/cfranyota">cfranyota</a></sub></td><td><sub><a href="https://github.com/ClockeNessMnstr">ClockeNessMnstr</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/cydia2020">cydia2020</a></sub></td><td><sub><a href="https://github.com/darkerthan-black">darkerthan-black</a></sub></td><td><sub><a href="https://github.com/garrettpall">garrettpall</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/gustavoclimaco">gustavoclimaco</a></sub></td><td><sub><a href="https://github.com/martinl">martinl</a></sub></td><td><sub><a href="https://github.com/mcovsky-san">mcovsky-san</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/mike8643">mike8643</a></sub></td><td><sub><a href="https://github.com/N30-PH">N30-PH</a></sub></td><td><sub><a href="https://github.com/nathantsoi">nathantsoi</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/nworb-cire">nworb-cire</a></sub></td><td><sub><a href="https://github.com/sunnyhaibin">sunnyhaibin</a></sub></td><td><sub><a href="https://github.com/Thinkpad4by3">Thinkpad4by3</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/twilsonco">twilsonco</a></sub></td><td><sub><a href="https://github.com/Unique2BSelf">Unique2BSelf</a></sub></td><td><sub><a href="https://github.com/vincentw56">vincentw56</a></sub></td></tr>
<tr><td><sub><a href="https://github.com/xyuelin">xyuelin</a></sub></td></tr>
</table>

⭐ Star history
------

<a href="https://www.star-history.com/#FrogAi/FrogPilot&Date"><picture><source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=FrogAi/FrogPilot&type=Date&theme=dark"><img src="https://api.star-history.com/svg?repos=FrogAi/FrogPilot&type=Date" alt="A line chart of FrogPilot's stars on GitHub, climbing over time."></picture></a>

<details>
<summary><b>MIT license</b></summary>

<br>

FrogPilot is under the [MIT license](LICENSE).

openpilot is released under the MIT license. Some parts of the software are released under other licenses as specified.

Any user of this software shall indemnify and hold harmless Comma.ai, Inc. and its directors, officers, employees, agents, stockholders, affiliates, subcontractors and customers from and against all allegations, claims, actions, suits, demands, damages, liabilities, obligations, losses, settlements, judgments, costs and expenses (including without limitation attorneys’ fees and costs) which arise out of, relate to or result from any use of this software by user.

**THIS IS ALPHA QUALITY SOFTWARE FOR RESEARCH PURPOSES ONLY. THIS IS NOT A PRODUCT.
YOU ARE RESPONSIBLE FOR COMPLYING WITH LOCAL LAWS AND REGULATIONS.
NO WARRANTY EXPRESSED OR IMPLIED.**

</details>
