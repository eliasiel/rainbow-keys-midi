# SD Card Reader — VS1053 shield slot (shared SPI) or leftover dedicated module.

import machine
import os
import time

import sd_card as sdcard

from config import config, DEBUG, SD_MOUNT_ONCE, SD_SHARED_BUS

_PARK_MS = 150 if SD_SHARED_BUS else 120
_REMOUNT_GAP_MS = 120
_INIT_RETRIES = 5
_INIT_RETRY_MS = 250
_bus_touched = False
_mount_once_active = False
_owner = "none"


def mount_once_active():
    return _mount_once_active


def bus_owner():
    return _owner


def handoff_to_audio(shared_spi=None):
    """Shared bus only: give SPI back to VS1053. Dedicated SD: no-op."""
    if not SD_SHARED_BUS:
        return
    mark_bus_touched()
    try:
        if sd._cs is not None:
            sd._cs.value(1)
    except Exception:
        pass
    _release_vs1053_reset()
    spi = shared_spi if shared_spi is not None else sd.spi
    if spi is not None:
        try:
            spi.init(baudrate=1_000_000, polarity=0, phase=0)
        except Exception:
            pass
    global _owner
    _owner = "audio"


def _resync_sd_card(spi, cs):
    """Restore SD bus mode after VS1053 had SPI at 1 MHz."""
    if sd.sd is None or spi is None:
        return
    try:
        sd.sd.prepare_transaction()
    except Exception as e:
        print("SD resync", e)
    try:
        cs.value(1)
        for _ in range(16):
            spi.write(b"\xff")
        cs.value(1)
    except Exception:
        pass


def acquire_for_read(shared_spi=None, sd_cs=None):
    """Prepare for /sd reads. Dedicated SPI: verify only; shared: park VS1053."""
    if not sd.mounted:
        print("SD acquire: not mounted")
        return False
    if not SD_SHARED_BUS:
        return _verify_mount()
    spi = shared_spi if shared_spi is not None else sd.spi
    cs = sd_cs if sd_cs is not None else sd._cs
    if spi is None or cs is None:
        print("SD acquire: no spi/cs")
        return False
    for attempt in range(4):
        _park_vs1053()
        _wake_spi_bus(spi, cs)
        _resync_sd_card(spi, cs)
        time.sleep_ms(40 + attempt * 30)
        if _verify_mount():
            return True
        print("SD acquire verify", attempt + 1)
    print("SD acquire verify fail")
    return False


def mark_bus_touched():
    global _bus_touched
    _bus_touched = True


def clear_bus_touched():
    global _bus_touched
    _bus_touched = False


def bus_was_touched():
    return _bus_touched


def _deinit_spi(spi):
    if spi is None:
        return
    try:
        spi.deinit()
    except Exception:
        pass


def _idle_spi_pins():
    machine.Pin(config.sd.CS, machine.Pin.OUT, value=1)
    machine.Pin(config.sd.SCK, machine.Pin.OUT, value=1)
    machine.Pin(config.sd.MOSI, machine.Pin.OUT, value=1)
    machine.Pin(config.sd.MISO, machine.Pin.IN, machine.Pin.PULL_UP)


def _park_vs1053():
    """Hold codec in reset while SD owns the bus (HW-261 does not tristate reliably)."""
    global _owner
    _owner = "sd"
    mark_bus_touched()
    _deselect_vs1053(release_reset=False)
    time.sleep_ms(_PARK_MS)


def _deselect_vs1053(release_reset=True):
    machine.Pin(config.audio.XCS, machine.Pin.OUT, value=1)
    machine.Pin(config.audio.XDCS, machine.Pin.OUT, value=1)
    machine.Pin(
        config.audio.XRESET,
        machine.Pin.OUT,
        value=1 if release_reset else 0,
    )


def _prepare_sd_transaction():
    """Called by SDCard before every VFS block transfer on the shared bus."""
    if not SD_SHARED_BUS:
        return
    if _owner != "sd":
        raise OSError("SD SPI used while owner=%s; call ensure_mounted first" % _owner)
    _deselect_vs1053(release_reset=False)
    mark_bus_touched()


def _release_vs1053_reset():
    _deselect_vs1053(release_reset=True)
    time.sleep_ms(15)


def _wake_spi_bus(spi, cs):
    try:
        cs.value(1)
    except Exception:
        pass
    try:
        spi.init(baudrate=config.sd.BAUDRATE, polarity=0, phase=0)
    except Exception:
        pass
    try:
        for _ in range(20):
            spi.write(b"\xff\xff\xff\xff")
    except OSError:
        pass
    try:
        cs.value(1)
    except Exception:
        pass
    time.sleep_ms(120)


