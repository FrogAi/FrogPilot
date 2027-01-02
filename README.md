<div align="center">

<img src="https://frogpilot.com/images/frogpilot-mascot.svg" alt="FrogPilot's mascot, a cartoon frog in an airline captain's uniform, tipping its cap." width="130">

# FrogPilot

**Your copilot is a frog. You're still the captain.**

</div>

On a long highway drive, FrogPilot steers to keep your car centered in its lane. On many cars, it also slows with traffic, so you're not on and off the pedals for miles.

You're still driving: eyes on the road, ready to take over at any second.

It's free software, with no subscription. It runs on a comma device, a small windshield computer with cameras. A company called comma sells it, and its shop shows the price.

**[See if your car is on the list](docs/CARS.md)**

Got the device? [Install FrogPilot](#how-to-install-it). Something wrong? [Get help](#getting-help).

<picture>
  <source media="(max-width: 700px)" srcset="https://frogpilot.com/images/frogpilot-on-the-road-phone.webp">
  <img src="https://frogpilot.com/images/frogpilot-on-the-road.webp" alt="A drawing from behind a car following another on a two-lane highway through a forest, with a green path in its lane. Labels: It steers to stay in the lane. It can keep a gap to the car ahead. You watch the road, ready to take over." width="838">
</picture>

## What driving with it is like

FrogPilot gets the steering, slowing, and stopping below from openpilot, comma's driver assistance software. FrogPilot is a hobby project comma doesn't make, test, or support.

### It steers to stay in the lane

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-lane-centering-dark.svg">
  <img align="right" src="https://frogpilot.com/images/frogpilot-lane-centering.svg" alt="A two-lane road from above, curving gently. Your car is in the middle of its lane with a green line ahead. Labels: FrogPilot steers to follow the lane. You keep your eyes on the road." width="360">
</picture>

Hours into a highway drive, you're still nudging the wheel. FrogPilot makes those small corrections for you, keeping your car centered in its lane. You watch the road, minus the nudging.

It can't always turn far enough for a sharp curve, so be ready to steer.

<br clear="both">

### On many cars, it slows down with traffic

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-following-traffic-dark.svg">
  <img align="right" src="https://frogpilot.com/images/frogpilot-following-traffic.svg" alt="Your car behind another, from above. The car ahead slows, stops, and goes again, and your car does the same. Labels: It can keep a gap to the car ahead. Traffic slows, and it can too. Traffic stops, and it can too. Traffic goes, and it can too. You stay ready to brake." width="360">
</picture>

The commute home: brake, creep, brake, creep. FrogPilot can do all that for you, keeping a gap to the car ahead. After a stop, most supported cars start again by themselves.

It may not react to a stopped car, so be ready to brake.

Not every car can do this, and some can't creep along: [check yours](#who-does-what-in-your-car).

<br clear="both">

### It can slow for red lights, stop signs, and curves

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-lights-and-curves-dark.svg">
  <img align="right" src="https://frogpilot.com/images/frogpilot-lights-and-curves.svg" alt="Two roads from above. On one, your car is stopped at a red light. On the other, it's slowing into a curve. Labels: FrogPilot can slow or stop. It can miss one, so you watch too." width="360">
</picture>

The light ahead turns red, and FrogPilot can bring you to a stop. It can do the same at stop signs, and ease off for curves. That's less pedal work across town.

It might miss any of them, or drive off from a stop without checking for a green light or cross traffic, so be ready to brake.

It's on from the start, but only in cars where FrogPilot works the gas and brakes.

<br clear="both">

### Who does what in your car

The [car list's](docs/CARS.md) ACC column tells you:

| ACC column | Gas and brakes | Lights, signs, curves |
| :- | :- | :- |
| openpilot | FrogPilot | FrogPilot helps, you still watch |
| openpilot available | Your car's own cruise control, until you turn on [an option](#frogpilot-on-the-pedals-in-more-cars) | You. The option can help |
| Stock | Your car's own cruise control | You |
| None | Cruise control holds speed, you brake. FrogPilot steers only while it's set | You |

Two speeds in that row matter:

- **No ACC accel below:** under it, FrogPilot turns off, steering included, so it can't creep in traffic or stop for a light.
- **No ALC below:** under it, steering stops while the car can hold speed or follow traffic. You steer.

## What it does, and what you do

FrogPilot isn't self-driving. You're responsible for the whole drive, local laws included.

| FrogPilot | You |
| :- | :- |
| Changes lanes above 20 mph, when you signal and nudge the wheel | Check your blind spot. It doesn't, and once it starts, it won't stop for other cars |
| Warns you, by camera, when your attention slips | Keep your eyes on the road |

### Taking over

Your cruise control buttons turn it on. Braking, the cancel button, or a firm turn in a Tesla turns it off. Steer any other way, or press the gas, and it lets you, then carries on.

It can also turn off without warning.

### What it can get wrong

FrogPilot is experimental. It may not react to stopped or slow cars, people, animals, cones, or cross traffic. Rain, snow, glare, faded lane lines, and construction make that worse. It can't brake hard, and may brake or steer when it shouldn't.

On comma's own pages: openpilot's [limits](docs/LIMITATIONS.md) and [safety](docs/SAFETY.md).

## What FrogPilot adds to openpilot

### How it drives

#### Stop and Go, for Subarus

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-stop-and-go-dark.svg">
  <img align="right" src="https://frogpilot.com/images/frogpilot-stop-and-go.svg" alt="Two rows, each with the car ahead pulling away after a stop. Without it, you press resume or the gas. With it, your car pulls away too. You check that the way is clear." width="360">
</picture>

Your Subaru's cruise control already stops in traffic, but then you have to get going again. With this, it pulls away when the car ahead does.

Be ready to brake: without warning, it may go at a red light or while someone is crossing.

*Works on:* Crosstrek 2020-23, Forester 2019-21, Impreza 2020-22, and XV 2020-21. Always on with a comma four. A comma 3 or 3X can turn it off, in Settings > FrogPilot > Vehicle Settings > VEHICLE SETTINGS > Subaru Settings.

<br clear="both">

#### Reverse Cruise Increase: 63 to 65 in one tap

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-reverse-cruise-increase-dark.svg">
  <img align="right" src="https://frogpilot.com/images/frogpilot-reverse-cruise-increase.svg" alt="A max speed of 63. One tap of the + cruise button leads to 65, and one tap of the - button leads to 60." width="360">
</picture>

No backing up involved. A tap of + or - normally changes your set speed by 1. This jumps to the next multiple of 5.

*Works on:* some Toyotas and Lexuses, with a comma 3 or 3X. Off at first.

<br clear="both">

#### FrogPilot on the pedals, in more cars

Turn on "openpilot Longitudinal Control (Alpha)" ("alpha longitudinal" on a comma four) in Settings > Developer, and FrogPilot can replace your car's adaptive cruise control and stop for red lights too.

> [!WARNING]
> Expect to lose your car's automatic emergency braking. A Chevrolet Bolt without adaptive cruise control keeps it, but FrogPilot can't stop that car.

*Works on:* cars marked "openpilot available" in the car list. Hidden in comma's release version.

### More cars and devices

FrogPilot adds these. The [car list](docs/CARS.md) has every car, with notes to read first on a Chevrolet, GMC, or Ram.

| Your car | What FrogPilot does |
| :- | :- |
| Chevrolet Bolt, Equinox, or Suburban, or GMC Yukon, without adaptive cruise control | Steers, with cruise set at 24 mph or faster. You brake for traffic |
| The same Bolts, with the option above | Follows traffic, but can't stop the car. Even while on, it can run a red light or hit stopped traffic. At about 24 mph it all turns off. Brake early |
| The same Bolts, with a comma pedal, an add-on part | Slows by easing off the gas, sometimes too late, so you still brake |
| Many older Hondas and Acuras, with a comma pedal | Follows traffic to a stop. On most, steering stops first, at 12 to 23 mph |

<details>
<summary>Also for the Ram 1500 and a few Hondas</summary>

| Your car | What FrogPilot does |
| :- | :- |
| Honda Accord 2018-22, Civic 2016-21, CR-V 2017-22 (not the CR-V Hybrid), or Insight 2019-22 that already has modified steering software | Steers, where comma's openpilot only records drives |
| Honda Clarity Plug-in Hybrid 2018-21 | Steers, and works the gas and brakes |
| Ram 1500 2019-24 with Ram's newer steering software | Once it starts steering above 32 mph, keeps on down to about 6, or 9 on some trucks. With comma's openpilot, steering stops at 32 |

</details>

#### The comma 3: still going

Later versions of comma's openpilot leave it behind. FrogPilot doesn't.

<details>
<summary>Newer cars may need an extra part</summary>

With a comma 3, many newer Fords, Hondas, Hyundais, Kias, Genesis cars, and Volkswagen's electric cars also need comma's CAN FD kit, an add-on box. The car list doesn't mark which ones, so ask on [Discord](https://discord.frogpilot.com) before you buy anything. The comma 3X and comma four don't need it.

</details>

### Make it your own

#### FrogPilot Stats: how far have you driven in reverse?

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://frogpilot.com/images/frogpilot-stats-dark.svg">
  <img align="right" src="https://frogpilot.com/images/frogpilot-stats.svg" alt="Example numbers for your drives so far: 15,306 miles, 61% of the way around the Earth, 5,600 full stops, 12 miles in reverse, and a favorite set speed of 70 mph." width="360">
</picture>

FrogPilot adds up miles in reverse, full stops, and how far around the Earth you've gone. They stay on the device unless you [share](#help-improve-frogpilot) or move them.

*Works on:* comma 3 and 3X.

<br clear="both">

#### Settings that fit your car

You only see settings your car supports, sometimes very few, and pick how many show. Hidden ones use FrogPilot's recommended values.

*Works on:* comma 3 and 3X.

#### Languages, just for fun

On top of openpilot's languages, FrogPilot writes fluent Duck on your screen. Nothing quacks out loud.

| Language | Hello |
| :- | :- |
| Caveman | Ug! |
| Duck | Quack! |
| Frog | A big froggy welcome |
| Pirate | Ahoy, Cap'n! |
| Shakespearean | Well met |

*Works on:* comma 3 and 3X.

## What you need

<img align="right" src="https://frogpilot.com/images/frogpilot-on-the-windshield.webp" alt="The view from the driver's seat, with a small device hanging under the mirror. Label: comma device." width="360">

1. A car on the [car list](docs/CARS.md), with the trim and parts it names.
2. A comma device. [The shop](https://comma.ai/shop) sells the comma four. The earlier comma 3 and 3X work too, and only they have FrogPilot's settings page, short on some cars, and the features that need it.
3. A car harness, the cable to your car, included when you pick your car in the shop.

<br clear="both">

## How to install it

<details>
<summary>Device already running openpilot? Open this first</summary>

This is for a device that runs openpilot or another version of it. A new one can skip it.

Uninstall what's there, in Settings > Software. That erases everything on the device, including drives that haven't uploaded. It restarts and asks you to confirm, and then the setup screens open.

</details>

1. Mount the device and plug in the harness, by [comma's guide](https://comma.ai/setup).
2. On the setup screens, choose custom software, and read comma's caution.
3. Connect to Wi-Fi.
4. On the device, type `FrogPilot.download`
5. Once it starts, accept [comma's terms](https://comma.ai/terms), by which comma owns the drives your device uploads.
6. Answer comma's question about sending it video of you.
7. Answer FrogPilot's own, ["Help Improve FrogPilot"](#help-improve-frogpilot).

Before driving, reread [what it can get wrong](#what-it-can-get-wrong).

<details>
<summary>Other versions, and who they're for</summary>

If you're unsure, stay with FrogPilot, the one in the steps. The others have their own addresses:

- `staging.FrogPilot.download`: FrogPilot-Staging, for the next update early, if you don't mind some bugs.
- `testing.FrogPilot.download`: FrogPilot-Testing, which gets features first. It has had the least testing and has the most bugs. ["Help Improve FrogPilot"](#help-improve-frogpilot), which shares your drive logs with FrogPilot's developer, is always on, so you aren't asked about it.
- `old.FrogPilot.download`: FrogPilot-Old, on the older openpilot 0.9.7, with its navigation and its older driving models, the AI that decides where the car should go. It has its own car list, and doesn't run on the comma four.

</details>

## Common questions

### Do I have to be technical?

Not for the software: you tap and type on the device, with no computer. Fitting it is work on the car.

### Will it steer my car?

If it's on the car list, normally yes. If openpilot doesn't know its parts or software, FrogPilot only records your drives. Not sure? Ask on [Discord](https://discord.frogpilot.com) before you buy.

### How does it update?

By itself, while the car is off. Restarting the device installs it.

### Can I go back to openpilot?

Yes. Uninstall FrogPilot, which erases the device, then choose openpilot. A comma 3 can't run its later versions.

## Getting help

- **[Discord](https://discord.frogpilot.com)** is for questions, bugs, and ideas. Give your version, car, year, device, and what happened.
- **[FrogBot](https://frogpilot.com/frogbot/)**, an AI, answers at any hour, but can be wrong.
- **[The blog](https://frogpilot.com/blog/)** covers each update.
- **[Security problems](https://frogpilot.com/security/)** go here, not in public.

## What leaves your device

| Who gets it | What | Off switch? |
| :- | :- | :- |
| comma | Your drives: road video, location, the car's data, and logs | "Pause Uploads" stops most of it |
| comma | Video of you, and sound | Off by default |
| FrogPilot | Device type, software version, a code that identifies the device, and software crash reports, through Sentry | No |
| FrogPilot | [Drive logs](#help-improve-frogpilot) | Off by default, but always on in FrogPilot-Testing. "Pause Uploads" stops the logs there too |

While you're parked, whoever is signed in to your device's comma account can watch live through its cameras, even the one facing you.

<details>
<summary>Your drives, crash reports, no internet, and turning off "Help Improve FrogPilot"</summary>

**Sent to comma**

- Your device uploads your drives. By its terms, comma owns them and may use them as it likes. It may also share personal information with business partners and others.
- "Pause Uploads" stops your device from sending your drives by itself. comma still gets software logs and any file it asks for. Software logs saved while this is fully on leave out your car's location, but comma can still ask your device for it. The switch is in Settings > FrogPilot > System Settings > DEVICE CONTROLS > Device Settings on the comma 3 and comma 3X, and in Settings > Device on the comma four.
- With no internet, nothing uploads. The drives still on the device go once it's online again.
- The live view works through the camera facing you even with its recording switched off.
- During setup, comma asks whether you'd send it video of you, to improve how it checks your attention. You can change that later, in Settings > Toggles on the comma 3 and comma 3X, and in Settings > Device on the comma four.
- The logs hold what the attention check works out, such as where your face points, whether your eyes are open, and whether it sees a phone or sleep. They never hold a picture of you. They do hold a small picture of the road, once a minute.

**Sent to FrogPilot**

- Your device checks in when it starts and after each drive. Unless "Help Improve FrogPilot" is on, that only says it's in use.
- When FrogPilot's software crashes or freezes, a report goes to Sentry, a service that collects such errors. No drive, location, or car is in the report.

**Sent by "Help Improve FrogPilot"**

- The switch is in Settings > Software on the comma 3 and comma 3X, and in Settings > Device on the comma four. Turning it off stops the sharing right away. In FrogPilot-Testing, it's always on and you can't turn it off.
- The logs take about 400 MB for each hour of driving. They wait for Wi-Fi or Ethernet, with the car off. A phone's hotspot counts as Wi-Fi unless it's marked as metered.
- Each log holds every warning you got to pay attention.
- If you link the device to a FrogPilot.com account, the logs are tied to it, and your public profile shows a badge while they come in.
- FrogPilot doesn't sell them. They're deleted within 9 days of being sent, or later if the developer still needs them.

**Also**

- Your FrogPilot Stats leave the device if you use FrogPilot.com to move them to another one.
- While you install, the device sends its serial number and what kind of device it is to the address you typed.
- It checks GitHub for updates.

Read the whole policies: [comma's](https://comma.ai/terms) and [FrogPilot's](https://frogpilot.com/privacy/).

</details>

### Help Improve FrogPilot

Saying yes helps FrogPilot drive cars like yours more smoothly, fix problems nobody reports, and bring your model more features. It works the same either way.

It sends a detailed log of every drive, your car's make and model, settings, stats, and nearest large city, state, and country.

Video, sound, location, your email, and the part of the VIN only your car has are removed first. On cars where that couldn't be checked, such as MG and Nissan, your location or full VIN could get through. On every car, the city, speed, and steering together could give away your route.

## Who makes it, and how to help

FrogPilot is made by FrogsGoMoo ([FrogAi](https://github.com/FrogAi) on GitHub) and contributors.

<details>
<summary>Sending code</summary>

Open a pull request to the branch named `MAKE-PRS-HERE`. The versions people install are finished builds, so changes don't go to them. For a big change, talk on [Discord](https://discord.frogpilot.com) first.

</details>

Thank you to comma and openpilot's contributors. OPGM, a community project for GM cars, brought the Chevrolets and GMCs without adaptive cruise control, and the comma pedal on Bolts. RealFast, a community project for Rams, brought the Ram 1500's low-speed steering. And thank you to everyone here:

[atawi44](https://github.com/atawi44),
[baninfelipe](https://github.com/baninfelipe),
[cfranyota](https://github.com/cfranyota),
[cydia2020](https://github.com/cydia2020),
[darkerthan-black](https://github.com/darkerthan-black),
[garrettpall](https://github.com/garrettpall),
[gustavoclimaco](https://github.com/gustavoclimaco),
[martinl](https://github.com/martinl),
[mcovsky-san](https://github.com/mcovsky-san),
[mike8643](https://github.com/mike8643),
[N30-PH](https://github.com/N30-PH),
[nworb-cire](https://github.com/nworb-cire),
[sunnyhaibin](https://github.com/sunnyhaibin),
[Thinkpad4by3](https://github.com/Thinkpad4by3),
[twilsonco](https://github.com/twilsonco),
[Unique2BSelf](https://github.com/Unique2BSelf),
[vincentw56](https://github.com/vincentw56),
[xyuelin](https://github.com/xyuelin)

## License

FrogPilot is under the [MIT license](LICENSE).

openpilot is released under the MIT license. Some parts of the software are released under other licenses as specified.

Any user of this software shall indemnify and hold harmless Comma.ai, Inc. and its directors, officers, employees, agents, stockholders, affiliates, subcontractors and customers from and against all allegations, claims, actions, suits, demands, damages, liabilities, obligations, losses, settlements, judgments, costs and expenses (including without limitation attorneys’ fees and costs) which arise out of, relate to or result from any use of this software by user.

**THIS IS ALPHA QUALITY SOFTWARE FOR RESEARCH PURPOSES ONLY. THIS IS NOT A PRODUCT.
YOU ARE RESPONSIBLE FOR COMPLYING WITH LOCAL LAWS AND REGULATIONS.
NO WARRANTY EXPRESSED OR IMPLIED.**
