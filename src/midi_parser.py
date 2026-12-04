# MIDI file parser for MicroPython + VS1053
# Streams merged multi-track playback without loading all events into RAM.

import gc
import time


def _read_vlq(data, pos):
    value = 0
    while pos < len(data):
        byte = data[pos]
        pos += 1
        value = (value << 7) | (byte & 0x7F)
        if not (byte & 0x80):
            break
    return value, pos


class TrackStream:
    """Read one track's events sequentially (low RAM)."""

    __slots__ = ("data", "pos", "end", "running_status", "abs_tick")

    def __init__(self, data, start, end):
        self.data = data
        self.pos = start
        self.end = end
        self.running_status = 0
        self.abs_tick = 0

    def done(self):
        return self.pos >= self.end

    def next_event(self):
        while self.pos < self.end:
            delta, self.pos = _read_vlq(self.data, self.pos)
            self.abs_tick += delta

            if self.pos >= self.end:
                break

            status = self.data[self.pos]

            if status == 0xFF:
                self.pos += 1
                if self.pos >= self.end:
                    break
                meta_type = self.data[self.pos]
                self.pos += 1
                length, self.pos = _read_vlq(self.data, self.pos)
                if meta_type == 0x51 and length == 3 and self.pos + 2 < self.end:
                    tempo = (
                        (self.data[self.pos] << 16) |
                        (self.data[self.pos + 1] << 8) |
                        self.data[self.pos + 2]
                    )
                    self.pos += length
                    return (self.abs_tick, "tempo", tempo)
                self.pos += length
                continue

            if status in (0xF0, 0xF7):
                self.pos += 1  # step over the F0/F7 status byte before the length
                length, self.pos = _read_vlq(self.data, self.pos)
                self.pos += length
                continue

            if status & 0x80:
                self.running_status = status
                self.pos += 1
            else:
                status = self.running_status

            if self.pos >= self.end:
                break

            msg_type = status & 0xF0
            channel = status & 0x0F

            if msg_type == 0x80:
                note = self.data[self.pos]
                self.pos += 2
                return (self.abs_tick, "off", channel, note)

            if msg_type == 0x90:
                note = self.data[self.pos]
                velocity = self.data[self.pos + 1] if self.pos + 1 < self.end else 64
                self.pos += 2
                if velocity == 0:
                    return (self.abs_tick, "off", channel, note)
                return (self.abs_tick, "on", channel, note, velocity)

            if msg_type == 0xA0:
                self.pos += 2
                continue

            if msg_type == 0xB0:
                control = self.data[self.pos]
                value = self.data[self.pos + 1] if self.pos + 1 < self.end else 0
                self.pos += 2
                return (self.abs_tick, "cc", channel, control, value)

            if msg_type == 0xC0:
                program = self.data[self.pos]
                self.pos += 1
                return (self.abs_tick, "prog", channel, program)

            if msg_type == 0xD0:
                self.pos += 1
                continue

            if msg_type == 0xE0:
                self.pos += 2
                continue

            self.pos += 1

        return None


class MidiParser:
    def __init__(self, vs1053):
        self.vs = vs1053
        self.tempo = 500000
        self.ticks_per_beat = 480

    def _ticks_to_ms(self, delta_ticks, tempo):
        if delta_ticks <= 0:
            return 0
        return (delta_ticks * tempo) // (self.ticks_per_beat * 1000)

    def _play_event(self, event):
        kind = event[1]
        if kind == "on":
            self.vs.midi_note_on(event[2], event[3], event[4])
        elif kind == "off":
            self.vs.midi_note_off(event[2], event[3])
        elif kind == "prog":
            self.vs.midi_program_change(event[2], event[3])
        elif kind == "cc" and hasattr(self.vs, "midi_control_change"):
            self.vs.midi_control_change(event[2], event[3], event[4])

    def _merge_play(self, streams):
        """K-way merge: one pending event per track - low RAM."""
        pending = []
        for i, stream in enumerate(streams):
            ev = stream.next_event()
            if ev is not None:
                pending.append((ev, i))

        if not pending:
            return 0

        tempo = self.tempo
        current_tick = 0
        count = 0

        while pending:
            best_i = 0
            best_tick = pending[0][0][0]
            for i in range(1, len(pending)):
                if pending[i][0][0] < best_tick:
                    best_tick = pending[i][0][0]
                    best_i = i

            event, stream_idx = pending[best_i]
            tick = event[0]

            ms = self._ticks_to_ms(tick - current_tick, tempo)
            current_tick = tick
            if ms > 0:
                time.sleep_ms(min(ms, 5000))

            if event[1] == "tempo":
                tempo = event[2]
            else:
                self._play_event(event)
            count += 1

            nxt = streams[stream_idx].next_event()
            if nxt is not None:
                pending[best_i] = (nxt, stream_idx)
            else:
                pending.pop(best_i)

            if count % 200 == 0:
                gc.collect()

        return count

    def parse_and_play(self, filepath):
        print("Parsing MIDI: %s" % filepath)
        gc.collect()

        with open(filepath, "rb") as f:
            data = f.read()

        print("  File size: %d bytes" % len(data))

        if data[0:4] != b"MThd":
            print("  ERROR: Not a valid MIDI file")
            return

        header_len = (data[4] << 24) | (data[5] << 16) | (data[6] << 8) | data[7]
        format_type = (data[8] << 8) | data[9]
        num_tracks = (data[10] << 8) | data[11]
        self.ticks_per_beat = (data[12] << 8) | data[13]

        print("  Format: %d, Tracks: %d, Ticks/beat: %d" % (
            format_type, num_tracks, self.ticks_per_beat))

        self.vs.write_reg(0x0B, 0x0000)

        pos = 8 + header_len
        streams = []

        for track_num in range(num_tracks):
            if pos >= len(data):
                break
            if data[pos:pos + 4] != b"MTrk":
                print("  Track %d: invalid header, skipping" % track_num)
                pos += 8
                continue

            track_len = (
                (data[pos + 4] << 24) | (data[pos + 5] << 16) |
                (data[pos + 6] << 8) | data[pos + 7]
            )
            track_start = pos + 8
            track_end = track_start + track_len
            print("  Track %d: %d bytes" % (track_num, track_len))
            streams.append(TrackStream(data, track_start, track_end))
            pos = track_end

        gc.collect()

        print("  Streaming %d tracks (merged timeline)..." % len(streams))
        count = self._merge_play(streams)
        print("  Played %d events" % count)
        print("Playback complete!")