def _make_sd_spi():
    _idle_spi_pins()
    spi_id = getattr(config.sd, "SPI_ID", None)
    if not SD_SHARED_BUS and spi_id is not None:
        return machine.SPI(
            spi_id,
            baudrate=config.sd.BAUDRATE,
            polarity=0,
            phase=0,
            sck=machine.Pin(config.sd.SCK),
            mosi=machine.Pin(config.sd.MOSI),
            miso=machine.Pin(config.sd.MISO),
        )
    return machine.SoftSPI(
        baudrate=config.sd.BAUDRATE,
        polarity=0,
        phase=0,
        sck=machine.Pin(config.sd.SCK),
        mosi=machine.Pin(config.sd.MOSI),
        miso=machine.Pin(config.sd.MISO),
    )


def idle_shared_bus():
    """Park codec and idle CS/SCK/MOSI (does not deinit VS1053 SoftSPI)."""
    if SD_MOUNT_ONCE and _mount_once_active and sd.mounted:
        handoff_to_audio()
        return
    sd.unmount()
    _park_vs1053()
    _idle_spi_pins()
    time.sleep_ms(30)


def _verify_mount():
    try:
        os.listdir("/sd")
        return True
    except OSError:
        return False


class SDReader:
    def __init__(self):
        self.mounted = False
        self.sd = None
        self.spi = None
        self._owns_spi = False
        self._cs = None

    def _drop_spi(self):
        owns = self._owns_spi
        if owns:
            _deinit_spi(self.spi)
        self.spi = None
        self._owns_spi = False
        self._cs = None
        if owns:
            _idle_spi_pins()

    def mount(self, shared_spi=None, sd_cs=None):
        """Mount /sd. Pass player.spi + player.sd_cs when VS1053 is already up."""
        global _mount_once_active
        if SD_SHARED_BUS:
            # Verification and umount may perform block I/O.
            _park_vs1053()
        if self.mounted and _verify_mount():
            return True
        if self.mounted:
            # Stale /sd — allow boot retry (SD_MOUNT_ONCE blocks only healthy mounts)
            try:
                os.umount("/sd")
            except OSError:
                pass
            self.mounted = False
            self.sd = None
            _mount_once_active = False

        if DEBUG:
            print("SD pins: CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d dedicated=%s" % (
                config.sd.CS, config.sd.SCK, config.sd.MOSI, config.sd.MISO,
                not SD_SHARED_BUS))

        use_shared = SD_SHARED_BUS and shared_spi is not None
        if use_shared:
            self.spi = shared_spi
            self._owns_spi = False
            cs = sd_cs if sd_cs is not None else machine.Pin(config.sd.CS, machine.Pin.OUT, value=1)
        else:
            self.spi = _make_sd_spi()
            self._owns_spi = True
            cs = machine.Pin(config.sd.CS, machine.Pin.OUT, value=1)

        self._cs = cs
        _wake_spi_bus(self.spi, cs)

        last_err = None
        for attempt in range(_INIT_RETRIES):
            try:
                self.sd = sdcard.SDCard(
                    self.spi,
                    cs,
                    baudrate=config.sd.BAUDRATE,
                    before_transaction=_prepare_sd_transaction if SD_SHARED_BUS else None,
                )
                last_err = None
                break
            except OSError as e:
                last_err = e
                if DEBUG:
                    print("SD init try", attempt + 1, e)
                if not self._owns_spi:
                    _wake_spi_bus(self.spi, cs)
                else:
                    self._drop_spi()
                    if SD_SHARED_BUS:
                        _park_vs1053()
                    self.spi = _make_sd_spi()
                    self._owns_spi = True
                    cs = machine.Pin(config.sd.CS, machine.Pin.OUT, value=1)
                    self._cs = cs
                    _wake_spi_bus(self.spi, cs)
                if attempt + 1 < _INIT_RETRIES:
                    time.sleep_ms(_INIT_RETRY_MS)

        if last_err is not None:
            print("SD card error: %s" % last_err)
            if SD_SHARED_BUS:
                print("Check: FAT32 card, CS=GP%d, shared SPI GP14/15/16" % config.sd.CS)
            else:
                print("Check: FAT32 card, CS=GP%d SCK=GP%d MOSI=GP%d MISO=GP%d" % (
                    config.sd.CS, config.sd.SCK, config.sd.MOSI, config.sd.MISO))
            try:
                cs.value(1)
            except Exception:
                pass
            self._drop_spi()
            if SD_SHARED_BUS:
                _release_vs1053_reset()
            return False

        try:
            vfs = os.VfsFat(self.sd)
            os.mount(vfs, "/sd")
            self.mounted = True
            if SD_MOUNT_ONCE:
                _mount_once_active = True
            if DEBUG:
                print("SD mounted", self.sd.sectors, "sectors")
            return True
        except OSError as e:
            print("Mount error: %s" % e)
            try:
                cs.value(1)
            except Exception:
                pass
            self.sd = None
            self._drop_spi()
            if SD_SHARED_BUS:
                _release_vs1053_reset()
            return False

    def unmount(self, release_codec=True):
        if SD_MOUNT_ONCE and _mount_once_active and self.mounted:
            handoff_to_audio(self.spi)
            return
        if SD_SHARED_BUS:
            # FatFs may flush metadata during umount.
            _park_vs1053()
        if self.mounted:
            try:
                os.umount("/sd")
            except OSError:
                pass
        self.mounted = False
        self.sd = None
        try:
            if self._cs is not None:
                self._cs.value(1)
        except Exception:
            pass
        self._drop_spi()
        if release_codec:
            _release_vs1053_reset()

    def force_remount(self, shared_spi=None, sd_cs=None):
        """Drop /sd and re-init the card — recovers after the codec desyncs it."""
        global _mount_once_active
        _mount_once_active = False
        if SD_SHARED_BUS:
            # FatFs may touch the block device during umount.
            _park_vs1053()
        if self.mounted:
            try:
                os.umount("/sd")
            except OSError:
                pass
        self.mounted = False
        self.sd = None
        self._drop_spi()
        time.sleep_ms(_REMOUNT_GAP_MS)
        return self.mount(shared_spi=shared_spi, sd_cs=sd_cs)

    def ensure_mounted(self, shared_spi=None, sd_cs=None):
        """Mount-once: bus acquire, with a full remount when the card desyncs."""
        if SD_MOUNT_ONCE:
            if self.mounted and acquire_for_read(shared_spi=shared_spi, sd_cs=sd_cs):
                return True
            print("SD acquire failed - full remount")
            return self.force_remount(shared_spi=shared_spi, sd_cs=sd_cs)
        if self.mounted and _verify_mount():
            return True
        self.unmount(release_codec=False)
        return self.mount(shared_spi=shared_spi, sd_cs=sd_cs)

    def remount(self, retries=3, shared_spi=None, sd_cs=None):
        if SD_MOUNT_ONCE:
            if self.mounted and acquire_for_read(shared_spi=shared_spi, sd_cs=sd_cs):
                return True
            return self.force_remount(shared_spi=shared_spi, sd_cs=sd_cs)
        last = False
        for attempt in range(retries):
            self.unmount(release_codec=False)
            time.sleep_ms(_REMOUNT_GAP_MS + attempt * 40)
            last = self.mount(shared_spi=shared_spi, sd_cs=sd_cs)
            if last and _verify_mount():
                return True
            if DEBUG:
                print("SD remount try", attempt + 1, "fail")
        if not last:
            _release_vs1053_reset()
        return last


