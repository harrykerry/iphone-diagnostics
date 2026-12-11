# iPhone Diagnostics

A friendly local web dashboard for iPhone/iPad diagnostics, built on
[libimobiledevice](https://libimobiledevice.org).

Shows battery health, charge cycles, storage breakdown, device identifiers,
installed apps, backups and live logs — the things a tool like 3uTools shows,
without an account, telemetry, or an Apple ID prompt. It binds to `127.0.0.1`
and nothing leaves the machine.

## Install

```bash
brew install libimobiledevice ideviceinstaller   # macOS
# Debian/Ubuntu: sudo apt install libimobiledevice-utils ideviceinstaller
```

## Run

```bash
./run.sh
```

Opens <http://127.0.0.1:8787>. Plug the device in over USB, unlock it, and tap
**Trust**. Use a different port with `IDEVICE_DASH_PORT=9000 ./run.sh`.

### Optional: a shell toggle

```bash
idash() {
  local port="${IDEVICE_DASH_PORT:-8787}"
  local pid; pid=$(lsof -ti tcp:"$port" -sTCP:LISTEN 2>/dev/null)
  if [[ -n "$pid" ]]; then kill "$pid" && echo "stopped"; else
    ( cd "$HOME/path/to/iphone-diagnostics" && nohup python3 server.py >/tmp/idd.log 2>&1 & )
    sleep 1; open "http://127.0.0.1:$port"
  fi
}
```

## What it shows

**Overview** — iOS version and build, serial, both IMEIs, MEID, UDID, model
identifier and number, sales region, activation state, passcode status, phone
number, baseband, Wi‑Fi/Bluetooth MAC, CPU, time zone. Click any value to copy.

**Battery** — health as a percentage of original capacity, charge cycles,
design vs current full-charge capacity in mAh, voltage, battery serial, and the
wattage of the attached charger.

**Storage** — capacity split into System / Apps & Data / Purgeable / Free. iOS
reports two different "free" figures and both are shown rather than silently
picking one: *free now* is what is actually available, *free incl. purgeable*
adds caches iOS would evict under pressure.

**Health Checks** — verdicts derived only from measured values: battery health
and cycle thresholds, storage pressure, activation, passcode, jailbreak scan.

**Apps** — installed user apps with version and bundle ID, filterable.

**Backup** — a full local backup via `idevicebackup2`, the same format Finder
makes, with live progress. Defaults to `~/Documents/iPhone-Backups`.

**Live Log** — streams `idevicesyslog` from the device, with a filter.

Tabs are deep-linkable: `#apps`, `#backup`, `#log`.

## Running with Docker

Not required — the native install above is simpler and is what I use. This is
here for anyone who prefers a container.

**It only works on a Linux host.** The container has no USB stack of its own;
it talks to the host's `usbmuxd` daemon through a mounted socket. Docker
Desktop on macOS and Windows runs a Linux VM with no USB passthrough, so the
socket mount does not reach a real device there — install natively on those.

On Linux, make sure `usbmuxd` is running on the host (`systemctl status
usbmuxd`), then:

```bash
docker compose up --build
```

Open <http://127.0.0.1:8787>. Backups land in `./backups`.

Or without compose:

```bash
docker build -t iphone-diagnostics .
docker run --rm -p 127.0.0.1:8787:8787 \
  -v /var/run/usbmuxd:/var/run/usbmuxd \
  -v "$PWD/backups:/root/Documents/iPhone-Backups" \
  iphone-diagnostics
```

The container sets `IDEVICE_DASH_HOST=0.0.0.0` so the published port works.
That is safe because the port is published to `127.0.0.1` only. Outside a
container, leave `IDEVICE_DASH_HOST` unset — setting it would expose the
dashboard to your whole network.

If the page says no device is connected, the socket mount is the usual cause:
check that `/var/run/usbmuxd` exists on the host and that `idevice_id -l` lists
the device there.

## How the numbers are obtained

| Shown | Source |
|---|---|
| Identifiers, activation, passcode | `ideviceinfo` (lockdown) |
| Charge level, charging state | `ideviceinfo -q com.apple.mobile.battery` |
| Health, cycles, capacities | `idevicediagnostics ioregentry AppleSmartBattery` → `BatteryData` |
| Storage | `ideviceinfo -q com.apple.disk_usage` |
| Apps | `ideviceinstaller list --user --xml` |
| Backup | `idevicebackup2 backup --full` |
| Live log | `idevicesyslog` |

Battery health is `NominalChargeCapacity / DesignCapacity`, the same ratio iOS
shows under Settings → Battery → Battery Health. On iOS 16+ these keys moved
into the `BatteryData` sub-dictionary, which is why some older scripts report
nothing on recent firmware.

## What it deliberately does not do

Firmware flashing, jailbreaking, IPA sideloading, Apple ID sign-in, and
"genuine parts" checks. Hardware self-tests (Face ID, cameras, screen) are not
possible over the public lockdown protocol, so they are not faked here. For a
firmware restore, use `idevicerestore` or Finder.

## Notes

- Verified against an iPhone 13 (iPhone14,5) on iOS 27.2.1.
- Older iOS releases expose fewer battery keys; the UI marks what it cannot
  read as unknown rather than guessing.
- If the page says the device is not readable, unlock it and re-tap **Trust**.
- Python standard library only. No build step, no dependencies.

## Licence

MIT
