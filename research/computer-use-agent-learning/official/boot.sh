#!/bin/bash
# Boot the official MyPCBench VM on a host without KVM (software emulation).
# Same devices as agent-harness/env.py::_start_qemu. Differences, all forced or for speed:
#   accel tcg with parallel vCPU threads, -cpu max, loopback-only ports, a QMP socket.
# First use: boot.sh prepare. It makes slowhost.qcow2, a layer over the official image whose only
#   change is longer systemd time limits. Without it the boot-time date shift is killed after
#   120 s, the VM still looks healthy, and the seeded data is stale.
# Usage: boot.sh prepare|start|check|save|load|pause|cont|shot FILE|ssh CMD|stop     (VMDIR holds mypcbench.qcow2 and OVMF_*.fd)
set -euo pipefail
VMDIR=${VMDIR:-$HOME/.cache/mypcbench-vm}; NAME=${NAME:-tcg}; MEM=${MEM:-8G}; SMP=${SMP:-4}
P=/tmp/mypcbench-$NAME; PIDF=$P.pid
API=${MYPCBENCH_HOST_API_PORT:-43000}; VNC=${MYPCBENCH_HOST_VNC_PORT:-43001}
BASE=${BASE:-$VMDIR/slowhost.qcow2}; SSHP=${MYPCBENCH_HOST_SSH_PORT:-43002}
guest() { # the login is the sandbox account documented by the benchmark
  printf '#!/bin/sh\necho password\n' > "$P-ask.sh"; chmod +x "$P-ask.sh"
  SSH_ASKPASS=$P-ask.sh SSH_ASKPASS_REQUIRE=force ssh -F /dev/null -p "$SSHP" -o PubkeyAuthentication=no \
    -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
    -o ConnectTimeout=20 user@127.0.0.1 "$@"; }
qmp() { printf '{"execute":"qmp_capabilities"}\n%s\n' "$1" | python3 -c "
import socket,sys,json
c=socket.socket(socket.AF_UNIX); c.settimeout(float(sys.argv[2])); c.connect(sys.argv[1]); f=c.makefile('rw')
f.readline()
for line in sys.stdin:
    f.write(line); f.flush()
    while True:
        r=json.loads(f.readline())
        if 'return' in r or 'error' in r: break
    print(json.dumps(r))
    if 'error' in r: sys.exit(1)
" "$P.qmp" "${2:-20}"; }
case ${1:-} in
prepare)
  [ -e "$BASE" ] && { echo "$BASE exists"; exit 0; }
  BASE="$VMDIR/mypcbench.qcow2" "$0" start      # throwaway VM, used only to edit the new layer
  until guest true 2>/dev/null; do sleep 5; done
  qemu-img create -q -f qcow2 -b "$VMDIR/mypcbench.qcow2" -F qcow2 "$BASE.tmp"
  qmp "{\"execute\":\"blockdev-add\",\"arguments\":{\"driver\":\"qcow2\",\"node-name\":\"n1\",\"file\":{\"driver\":\"file\",\"filename\":\"$BASE.tmp\"}}}
{\"execute\":\"device_add\",\"arguments\":{\"driver\":\"usb-storage\",\"drive\":\"n1\",\"id\":\"u1\"}}"
  sleep 8
  guest 'cat > /tmp/p.sh; echo password | sudo -S -p "" bash /tmp/p.sh' <<'G'
set -euo pipefail
mkdir -p /mnt/n; root=$(lsblk -rno PATH,LABEL /dev/sda | awk '$2=="cloudimg-rootfs"{print $1}')
mount "$root" /mnt/n; cd /mnt/n/etc/systemd/system
n=0
for u in $(ls /mnt/n/etc/systemd/system | grep -E '^mypcbench-.*\.service$'); do
  mkdir -p "$u.d"; printf '[Service]\nTimeoutStartSec=3600\n' > "$u.d/slowhost.conf"; n=$((n+1)); done
cd /; umount /mnt/n; sync; echo "limits raised for $n services on $root"
G
  "$0" stop; mv "$BASE.tmp" "$BASE"; ls -l "$BASE" ;;
ssh) shift; guest "$@" ;;
start|check)
  [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null && { echo "already running"; exit 1; }
  rm -f "$P-overlay.qcow2" "$P-vars.qcow2"
  qemu-img create -q -f qcow2 -b "$BASE" -F qcow2 "$P-overlay.qcow2"
  qemu-img convert -O qcow2 -f raw "$VMDIR/OVMF_VARS.fd" "$P-vars.qcow2"
  FWD="hostfwd=tcp:127.0.0.1:$API-:5000,hostfwd=tcp:127.0.0.1:$VNC-:5901"
  for i in $(seq 0 17); do FWD+=",hostfwd=tcp:127.0.0.1:$((43010+i))-:$((3001+i))"; done
  FWD+=",hostfwd=tcp:127.0.0.1:$SSHP-:22"
  PAUSE=; [ "$1" = check ] && PAUSE=-S      # check: build the machine, run no guest instruction
  nohup qemu-system-x86_64 -name "$NAME" -machine q35 -accel tcg,thread=multi,tb-size=1024 \
    -cpu "${CPU:-max}" -m "$MEM" -smp "$SMP" $PAUSE \
    -drive "if=pflash,format=raw,readonly=on,file=$VMDIR/OVMF_CODE.fd" \
    -drive "if=pflash,format=qcow2,file=$P-vars.qcow2" \
    -drive "file=$P-overlay.qcow2,format=qcow2,if=virtio,cache=unsafe,aio=threads" \
    -netdev "user,id=net0,$FWD" -device virtio-net-pci,netdev=net0 -vga virtio \
    -device qemu-xhci -display none -serial "file:$P-serial.log" -monitor none \
    -qmp "unix:$P.qmp,server=on,wait=off" >/dev/null 2>"$P-stderr.log" </dev/null &
  echo $! > "$PIDF"; sleep 2
  kill -0 "$(cat "$PIDF")" || { cat "$P-stderr.log"; exit 1; }
  echo "pid $(cat "$PIDF") api $API"; cat "$P-stderr.log"
  if [ "$1" = check ]; then qmp '{"execute":"query-status"}'; "$0" stop; fi ;;
save|load) # reset between tasks: the same clean booted state, instead of an 8 minute reboot
  qmp "{\"execute\":\"human-monitor-command\",\"arguments\":{\"command-line\":\"${1}vm clean\"}}" 240 | tail -1 ;;
shot) qmp "{\"execute\":\"screendump\",\"arguments\":{\"filename\":\"$2\",\"format\":\"png\"}}" ;;
pause) qmp '{"execute":"stop"}' ;;
cont) qmp '{"execute":"cont"}' ;;
stop) kill "$(cat "$PIDF")"; rm -f "$PIDF" "$P-overlay.qcow2" "$P-vars.qcow2" "$P.qmp"; echo stopped ;;
*) echo "prepare|start|check|save|load|pause|cont|shot FILE|ssh CMD|stop"; exit 2 ;;
esac
