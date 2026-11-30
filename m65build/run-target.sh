#!/bin/zsh
# run-build.sh for any board: zsh m65build/run-target.sh nexys4ddr-widget
# NO_FLASHMENU as in run-build.sh (default 1, for JTAG loads; 0 for a core
# that goes into a flash slot or onto an SD card).
here=${0:A:h}
vom=$HOME/Documents/vivado-on-mac
docker image inspect m65build >/dev/null 2>&1 || docker build --platform linux/amd64 -t m65build "$here" || exit 1
docker run --init --rm --platform linux/amd64 --user user \
  --mac-address="$(tr -d '\n\r\t ' < $vom/scripts/mac_address)" \
  -v "$vom:/home/user" -v "${here:h}:/core" -e HOME=/home/user \
  -e VIVADO_VER="${VIVADO_VER:-}" -e NO_FLASHMENU="${NO_FLASHMENU:-}" \
  -e TARGET="${1:-mega65r6}" m65build bash /core/m65build/build-target.sh
