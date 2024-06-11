using Cxx = import "./include/c++.capnp";
$Cxx.namespace("cereal");

@0xb526ba661d550a59;

# custom.capnp: a home for empty structs reserved for custom forks
# These structs are guaranteed to remain reserved and empty in mainline
# cereal, so use these if you want custom events in your fork.

# DO rename the structs
# DON'T change the identifier (e.g. @0x81c2f05a394cf4af)

struct CustomReserved0 @0x81c2f05a394cf4af {
}

struct CustomReserved1 @0xaedffd8f31e7b55d {
}

struct FrogPilotCarState @0xf35cc4560bbf6ec2 {
  leadDistanceBars @0 :UInt8;
  pedalFaulted @1 :Bool;
  pedalLost @2 :Bool;
  singlePedalMode @3 :Bool;
  smartDSUOutdated @4 :Bool;
}

struct CustomReserved3 @0xda96579883444c35 {
}

struct CustomReserved4 @0x80ae746ee2596b11 {
}

struct FrogPilotOnroadEvent @0xa5cd762cd951a455 {
  events @0 :List(OnroadEvent);

  struct OnroadEvent {
    name @0 :EventName;

    # event types
    enable @1 :Bool;
    noEntry @2 :Bool;
    warning @3 :Bool;   # alerts presented only when  enabled or soft disabling
    userDisable @4 :Bool;
    softDisable @5 :Bool;
    immediateDisable @6 :Bool;
    preEnable @7 :Bool;
    permanent @8 :Bool; # alerts presented regardless of openpilot state
    overrideLateral @10 :Bool;
    overrideLongitudinal @9 :Bool;

    enum EventName {
      bookmarkNotSaved @0;
      brakingUnavailable @1;
      cruiseStillOn @2;
      dashcamCruiseOn @3;
      openpilotCrashed @4;
      pedalBrakeHold @5;
      pedalFault @6;
      pedalLost @7;
      pedalMissing @8;
      regenLimited @9;
      steeringOnly @10;
    }
  }
}

struct FrogPilotToggles @0xf98d843bfd7004a3 {
  toggles @0 :Text;
}

struct FrogPilotUIRequest @0xb86e6369214c01c8 {
  updateToggles @0 :Void;
}

struct FrogPilotLongitudinalPlan @0xf416ec09499d9d19 {
  jerkFactor @0 :Float32;
  maxAcceleration @1 :Float32;
  minAcceleration @2 :Float32;
  tFollow @3 :Float32;
  vCruise @4 :Float32;
}

struct CustomReserved9 @0xa1680744031fdb2d {
}

struct CustomReserved10 @0xcb9fd56c7057593a {
}

struct CustomReserved11 @0xc2243c65e0340384 {
}

struct CustomReserved12 @0x9ccdc8676701b412 {
}

struct CustomReserved13 @0xcd96dafb67a082d0 {
}

struct CustomReserved14 @0xb057204d7deadf3f {
}

struct CustomReserved15 @0xbd443b539493bc68 {
}

struct RealFastCarState @0xfc6241ed8877b611 {
  minSteerSpeed @0 :Float32;
  steeringAvailable @1 :Bool = true;
}

struct CustomReserved17 @0xa30662f84033036c {
}

struct CustomReserved18 @0xc86a3d38d13eb3ef {
}

struct CustomReserved19 @0xa4f1eb3323f5f582 {
}
