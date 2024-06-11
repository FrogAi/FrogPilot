#!/usr/bin/bash

if [ -z "$BASEDIR" ]; then
  BASEDIR="/data/openpilot"
fi

source "$BASEDIR/launch_env.sh"

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null && pwd )"

function agnos_init {
  # TODO: move this to agnos
  sudo rm -f /data/etc/NetworkManager/system-connections/*.nmmeta

  # The SDE display driver panics the kernel when a command-mode panel misses two
  # consecutive pingpong-done IRQs (sde_encoder_phys_cmd.c, SDE_DBG_DUMP("panic")),
  # which heat-soaked EA8074 panels do ~20-45s into boot - so a recoverable panel
  # fault becomes a reboot loop. Disarming panic_on_err keeps the register dump and
  # the PANEL_DEAD/ctl-reset recovery path; it only skips the panic() call.
  # See commaai/openpilot#34971 and commaai/agnos-kernel-sdm845#85.
  # Done here rather than in hardwared: this runs before any openpilot DRM client.
  echo 0 | sudo tee /sys/kernel/debug/dri/0/debug/panic > /dev/null || true

  # set success flag for current boot slot
  sudo abctl --set_success

  # TODO: do this without udev in AGNOS
  # udev does this, but sometimes we startup faster
  sudo chgrp gpu /dev/adsprpc-smd /dev/ion /dev/kgsl-3d0
  sudo chmod 660 /dev/adsprpc-smd /dev/ion /dev/kgsl-3d0

  # FrogPilot variables
  # The comma four and the comma 3X with the SDM850 (soc_id 348) can't start this version's AGNOS
  MODEL="$(tr -d '\0' < /sys/firmware/devicetree/base/model)"

  if [[ "$MODEL" == "comma mici" || ("$MODEL" == "comma tizi" && "$(< /sys/devices/soc0/soc_id)" == "348") ]]; then
    keep_open python3 $DIR/frogpilot/selfdrive/ui/frogpilot_text.py "$MODEL"
  fi

  # Check if AGNOS update is required
  if [ $(< /VERSION) != "$AGNOS_VERSION" ]; then
    AGNOS_PY="$DIR/system/hardware/tici/agnos.py"
    MANIFEST="$DIR/system/hardware/tici/agnos.json"
    if $AGNOS_PY --verify $MANIFEST; then
      sudo reboot

      # FrogPilot variables
      exec sleep infinity
    fi

    # FrogPilot variables
    # AGNOS dropped Weston together with Qt, so neither the updater below nor openpilot's UI can open
    if [ ! -f /usr/bin/weston ]; then
      keep_open /usr/comma/updater $AGNOS_PY $MANIFEST
    fi

    $DIR/system/hardware/tici/updater $AGNOS_PY $MANIFEST
  fi
}

function launch {
  # Remove orphaned git lock if it exists on boot
  [ -f "$DIR/.git/index.lock" ] && rm -f $DIR/.git/index.lock

  # Check to see if there's a valid overlay-based update available. Conditions
  # are as follows:
  #
  # 1. The BASEDIR init file has to exist, with a newer modtime than anything in
  #    the BASEDIR Git repo. This checks for local development work or the user
  #    switching branches/forks, which should not be overwritten.
  # 2. The FINALIZED consistent file has to exist, indicating there's an update
  #    that completed successfully and synced to disk.
  # 3. The FINALIZED branch has to be the target branch, since another one can
  #    be picked after the download.

  if [ -f "${BASEDIR}/.overlay_init" ]; then
    find ${BASEDIR}/.git -newer ${BASEDIR}/.overlay_init | grep -q '.' 2> /dev/null
    if [ $? -eq 0 ]; then
      echo "${BASEDIR} has been modified, skipping overlay update installation"
    else
      if [ -f "${STAGING_ROOT}/finalized/.overlay_consistent" ] &&
         [ "$(git -C "${STAGING_ROOT}/finalized" branch --show-current)" == "$(< /data/params/d/UpdaterTargetBranch)" ]; then
        if [ ! -d /data/safe_staging/old_openpilot ]; then
          echo "Valid overlay update found, installing"
          LAUNCHER_LOCATION="${BASH_SOURCE[0]}"

          # FrogPilot variables
          # AGNOS 10.1 can't read the networks newer AGNOS saves
          if [[ "$(unset AGNOS_VERSION; source "${STAGING_ROOT}/finalized/launch_env.sh"; echo $AGNOS_VERSION)" == 10.1* ]]; then
            # NetworkManager writes them to /run as it starts, which can still be under way
            sudo systemctl start NetworkManager
            # Only root can list them
            sudo sh -c "cp -n /run/NetworkManager/system-connections/netplan-NM-*.nmconnection /data/etc/NetworkManager/system-connections"
            sync
          fi

          mv $BASEDIR /data/safe_staging/old_openpilot
          mv "${STAGING_ROOT}/finalized" $BASEDIR
          cd $BASEDIR

          echo "Restarting launch script ${LAUNCHER_LOCATION}"
          unset AGNOS_VERSION
          exec "${LAUNCHER_LOCATION}"
        else
          echo "openpilot backup found, not updating"
          # TODO: restore backup? This means the updater didn't start after swapping
        fi
      fi
    fi
  fi

  # handle pythonpath
  ln -sfn $(pwd) /data/pythonpath
  export PYTHONPATH="$PWD"

  # hardware specific init
  if [ -f /AGNOS ]; then
    agnos_init
  fi

  # write tmux scrollback to a file
  tmux capture-pane -pq -S-1000 > /tmp/launch_log

  # start manager
  cd system/manager
  if [ ! -f $DIR/prebuilt ]; then
    ./build.py
  fi
  ./manager.py

  # if broken, keep on screen error
  while true; do sleep 1; done
}

# FrogPilot variables
function keep_open {
  while true; do
    "$@"

    sleep 1
  done
}

launch