sd = SDReader()


def mount(shared_spi=None, sd_cs=None):
    return sd.mount(shared_spi=shared_spi, sd_cs=sd_cs)


def ensure_mounted(shared_spi=None, sd_cs=None):
    return sd.ensure_mounted(shared_spi=shared_spi, sd_cs=sd_cs)


def remount(retries=3, shared_spi=None, sd_cs=None):
    return sd.remount(retries=retries, shared_spi=shared_spi, sd_cs=sd_cs)


def unmount():
    sd.unmount()


def release_bus(shared_spi=None):
    if SD_MOUNT_ONCE and _mount_once_active and sd.mounted:
        handoff_to_audio(shared_spi)
        return
    sd.unmount(release_codec=True)


def _spi_args(player):
    if player is None:
        return None, None
    spi = getattr(player, "spi", None)
    cs = getattr(player, "sd_cs", None)
    return spi, cs


def list_files(path="/sd"):
    if SD_SHARED_BUS and _owner != "sd":
        print("SD read refused: owner=%s" % _owner)
        return []
    if not sd.mounted and not sd.mount():
        return []
    try:
        return os.listdir(path)
    except OSError:
        return []


def ls(path="/sd"):
    return list_files(path)


def read_file(filename):
    if SD_SHARED_BUS and _owner != "sd":
        print("SD read refused: owner=%s" % _owner)
        return None
    if not sd.mounted and not sd.mount():
        return None
    path = filename if filename.startswith("/sd") else "/sd/%s" % filename
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        print("Read error: %s" % e)
        return None


def read(filename):
    return read_file(filename)


def read_text(filename):
    data = read_file(filename)
    if data:
        return data.decode("utf-8")
    return None


if __name__ == "__main__":
    print("SD Card Reader (HW-261 shield)")
    print("-" * 30)
    idle_shared_bus()
    if remount():
        print("SD card mounted")
        files = list_files()
        print("\nFiles on card (%d):" % len(files))
        for f in files:
            print(" ", f)
        unmount()
        print("\nDone")
    else:
        print("Failed to mount SD card")
