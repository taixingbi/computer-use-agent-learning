#!/bin/bash
# Boot the official MyPCBench VM on a host without KVM (software emulation).
# Same devices as agent-harness/env.py::_start_qemu. Differences, all forced or for speed:
#   accel tcg with parallel vCPU threads, -cpu max, loopback-only ports, a QMP socket.
# Usage: boot.sh start|check|shot FILE|stop     (VMDIR holds mypcbench.qcow2 and OVMF_*.fd)
set -euo pipefail
VMDIR=${VMDIR:-$HOME/.cache/mypcbench-vm}; NAME=${NAME:-tcg}; MEM=${MEM:-8G}; SMP=${SMP:-4}
P=/tmp/mypcbench-$NAME; PIDF=$P.pid
API=${MYPCBENCH_HOST_API_PORT:-43000}; VNC=${MYPCBENCH_HOST_VNC_PORT:-43001}
qmp() { printf '{"execute":"qmp_capabilities"}\n%s\n' "$1" | nc -U -w "${2:-5}" "$P.qmp"; }
case ${1:-} in
start|check)
  [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null && { echo "already running"; exit 1; }
  rm -f "$P-overlay.qcow2" "$P-vars.qcow2"
  qemu-img create -q -f qcow2 -b "$VMDIR/mypcbench.qcow2" -F qcow2 "$P-overlay.qcow2"
  qemu-img convert -O qcow2 -f raw "$VMDIR/OVMF_VARS.fd" "$P-vars.qcow2"
  FWD="hostfwd=tcp:127.0.0.1:$API-:5000,hostfwd=tcp:127.0.0.1:$VNC-:5901"
  for i in $(seq 0 17); do FWD+=",hostfwd=tcp:127.0.0.1:$((43010+i))-:$((3001+i))"; done
  PAUSE=; [ "$1" = check ] && PAUSE=-S      # check: build the machine, run no guest instruction
  nohup qemu-system-x86_64 -name "$NAME" -machine q35 -accel tcg,thread=multi,tb-size=1024 \
    -cpu "${CPU:-max}" -m "$MEM" -smp "$SMP" $PAUSE \
    -drive "if=pflash,format=raw,readonly=on,file=$VMDIR/OVMF_CODE.fd" \
    -drive "if=pflash,format=qcow2,file=$P-vars.qcow2" \
    -drive "file=$P-overlay.qcow2,format=qcow2,if=virtio,cache=unsafe,aio=threads" \
    -netdev "user,id=net0,$FWD" -device virtio-net-pci,netdev=net0 -vga virtio \
    -display none -serial "file:$P-serial.log" -monitor none \
    -qmp "unix:$P.qmp,server=on,wait=off" >/dev/null 2>"$P-stderr.log" </dev/null &
  echo $! > "$PIDF"; sleep 2
  kill -0 "$(cat "$PIDF")" || { cat "$P-stderr.log"; exit 1; }
  echo "pid $(cat "$PIDF") api $API"; cat "$P-stderr.log"
  if [ "$1" = check ]; then qmp '{"execute":"query-status"}'; "$0" stop; fi ;;
shot) qmp "{\"execute\":\"screendump\",\"arguments\":{\"filename\":\"$2\",\"format\":\"png\"}}" ;;
stop) kill "$(cat "$PIDF")"; rm -f "$PIDF" "$P-overlay.qcow2" "$P-vars.qcow2" "$P.qmp"; echo stopped ;;
*) echo "start|check|shot FILE|stop"; exit 2 ;;
esac