def play_midi_file(vs1053, filepath):
    MidiParser(vs1053).parse_and_play(filepath)


class MidiBed:
    """Non-blocking MIDI file looper - poll() from the main loop so pads stay live.

    Optional filters (song mode):
      only_track   - play note/prog/cc from that track index only (tempo from all)
      only_channel - play events on that MIDI channel only (tempo from all)
    """

    def __init__(self, vs1053):
        self.vs = vs1053
        self.data = None
        self.track_ranges = []  # (start, end)
        self.ticks_per_beat = 480
        self.tempo = 500000
        self.loop = True
        self.active = False
        self.streams = []
        self.pending = []
        self.current_tick = 0
        self.virtual_ms = 0
        self.play_start = 0
        self.path = None
        self.pad = -1
        self._hits = []  # note numbers played this poll (for LED react)
        self.only_track = None
        self.only_channel = None
        self._channels = []  # channels this bed has sounded (for clean stop)
        self.sync_clock = False  # song mode: share timeline, coordinated loop
        self.loop_ready = False  # reached end; waiting for group restart

    def stop(self):
        self.active = False
        self.pending = []
        self.streams = []
        self.pad = -1
        self._hits = []
        self.loop_ready = False
        # Silence only channels this bed used (keep other song pads playing)
        chans = self._channels if self._channels else [9]
        self._channels = []
        for ch in chans:
            try:
                self.vs.midi_bytes(0xB0 | (ch & 0x0F), 123, 0)
            except Exception:
                pass

    def consume_hits(self):
        """Return drum/melody note-ons from the last poll(); clear the list."""
        hits = self._hits
        self._hits = []
        return hits

    def start(self, filepath, loop=True, pad=-1, data=None,
              only_track=None, only_channel=None, sync_clock=False):
        self.stop()
        if data is None:
            with open(filepath, "rb") as f:
                data = f.read()
        if len(data) < 14 or data[0:4] != b"MThd":
            raise ValueError("bad midi")

        header_len = (data[4] << 24) | (data[5] << 16) | (data[6] << 8) | data[7]
        num_tracks = (data[10] << 8) | data[11]
        self.ticks_per_beat = (data[12] << 8) | data[13]
        self.data = data
        self.track_ranges = []
        pos = 8 + header_len
        for _ in range(num_tracks):
            if pos + 8 > len(data) or data[pos:pos + 4] != b"MTrk":
                break
            track_len = (
                (data[pos + 4] << 24) | (data[pos + 5] << 16) |
                (data[pos + 6] << 8) | data[pos + 7]
            )
            start = pos + 8
            end = start + track_len
            self.track_ranges.append((start, end))
            pos = end

        self.loop = loop
        self.path = filepath
        self.pad = pad
        self.only_track = only_track
        self.only_channel = only_channel
        self.sync_clock = sync_clock
        self._channels = []
        self.loop_ready = False
        try:
            self.vs.write_reg(0x0B, 0x0000)
        except Exception:
            pass
        self._restart()
        self.active = True

    def _restart(self, play_start=None):
        self.tempo = 500000
        self.current_tick = 0
        self.virtual_ms = 0
        self.play_start = time.ticks_ms() if play_start is None else play_start
        self.loop_ready = False
        self.streams = [
            TrackStream(self.data, start, end) for start, end in self.track_ranges
        ]
        self.pending = []
        for i, stream in enumerate(self.streams):
            ev = stream.next_event()
            if ev is not None:
                self.pending.append((ev, i))

    def seek_to_clock(self, play_start, target_ms):
        """Fast-forward to song time target_ms; align wall clock to play_start.

        Applies tempo + program/CC for this part so joining mid-song sounds right.
        Skips note on/off (join dry, then live notes from here).
        """
        self._restart(play_start=play_start)
        if target_ms <= 0:
            return
        # Hard cap so huge seeks cannot freeze the UI forever
        steps = 0
        max_steps = 25000
        while self.pending and steps < max_steps:
            steps += 1
            best_i = 0
            best_tick = self.pending[0][0][0]
            for i in range(1, len(self.pending)):
                if self.pending[i][0][0] < best_tick:
                    best_tick = self.pending[i][0][0]
                    best_i = i

            event, stream_idx = self.pending[best_i]
            tick = event[0]
            ms = self._ticks_to_ms(tick - self.current_tick)
            if self.virtual_ms + ms > target_ms:
                break

            self.virtual_ms += ms
            self.current_tick = tick
            kind = event[1]
            if kind == "tempo":
                self.tempo = event[2]
            elif self._want_event(event, stream_idx):
                # Setup only - no notes during seek
                if kind == "prog":
                    self.vs.midi_program_change(event[2], event[3])
                    self._remember_ch(event[2])
                elif kind == "cc" and hasattr(self.vs, "midi_control_change"):
                    self.vs.midi_control_change(event[2], event[3], event[4])
                    self._remember_ch(event[2])

            nxt = self.streams[stream_idx].next_event()
            if nxt is not None:
                self.pending[best_i] = (nxt, stream_idx)
            else:
                self.pending.pop(best_i)

        # Snap timeline to join point so due times match other pads
        self.virtual_ms = target_ms
        self.play_start = play_start
        self.active = True
        self.loop_ready = False

    def _ticks_to_ms(self, delta_ticks):
        if delta_ticks <= 0:
            return 0
        return (delta_ticks * self.tempo) // (self.ticks_per_beat * 1000)

    def _want_event(self, event, stream_idx):
        """True if this bed should send the event to the synth."""
        kind = event[1]
        if kind == "tempo":
            return True
        if self.only_track is not None and stream_idx != self.only_track:
            return False
        if self.only_channel is not None and kind in ("on", "off", "prog", "cc"):
            if event[2] != self.only_channel:
                return False
        return True

    def _remember_ch(self, ch):
        if ch not in self._channels:
            self._channels.append(ch)

    def _play_event(self, event):
        kind = event[1]
        if kind == "on":
            self.vs.midi_note_on(event[2], event[3], event[4])
            self._remember_ch(event[2])
            vel = event[4] if len(event) > 4 else 64
            if vel > 0:
                self._hits.append(event[3])
        elif kind == "off":
            self.vs.midi_note_off(event[2], event[3])
            self._remember_ch(event[2])
        elif kind == "prog":
            self.vs.midi_program_change(event[2], event[3])
            self._remember_ch(event[2])
        elif kind == "cc" and hasattr(self.vs, "midi_control_change"):
            self.vs.midi_control_change(event[2], event[3], event[4])
            self._remember_ch(event[2])
        elif kind == "tempo":
            self.tempo = event[2]

    def poll(self, budget=12):
        """Advance due events. Call every main-loop tick. Returns True if still active."""
        if not self.active:
            return False
        self._hits = []
        now = time.ticks_ms()
        n = 0
        skips = 0
        while self.pending and n < budget:
            best_i = 0
            best_tick = self.pending[0][0][0]
            for i in range(1, len(self.pending)):
                if self.pending[i][0][0] < best_tick:
                    best_tick = self.pending[i][0][0]
                    best_i = i

            event, stream_idx = self.pending[best_i]
            tick = event[0]
            ms = self._ticks_to_ms(tick - self.current_tick)
            due = time.ticks_add(self.play_start, self.virtual_ms + ms)
            if time.ticks_diff(now, due) < 0:
                break

            self.virtual_ms += ms
            self.current_tick = tick
            if event[1] == "tempo":
                self.tempo = event[2]
                n += 1
            elif self._want_event(event, stream_idx):
                self._play_event(event)
                n += 1
            else:
                # Other tracks/channels: advance clock only
                skips += 1
                if skips > 48:
                    break

            nxt = self.streams[stream_idx].next_event()
            if nxt is not None:
                self.pending[best_i] = (nxt, stream_idx)
            else:
                self.pending.pop(best_i)

        if not self.pending:
            if self.loop and self.data:
                if self.sync_clock:
                    # Wait for song session to restart everyone together
                    self.loop_ready = True
                else:
                    self._restart()
            else:
                self.active = False
                self.pad = -1
        return self.active
