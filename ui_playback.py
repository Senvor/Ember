"""What plays and when: the queue, gapless, skips, shuffle, offline, sleep timer.
Part of the App class in ui.py."""
import os
import random
import sys
import time
import tkinter as tk

import crashlog
import fonts
import lastfm
import library
import netwatch
import taste as taste_mod
from dpi import px
from ui_base import ACCENT, FG, fmt, parse_dur


class PlaybackMixin:
    # ---------- queue ----------
    def _refresh_queue(self):
        self._drop_gapless()  # the order may have changed: line up the next song again
        items = self._track_items(self.queue)
        for i, it in enumerate(items):
            it["tags"] = ["playing"] if i == self.index and self.queue[i] is self.current else []
            it["dur"] = it["dur"]
        self.q_list.set(items, keep=True)
        if getattr(self, "npf", None) is not None:
            self.npf_q.set([dict(it) for it in items], keep=True)
        if self.page == "library" and not self._lib_grid() and any(r["kind"] == "queue" for r in self.lib_rows[:4]):
            self._lib_render(keep_selection=True)
        elif self.page == "collection" and self.coll and self.coll["key"] == "queue":
            self._coll_render(keep=True)

    def _drop_gapless(self):
        self.player.drop_appended()
        self._queued = None

    def _q_press(self, e):
        self._q_from = self.q_tree.identify_row(e.y) or None

    def _q_drag(self, e):
        """Drag a song up or down the queue."""
        if self._q_from is None:
            return
        to = self.q_tree.identify_row(e.y)
        if not to or to == self._q_from:
            return
        i, j = int(self._q_from), int(to)
        item = self.queue.pop(i)
        self.queue.insert(j, item)
        if self.index == i:
            self.index = j
        elif i < self.index <= j:
            self.index -= 1
        elif j <= self.index < i:
            self.index += 1
        self._refresh_queue()
        self.q_tree.selection_set(to)
        self._q_from = to

    def remove(self):
        sel = self.q_tree.selection()
        if not sel:
            return
        i = int(sel[0])
        del self.queue[i]
        if i < self.index:
            self.index -= 1
        elif i == self.index:
            self.index -= 1  # current keeps playing; next() moves on correctly
        self._refresh_queue()

    def move(self, d):
        sel = self.q_tree.selection()
        if not sel:
            return
        i = int(sel[0])
        j = i + d
        if not 0 <= j < len(self.queue):
            return
        self.queue[i], self.queue[j] = self.queue[j], self.queue[i]
        if self.index in (i, j):
            self.index = j if self.index == i else i
        self._refresh_queue()
        self.q_tree.selection_set(str(j))

    def clear_queue(self):
        self.queue = [self.current] if self.current else []
        self.index = 0 if self.current else -1
        self._refresh_queue()

    # ---------- playback ----------
    def _start_track(self, t):
        """Show a song as the current one and reset everything that follows it."""
        self.current = t
        self.counted = False
        self._fade_started = False
        self._listen = 0.0
        self._started_at = int(time.time())
        self._scrobbled = False
        self._lfm_on = lastfm.enabled()
        self._refresh_queue()
        self._set_np_title()
        self._npf_texts()
        if self.npf_open:
            self._npf_colors()
        self._set_play("\u2016")
        self._show_heart()
        self._load_art(t)
        self.lyr, self._lyr_line, self._lyr_for = None, -1, None
        if self._lyrics_wanted():
            self._fetch_lyrics()
        self._presence()
        if self._lfm_on:
            self.run_bg(lastfm.now_playing, (t,), fail=lambda e: None)

    def _gain_now(self, tid, then=None):
        """Normalisation gain for a song: known right away if YouTube's loudness
        is cached, otherwise looked up in the background and applied when it lands."""
        if not self.settings.get("normalize", True):
            return 0.0
        cache = self.ytm.__dict__.get("_loud") or {}
        if tid in cache:
            return self.ytm.gain_for(cache[tid])

        def got(db):
            if self.current and self.current["id"] == tid and self.settings.get("normalize", True):
                self.player.set_gain(self.ytm.gain_for(db))
        self.run_bg(self.ytm.loudness, (tid,), done=got, fail=lambda e: None)
        return 0.0

    def _load(self, url, headers, fade, gain):
        if fade and self.player.position() > 0 and not self.player.paused:
            self.player.crossfade(url, headers, fade, gain)
        else:
            self.player.play(url, headers, gain)

    # A burst of skips starts only the song you land on: the next press has this long to
    # come. It grows on a slow PC, which spends most of 180 ms just drawing a press.
    SKIP_DEBOUNCE_MS, SKIP_DEBOUNCE_MAX = 180, 700

    def play_index(self, i, retry=False, fade=False):
        """Make queue song i the current one. The UI updates at once; the audio of
        the old song stops at once; only the newest request may start audio (each
        has a generation number, stale stream lookups and starts are dropped), and
        a burst of skips waits a moment so only the last one is looked up."""
        if not 0 <= i < len(self.queue):
            return
        if not self.online and not self._is_saved(self.queue[i]):
            # Offline: this one can't stream, so play the next saved song instead.
            j = netwatch.next_saved(self.queue, i + 1, self._is_saved,
                                    wrap=self.repeat == "all")
            if j is None or j == i:
                self._offline_stop()
                return
            i = j
        self._finding = None
        self._play_gen += 1
        gen = self._play_gen
        if self._play_job:
            self.root.after_cancel(self._play_job)
            self._play_job = None
        now = time.monotonic()
        burst = now - self._play_at < self._skip_ms / 1000.0 and not retry and not fade
        self._play_at = now
        self.index = i
        t = self.queue[i]
        if t is not self.current:    # not a skip when the same song is only tried again
            self._note_skip()
        if not fade:
            # never two songs at once: the old one stops now, not when the new one loads
            self._drop_gapless()
            self.player.stop()
            self._fade_started = False
        self._loading = gen
        self._pending_seek = None
        self._want_paused = False     # picking a song means play it
        self._ended = False
        self._start_track(t)
        self.status(f"Loading {t['title']}\u2026")
        if burst:
            self._play_job = self.root.after(self._skip_ms, lambda: self._begin_play(gen, retry, fade))
        else:
            self._begin_play(gen, retry, fade)
        self.root.after_idle(self._skip_drawn, now, gen, retry, fade)

    def _skip_drawn(self, pressed, gen, retry, fade):
        """The window has caught up with a press: the debounce counts from here. On a
        slow PC the redraw alone can take longer than the debounce, so counting from
        the press started every song that was skipped past."""
        if gen != self._play_gen:
            return
        self._play_at = time.monotonic()
        took = int((self._play_at - pressed) * 1500)  # one and a half times as long, in ms
        self._skip_ms = max(self.SKIP_DEBOUNCE_MS, min(self.SKIP_DEBOUNCE_MAX, took))
        if self._play_job:
            self.root.after_cancel(self._play_job)
            self._play_job = self.root.after(self._skip_ms, lambda: self._begin_play(gen, retry, fade))

    def _replay(self, retry=False):
        """The current song again. If it was taken out of the queue, the one after it."""
        if 0 <= self.index < len(self.queue) and self.queue[self.index] is self.current:
            self.play_index(self.index, retry=retry)
        else:
            self.next()

    def _stopped(self):
        """Nothing plays until you press Play: say so on every button and control."""
        self._ended = True
        self._set_play("\u25b6")
        self._presence()

    def _begin_play(self, gen, retry, fade):
        self._play_job = None
        if gen != self._play_gen:
            return
        t = self.current             # not queue[i]: the queue may have been changed meanwhile
        tid = t["id"]
        xf = int(self.settings.get("crossfade", 0) or 0) if fade else 0
        gain = self._gain_now(tid)
        local = self.saved.get(tid)
        if local and os.path.isfile(local["file"]):  # downloaded: no internet needed
            self._retried = True
            self._start_audio(gen, local["file"], None, xf, gain)
            self.status(f"Playing {t['title']}  (saved)")
            self.root.after(5000, lambda: self._prefetch_next(tid))
            return

        def done(hit):
            if gen != self._play_gen:
                return              # a newer request took over: never start this one
            url, headers = hit
            self._retried = retry
            self._start_audio(gen, url, headers, xf, gain)
            self.status(f"Playing {t['title']}")
            self.root.after(5000, lambda: self._prefetch_next(tid))

        def fail(e):
            if gen != self._play_gen:
                return              # stale: must not skip or retry the song now playing
            self._loading = None
            if not retry and "403" in str(e):  # expired URL, get a fresh one
                self.ytm._stream_cache.pop(tid, None)
                self._replay(retry=True)
            elif "unavailable" in str(e).lower() or "private" in str(e).lower():
                self.status(f"Unavailable, skipping: {t['title']}")
                self.counted = True   # it never played: not a skip of yours
                self.next()
            else:
                self._stopped()
                self._error(e)
        self.run_bg(self.ytm.stream_url, (tid, retry, lambda: gen == self._play_gen),
                    done=done, fail=fail)

    def _start_audio(self, gen, url, headers, xf, gain):
        """The one place a song's audio starts; the newest request only."""
        if gen != self._play_gen:
            return
        self._loading = None
        self._load(url, headers, xf, gain)
        # what the user did while it loaded still counts
        if self._pending_seek is not None:
            self.player.seek(self._pending_seek)
            self._pending_seek = None
        if self._want_paused:
            self.player.deck.pause = True
        self._set_play("\u25b6" if self.player.paused else "\u2016")
        self._presence()

    def _advanced(self):
        """mpv went straight into the song we lined up (gapless)."""
        i = self._queued
        if i is None and self._stale_event():
            return  # you pressed next just as mpv moved on: that press already counted
        self._queued = None
        if i is None or not 0 <= i < len(self.queue):
            return self.next()
        self.counted = True  # the last song finished: never a skip
        if self.current:
            self.taste.completed(self.current)
        self.index = i
        t = self.queue[i]
        self._start_track(t)
        self._retried = False
        if self.settings.get("normalize", True):
            self.player.set_gain(self._gain_now(t["id"]))
        else:
            self.player.set_gain(0.0)
        self.status(f"Playing {t['title']}")
        self.root.after(5000, lambda: self._prefetch_next(t["id"]))

    def _upcoming(self):
        """The queue index that plays after this song, or None."""
        if self.repeat == "one" or not self.queue:
            return None
        n = self.index + 1
        if n < len(self.queue):
            return n
        return 0 if self.repeat == "all" else None

    def _source(self, tid):
        """(url or file, headers) if the song can start right now, else None."""
        local = self.saved.get(tid)
        if local and os.path.isfile(local["file"]):
            return local["file"], None
        hit = self.ytm._stream_cache.get(tid)
        if hit and hit[1] > time.time():
            return hit[0]
        return None

    def _transition_check(self, pos, dur):
        """Near the end of a song: start the crossfade, or line the next song
        up inside mpv so it follows with no gap."""
        if not self.current or not dur or self.player.paused or self.player.fading:
            return
        if self.sleep == "end":
            return  # nothing follows this song
        n = self._upcoming()
        if n is None:
            return
        left = dur - pos
        nid = self.queue[n]["id"]
        xf = int(self.settings.get("crossfade", 0) or 0)
        if xf > 0:
            if left <= xf and not self._fade_started and dur > xf * 2 + 5:
                if self._source(nid):
                    self._fade_started = True
                    self.taste.completed(self.current)
                    self.play_index(n, fade=True)
                elif left > 1:
                    self._prefetch_next(self.current["id"])
        elif self.settings.get("gapless", True) and left <= 15 and self._queued is None \
                and not self.player.appended:
            src = self._source(nid)
            if src and self.player.append(*src):
                self._queued = n

    # ---------- speed ----------
    def _warm_up(self):
        """Load the heavy bits in the background so the first song starts faster."""
        def warm():
            self.ytm.api  # creates the YouTube Music client
            if self.queue:  # the song you're most likely to play first
                self.ytm.stream_url(self.queue[max(self.index, 0)]["id"])
        self.run_bg(warm, fail=lambda e: None)

    def _prefetch_next(self, tid):
        """While a song plays, get the next song's link ready."""
        if not self.current or self.current["id"] != tid:
            return
        nxt = self.index + 1
        if nxt >= len(self.queue) and self.repeat == "all" and self.queue:
            nxt = 0
        if nxt >= len(self.queue):
            return
        nid = self.queue[nxt]["id"]
        if nid not in self.saved and not self.ytm.has_stream(nid):
            self.run_bg(self.ytm.stream_url, (nid,), fail=lambda e: None)
        if self.settings.get("normalize", True) and nid not in (self.ytm.__dict__.get("_loud") or {}):
            self.run_bg(self.ytm.loudness, (nid,), fail=lambda e: None)

    def _play_failed(self, code):
        """mpv couldn't open the stream (usually YouTube refused the URL)."""
        if not self.current or self._loading or self._play_job:
            return
        if not getattr(self, "_retried", False):
            self.ytm._stream_cache.pop(self.current["id"], None)
            self.status("Stream refused, trying again\u2026")
            self._replay(retry=True)
        else:
            self._stopped()
            if getattr(sys, "frozen", False):
                self.status("YouTube refused the audio stream. Checking for a fix\u2026")
                self._check_ytdlp(tell=True)
            else:
                self.status("YouTube refused the audio stream. Run update.bat to update yt-dlp")

    def _note_skip(self):
        """Leaving a song in its first 30 seconds counts as a skip."""
        t = self.current
        if t and not self.counted:
            try:
                if self.player.position() < taste_mod.SKIP_SECONDS:
                    self.taste.skipped(t)
            except Exception:
                pass
        self.counted = True

    def toggle(self):
        if self.current is None:
            if self.queue:
                self.play_index(max(self.index, 0))
            return
        if self._loading or self._play_job:
            # still looking up the stream: remember it, the song starts that way
            self._want_paused = not self._want_paused
            self._set_play("\u25b6" if self._want_paused else "\u2016")
            return
        if self._ended:
            # the queue finished (or playback stopped): Play starts this song again
            return self._replay()
        if self._finding == self._play_gen and not self.player.duration():
            # the song is over and Auto play is looking for the next one: leave it
            self._play_gen += 1
            return self._stopped()
        self.player.toggle()
        self._set_play("\u25b6" if self.player.paused else "\u2016")
        self._presence()

    def _is_saved(self, t):
        local = self.saved.get(t["id"])
        return bool(local and os.path.isfile(local["file"]))

    def next(self):
        if not self.online:
            # Offline: only saved songs can play, and there's no Auto play.
            j = netwatch.next_saved(self.queue, self.index + 1, self._is_saved,
                                    wrap=self.repeat == "all")
            if j is not None and j != self.index:
                return self.play_index(j)
            self._offline_stop()
            return
        if self.index + 1 < len(self.queue):
            self.play_index(self.index + 1)
        elif self.repeat == "all" and self.queue:
            self.play_index(0)
        elif self.current:
            # Queue ran out: ask YouTube Music for related songs.
            self.status("Finding more songs\u2026")
            gen = self._finding = self._play_gen
            self.run_bg(self.ytm.related, (self.current["id"],),
                        done=lambda tracks: self._autoplay(tracks, gen),
                        fail=lambda e: self._autoplay([], gen))

    def _offline_stop(self):
        """Offline with no saved song left to play: stop and say why."""
        self.status("You're offline and no saved songs are left in the queue")
        if self.current and self._is_saved(self.current) and self.player.duration():
            return  # the saved song you're on isn't over: it stays as it is
        if self.current and not self.player.paused:
            self.player.toggle()
        self._stopped()

    # ---------- offline ----------
    HOME_TABS = ("home", "search")

    def _busy_elsewhere(self):
        """Now Playing, Settings or another window is open: don't move the user."""
        if getattr(self, "npf_open", False):
            return True
        for w in (getattr(self, "_settings_win", None), getattr(self, "_help", None)):
            try:
                if w is not None and w.winfo_exists():
                    return True
            except tk.TclError:
                pass
        return False

    def _net_changed(self, up):
        was = self.online
        self.online = up
        if not up and was:
            self._show_banner("You're offline \u2014 showing your saved songs", off=True)
            if self.tab in self.HOME_TABS and not self._busy_elsewhere():
                self.show_library(library.DOWNLOADED)
        elif up and not was:
            self._show_banner("Back online", off=False)
            self.root.after(2500, lambda: self.online and self._hide_banner())
            if any(d["failed"] or not d["tracks"] for d in self.home_data.values()):
                self._home_loaded = 0     # Home has holes from when there was no internet
                if self.page == "home":
                    self._home_load()
            self.status("Back online")
            self.root.after(3000, self._resume_playlist_downloads)

    def _show_banner(self, text, off):
        """A strip that eases down from the top of the window."""
        if self._net_banner is None:
            self._net_banner = tk.Label(self.root, bd=0, padx=px(16), pady=px(8),
                                        font=fonts.semi(10))
        b = self._net_banner
        b.config(text=text, bg="#363636" if off else ACCENT, fg=FG if off else "#000000")
        self._slide_banner(px(14), from_y=-px(40))

    def _hide_banner(self):
        if self._net_banner is not None and self._net_banner.winfo_ismapped():
            self._slide_banner(-px(48), then=lambda: self._net_banner.place_forget())

    def _slide_banner(self, to_y, from_y=None, then=None, ms=280):
        b = self._net_banner
        if self._net_job:
            self.root.after_cancel(self._net_job)
            self._net_job = None
        try:
            start = float(b.place_info().get("y", from_y if from_y is not None else to_y)) \
                if b.winfo_manager() == "place" else (from_y if from_y is not None else to_y)
        except (tk.TclError, ValueError):
            start = from_y or 0
        b.place(relx=0.5, y=int(start), anchor="n")
        b.lift()
        t0 = time.monotonic()

        def step():
            k = min(1.0, (time.monotonic() - t0) * 1000 / ms)
            e = 1 - (1 - k) ** 3
            b.place_configure(y=int(start + (to_y - start) * e))
            if k < 1.0:
                self._net_job = self.root.after(12, step)
            else:
                self._net_job = None
                if then:
                    then()
        step()

    def _autoplay(self, tracks, gen):
        self._sleep_check()  # the timer ran out since the last tick: don't start another song
        if gen != self._play_gen:
            return  # another song was picked while these loaded: leave it alone
        # YouTube's next songs, minus what you skip, other uploads of songs already
        # queued, non-music and over-represented artists (taste.fill)
        seed = (self.current or {}).get("id", "")
        try:
            new = self.taste.fill(seed, tracks, limit=10, have=self.queue)
        except Exception:
            known = {t["id"] for t in self.queue}
            new = [t for t in tracks if t["id"] not in known]
        if not new:
            self._finding = None
            self.status("Queue finished")
            return self._stopped()
        self.queue.extend(new)
        self.play_index(self.index + 1)

    def _stale_event(self):
        """An end / error from mpv that belongs to a song we already left: a new
        request is loading, or one started a moment ago."""
        return bool(self._loading or self._play_job) or time.monotonic() - self._play_at < 0.8

    def _track_ended(self):
        if self._stale_event():
            return
        if self.current:
            self.taste.completed(self.current)
        if self.sleep == "end":
            self._sleep_done()
            return self._stopped()
        if self.repeat == "one" and self.current:
            self._replay()
        else:
            self.next()

    def _media_key(self, name, value=None):
        if name == "toggle":
            self.toggle()
        elif name in ("play", "pause"):
            if self._is_playing() != (name == "play"):
                self.toggle()
        elif name == "seek":
            self._seek_to(value)
        elif name == "next":
            self.next()
        elif name == "prev":
            self.prev()
        elif name == "stop" and self.current and not self.player.paused:
            self.toggle()

    def _is_playing(self):
        """What the play button shows: also true while a song you started is loading."""
        if not self.current or self._ended:
            return False
        return not (self._want_paused if self._loading or self._play_job else self.player.paused)

    def _nudge_volume(self, d):
        v = max(0, min(100, int(self.vol_var.get()) + d))
        self.vol_var.set(v)
        self._set_volume(v)

    def toggle_shuffle(self):
        """Shuffle on: the current song stays first and every other song in Up next
        follows in one random order, made once (next / previous walk it, nothing
        repeats until all have played). Shuffle off: back to the original order,
        carrying on from the current song. Edits made meanwhile are kept."""
        self.shuffle = not self.shuffle
        if self.shuffle:
            self._shuffle_from_current()
        else:
            self._unshuffle()
        self._mode_buttons()
        self.status("Shuffle on" if self.shuffle else "Shuffle off")

    def _shuffle_from_current(self, orig=None):
        q = list(self.queue) if orig is None else list(orig)
        self._orig = q
        cur = self.queue[self.index] if 0 <= self.index < len(self.queue) else None
        rest = [t for t in self.queue if t is not cur]
        random.shuffle(rest)
        self.queue = ([cur] if cur is not None else []) + rest
        self.index = 0 if cur is not None else -1
        self._refresh_queue()

    def _unshuffle(self):
        orig, self._orig = getattr(self, "_orig", None), None
        if not orig:
            return
        # the original order, minus songs removed while shuffled, plus songs added
        # (in the order they were added); multiset by identity, so a song that is
        # in the queue twice stays twice
        left = {}
        for t in self.queue:
            left[id(t)] = left.get(id(t), 0) + 1
        out = []
        for t in orig:
            if left.get(id(t), 0):
                left[id(t)] -= 1
                out.append(t)
        for t in self.queue:
            if left.get(id(t), 0):
                left[id(t)] -= 1
                out.append(t)
        cur = self.queue[self.index] if 0 <= self.index < len(self.queue) else None
        self.queue = out
        self.index = next((k for k, t in enumerate(out) if t is cur), max(0, min(self.index, len(out) - 1)))
        self._refresh_queue()

    def cycle_repeat(self):
        self.repeat = {"off": "all", "all": "one", "one": "off"}[self.repeat]
        self._mode_buttons()
        self.status({"off": "Repeat off", "all": "Repeating the queue",
                     "one": "Repeating this song"}[self.repeat])

    def prev(self):
        if self.player.position() > 3 or self.index <= 0:
            self._seek_to(0)
        elif self.online:
            self.play_index(self.index - 1)
        else:       # offline: back to the last song that can play
            j = next((k for k in range(self.index - 1, -1, -1) if self._is_saved(self.queue[k])), None)
            self._seek_to(0) if j is None else self.play_index(j)

    def _seek_release(self, e=None):
        if self._loading or self._play_job:
            # seeking before the song has loaded: it starts from there
            dur = parse_dur((self.current or {}).get("duration"))
        else:
            dur = self.player.duration()
        if dur:
            self._seek_to(self.seek_var.get() / 100 * dur)
        self.seeking = False

    def _seek_to(self, sec):
        if self._loading or self._play_job:
            self._pending_seek = sec
        elif self.current and self.player.duration():
            self.player.seek(sec)
            self._fade_started = False
            self._drop_gapless()
            self.root.after(300, self._presence)

    def _tick(self):
        # Two updates a second keeps CPU near zero (four while lyrics are open).
        now = time.monotonic()
        step, self._last_tick = now - self._last_tick, now
        hidden = self._hidden()
        try:
            self._sleep_check()
            pos, dur = self.player.position(), self.player.duration()
            playing = bool(self.current) and bool(pos) and not self.player.paused
            if hidden:
                # Minimised: no drawing at all, only what keeps the music going
                # (gapless / crossfade into the next song, counting plays, scrobbles).
                self._tick_audio(pos, dur, playing, step)
                return
            self.eq.step(playing)
            # the play/pause icon follows the player (media keys, mpv pausing on its own)
            if self.current and not (self._loading or self._play_job):
                want = "play" if (self._ended or self.player.paused) else "pause"
                if self.play_btn.icon != want:
                    self._set_play("\u25b6" if want == "play" else "\u2016")
            p, d = fmt(pos), fmt(dur)
            if p != self.pos_lbl.cget("text"):  # skip redraws when nothing changed
                self.pos_lbl.config(text=p)
            if d != self.dur_lbl.cget("text"):
                self.dur_lbl.config(text=d)
            if dur and not self.seeking:
                self.seek_var.set(pos / dur * 100)
            if self.npf_open:
                txt = f"{p}  /  {d}"
                if txt != self.npf_time.cget("text"):
                    self.npf_time.config(text=txt)
            self._tick_audio(pos, dur, playing, step)
            if self.lyr and self._lyrics_wanted():
                self._lyrics_follow(pos)
        except Exception:
            pass
        finally:
            self.root.after(1000 if hidden else 250 if self._lyrics_wanted() else 500, self._tick)

    def _tick_audio(self, pos, dur, playing, step):
        # 30 seconds in (or most of a short song) counts as a play.
        if self.current and not self.counted and pos and (
                pos > 30 or (dur and pos > dur * 0.6)):
            self.counted = True
            self.taste.played(self.current)
        if playing:
            self._listen += min(step, 2.0)
            if self._lfm_on and not self._scrobbled and \
                    lastfm.should_scrobble(self._listen, dur):
                self._scrobbled = True
                self.run_bg(lastfm.scrobble, (self.current, self._started_at, dur),
                            fail=lambda e: None)
        self._transition_check(pos, dur)

    def _hidden(self):
        """The window is minimised (or otherwise not on screen)."""
        try:
            return self.root.state() in ("iconic", "withdrawn") or not self.root.winfo_viewable()
        except tk.TclError:
            return False

    # ---------- Discord ----------
    def _presence(self):
        """The song changed, paused or jumped: tell the system's controls and Discord.
        Before the first song, the one Play would start is shown as paused: without it
        the system has nothing to send the media keys to."""
        up = self.current or (self.queue[0] if self.queue else None)
        if self.media:
            try:
                if up:
                    self.media.show(up, self.player.position(),
                                    self.player.duration() or parse_dur(up.get("duration")),
                                    not self._is_playing())
                else:
                    self.media.clear()
            except Exception:
                crashlog.log.exception("System media controls stopped working")
                self.media = None
        if not self.settings.get("discord", True) or not self.current:
            return self.presence.clear()
        try:
            self.presence.show(self.current, self.player.position(), self.player.duration(),
                               not self._is_playing())
        except Exception:
            pass

    # ---------- sleep timer ----------
    SLEEP_MINUTES = (15, 30, 45, 60)

    def set_sleep(self, minutes):
        """Pause after so many minutes, at the end of this song ("end"), or never (0)."""
        self.sleep = "end" if minutes == "end" else time.time() + minutes * 60 if minutes else 0
        if self.sleep == "end":
            self._drop_gapless()   # the next song may already be lined up inside mpv
        self.npf_sleep.set_on(bool(self.sleep))
        self.status("Music stops after this song" if self.sleep == "end" else
                    f"Music stops in {minutes} minutes" if self.sleep else "Sleep timer off")

    def _sleep_acts(self):
        acts = [(f"{m} minutes", lambda m=m: self.set_sleep(m)) for m in self.SLEEP_MINUTES]
        acts.append(("End of this song", lambda: self.set_sleep("end")))
        if self.sleep:
            left = "" if self.sleep == "end" else f" ({max(1, round((self.sleep - time.time()) / 60))} min left)"
            acts += [None, (f"Turn off{left}", lambda: self.set_sleep(0))]
        return acts

    def _sleep_check(self):
        """Time's up: pause, whatever the player is doing right now."""
        if not self.sleep or self.sleep == "end" or time.time() < self.sleep:
            return
        self._sleep_done()
        if self._loading or self._play_job:
            self._want_paused = True
            self._set_play("\u25b6")
        elif self.current and not self._ended and not self.player.paused:
            self.toggle()

    def _sleep_done(self):
        self.sleep = 0
        self.npf_sleep.set_on(False)
        self.status("Sleep timer: the music stopped. Good night")
