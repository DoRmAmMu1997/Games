"""Headless tests for the procedural audio in ``audio.py``, its recipes and its place in the game.

Nothing here listens to sound. The first half checks the shared synthesizer,
as in the other games. The second half checks this game's effects, its march
and when the window plays them.
"""

from __future__ import annotations

import array
import ast
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame
from table import load_dice, make_game, new_game
from window import WindowTestCase, click, press

import audio
import main
import settings
from audio import LIMIT, VOICES, MusicPlayer, Note, SoundBank, midi, render
from settings import MUSIC_LOOP_SECONDS, SFX_COOLDOWNS, SFX_RECIPES, march_notes

RATE = 22050


class FakeClock:
    """A settable stand-in for ``time.monotonic``."""

    def __init__(self) -> None:
        """Start the clock at zero seconds."""

        self.now = 0.0

    def __call__(self) -> float:
        """Return the current fake time."""

        return self.now


class RenderTests(unittest.TestCase):
    """The synthesizer produces full, bounded, repeatable buffers."""

    def test_length_matches_every_channel_layout(self) -> None:
        """Mono, stereo, 4, 6 and 8 channels each get one sample per channel per frame."""

        notes = [Note(440.0, 0.0, 0.04, "sine", 0.3, release=0.01)]
        # The note lasts 0.05 s: held for 0.04 s, then a release of 0.01 s.
        for channels in (1, 2, 4, 6, 8):
            with self.subTest(channels=channels):
                self.assertEqual(len(render(notes, RATE, channels)), round(0.05 * RATE) * channels)

    def test_channels_carry_the_same_samples(self) -> None:
        """Every channel of a frame holds the same value."""

        samples = render([Note(330.0, 0.0, 0.05, "triangle", 0.4)], RATE, 2)
        self.assertEqual(samples[0::2], samples[1::2])

    def test_explicit_total_sets_the_length(self) -> None:
        """``total`` fixes the length; a note still ringing at the end is cut off."""

        samples = render([Note(220.0, 0.0, 2.0, "sine", 0.3)], RATE, 1, total=0.5)
        self.assertEqual(len(samples), round(0.5 * RATE))

    def test_loud_stack_stays_below_full_scale(self) -> None:
        """Ten full-volume notes at once are squeezed under the limiter ceiling."""

        notes = [Note(110.0 * (index + 1), 0.0, 0.1, "square", 1.0) for index in range(10)]
        peak = max(abs(value) for value in render(notes, RATE, 1))
        self.assertLessEqual(peak, LIMIT * 32767)
        self.assertGreater(peak, 0.8 * 32767)

    def test_rendering_is_deterministic(self) -> None:
        """The same recipe, noise included, always renders the same samples."""

        notes = [Note(3000.0, 0.0, 0.05, "noise", 0.3), Note(midi(64), 0.01, 0.05, "pluck", 0.3, glide=-200.0)]
        self.assertEqual(render(notes, RATE, 2), render(list(notes), RATE, 2))

    def test_noise_differs_between_notes(self) -> None:
        """Two different noise notes do not share one random sequence."""

        first = render([Note(3000.0, 0.0, 0.05, "noise", 0.3)], RATE, 1)
        second = render([Note(3000.0, 0.0, 0.05, "noise", 0.31)], RATE, 1)
        self.assertNotEqual(first, second)

    def test_edges_are_faded_to_silence(self) -> None:
        """The first and last samples are near zero, so nothing clicks."""

        samples = render([Note(440.0, 0.0, 0.2, "square", 0.8, attack=0.0001)], RATE, 1, total=0.1)
        self.assertLess(abs(samples[0]), 300)
        self.assertLess(abs(samples[-1]), 300)

    def test_rests_and_silent_notes_add_nothing_but_time(self) -> None:
        """A rest still sets the length; the buffer stays silent."""

        samples = render([Note(0.0, 0.0, 0.1, "sine", 0.5), Note(440.0, 0.0, 0.1, "sine", 0.0)], RATE, 1)
        self.assertEqual(len(samples), round(0.15 * RATE))
        self.assertEqual(max(samples), 0)

    def test_short_note_is_released_from_its_current_level(self) -> None:
        """A note shorter than its attack still sounds and then fades out."""

        samples = render([Note(440.0, 0.0, 0.01, "sine", 0.5, attack=0.1, release=0.02)], RATE, 1)
        self.assertGreater(max(samples), 0)
        self.assertEqual(len(samples), round(0.03 * RATE))

    def test_empty_recipe_is_empty(self) -> None:
        """No notes means no samples."""

        self.assertEqual(len(render([], RATE, 2)), 0)

    def test_midi_reference_pitches(self) -> None:
        """MIDI 69 is A4 at 440 Hz and 12 steps up is one octave."""

        self.assertAlmostEqual(midi(69), 440.0)
        self.assertAlmostEqual(midi(81), 880.0)
        self.assertAlmostEqual(midi(60), 261.6256, places=3)


class MixerSetupTests(unittest.TestCase):
    """The mixer helpers ask for the shared format and reserve music channels."""

    def test_init_mixer_requests_the_shared_format(self) -> None:
        """``init_mixer`` pre-initialises 22050 Hz, 16-bit, stereo, 512 samples."""

        with mock.patch.object(pygame.mixer, "pre_init") as pre_init:
            audio.init_mixer()
        pre_init.assert_called_once_with(22050, -16, 2, 512)

    def test_init_mixer_ignores_mixer_errors(self) -> None:
        """A mixer error while configuring is swallowed, not raised."""

        with mock.patch.object(pygame.mixer, "pre_init", side_effect=pygame.error("no audio")):
            audio.init_mixer()

    def test_reserve_channels_keeps_music_channels(self) -> None:
        """After init: 16 channels open, the first ``music_channels`` reserved."""

        with (
            mock.patch.object(pygame.mixer, "get_init", return_value=(RATE, -16, 2)),
            mock.patch.object(pygame.mixer, "set_num_channels") as set_num,
            mock.patch.object(pygame.mixer, "set_reserved") as set_reserved,
        ):
            audio.reserve_channels(2)
        set_num.assert_called_once_with(16)
        set_reserved.assert_called_once_with(2)

    def test_reserve_channels_without_mixer_does_nothing(self) -> None:
        """No mixer: nothing is configured and nothing raises."""

        with (
            mock.patch.object(pygame.mixer, "get_init", return_value=None),
            mock.patch.object(pygame.mixer, "set_reserved") as set_reserved,
        ):
            audio.reserve_channels()
        set_reserved.assert_not_called()

    def test_reserve_channels_ignores_mixer_errors(self) -> None:
        """A mixer error while reserving is swallowed, not raised."""

        with (
            mock.patch.object(pygame.mixer, "get_init", return_value=(RATE, -16, 2)),
            mock.patch.object(pygame.mixer, "set_num_channels", side_effect=pygame.error("busy")),
        ):
            audio.reserve_channels()


class SoundBankTests(unittest.TestCase):
    """The bank builds sounds for the running mixer and plays them politely.

    "Politely" means: it honours each sound's cooldown, picks a pitch variant
    ("beep@2") only when one exists, stays quiet while muted or without a
    mixer, and ignores unknown names instead of raising.
    """

    RECIPES = {
        "beep": [Note(440.0, 0.0, 0.02, "sine", 0.3)],
        "beep@2": [Note(660.0, 0.0, 0.02, "sine", 0.3)],
        "tick": [Note(4000.0, 0.0, 0.01, "noise", 0.2)],
    }

    def setUp(self) -> None:
        """Start the dummy mixer and capture every channel the bank plays on."""

        pygame.mixer.init()
        self.addCleanup(pygame.mixer.quit)
        self.channel = mock.Mock()
        patcher = mock.patch.object(SoundBank, "_effect_channel", return_value=self.channel)
        self.effect_channel = patcher.start()
        self.addCleanup(patcher.stop)
        self.clock = FakeClock()
        self.bank = SoundBank(self.RECIPES, {"beep": 0.05}, clock=self.clock)

    def played(self) -> list[pygame.mixer.Sound]:
        """Return the sounds started on the captured channel, in order."""

        return [call.args[0] for call in self.channel.play.call_args_list]

    def test_bank_buffers_match_every_channel_layout(self) -> None:
        """Each built sound holds one 16-bit sample per channel per frame."""

        for channels in (1, 2, 4, 6, 8):
            with (
                self.subTest(channels=channels),
                mock.patch.object(pygame.mixer, "get_init", return_value=(RATE, -16, channels)),
                mock.patch.object(pygame.mixer, "Sound") as fake_sound,
            ):
                SoundBank({"beep": self.RECIPES["beep"]})
                # 0.07 s is the beep's 0.02 s plus the default release of 0.05
                # s, and a 16-bit sample takes 2 bytes.
                buffer = fake_sound.call_args.kwargs["buffer"]
                self.assertEqual(len(buffer), round(0.07 * RATE) * channels * 2)

    def test_play_uses_a_free_channel_at_the_given_volume(self) -> None:
        """``play`` asks for any free channel and clamps the volume to 0..1."""

        self.bank.play("beep", 1.7)
        self.effect_channel.assert_called_once_with()
        self.channel.set_volume.assert_called_once_with(1.0)
        self.assertEqual(self.played(), [self.bank.sounds["beep"]])

    def test_cooldown_drops_a_quick_repeat(self) -> None:
        """A repeat inside the cooldown is dropped; one after it plays."""

        self.bank.play("beep")
        # The beep's cooldown is 0.05 s: 0.02 s is too soon, 0.08 s is not.
        self.clock.now = 0.02
        self.bank.play("beep")
        self.clock.now = 0.08
        self.bank.play("beep")
        self.assertEqual(len(self.played()), 2)

    def test_names_without_cooldown_always_play(self) -> None:
        """A sound with no cooldown can repeat in the same instant."""

        self.bank.play("tick")
        self.bank.play("tick")
        self.assertEqual(len(self.played()), 2)

    def test_pitch_step_picks_a_variant_or_falls_back(self) -> None:
        """``pitch_step`` plays ``name@step`` when built, else the base sound."""

        self.bank.play("beep", pitch_step=2)
        self.clock.now = 1.0
        self.bank.play("beep", pitch_step=5)
        self.assertEqual(self.played(), [self.bank.sounds["beep@2"], self.bank.sounds["beep"]])

    def test_variants_share_their_base_cooldown(self) -> None:
        """A variant played right after its base sound is dropped too."""

        self.bank.play("beep")
        self.bank.play("beep", pitch_step=2)
        self.assertEqual(len(self.played()), 1)

    def test_mute_blocks_play(self) -> None:
        """Nothing plays while muted; unmuting restores playback."""

        self.bank.muted = True
        self.bank.play("tick")
        self.assertTrue(self.bank.muted)
        self.assertEqual(self.played(), [])
        self.bank.muted = False
        self.bank.play("tick")
        self.assertEqual(len(self.played()), 1)

    def test_unknown_name_is_silent(self) -> None:
        """An unknown sound name is ignored."""

        self.bank.play("nope")
        self.effect_channel.assert_not_called()

    def test_no_free_channel_is_silent(self) -> None:
        """When no channel is free the sound is skipped without error."""

        self.effect_channel.return_value = None
        self.bank.play("tick")
        self.assertEqual(self.played(), [])

    def test_bank_is_disabled_without_a_mixer(self) -> None:
        """No mixer: the bank is disabled, empty and silent."""

        with mock.patch.object(pygame.mixer, "get_init", return_value=None):
            bank = SoundBank(self.RECIPES)
        bank.play("beep")
        self.assertFalse(bank.enabled)
        self.assertEqual(bank.sounds, {})
        self.effect_channel.assert_not_called()

    def test_bank_is_disabled_when_a_sound_fails_to_build(self) -> None:
        """A mixer error while building disables the whole bank."""

        with mock.patch.object(pygame.mixer, "Sound", side_effect=pygame.error("broken")):
            bank = SoundBank(self.RECIPES)
        self.assertFalse(bank.enabled)
        self.assertEqual(bank.sounds, {})


class EffectChannelTests(unittest.TestCase):
    """Effects never take the reserved music channel, and muting silences them at once.

    pygame's ``find_channel`` ignores reserved channels (it can return the
    music channel when it is the only one free, or steal it as the longest
    playing when every channel is busy), so the bank picks channels itself.
    These tests use the real dummy mixer, with long silent sounds standing in
    for the music and for effects already playing.
    """

    def setUp(self) -> None:
        """Start the dummy mixer with 16 channels, the first one reserved for music."""

        pygame.mixer.init()
        self.addCleanup(pygame.mixer.quit)
        audio.reserve_channels(1)
        # Ten seconds of silence in stereo (two samples per instant), long
        # enough to keep a channel busy for the whole test.
        self.long = pygame.mixer.Sound(buffer=array.array("h", [0] * RATE * 2 * 10).tobytes())
        self.music = pygame.mixer.Channel(0)
        self.music.play(self.long, loops=-1)
        self.bank = SoundBank({"beep": [Note(440.0, 0.0, 0.05, "sine", 0.3)]})

    def effect_channels(self) -> list[pygame.mixer.Channel]:
        """Return every channel the bank may use for effects."""

        return [pygame.mixer.Channel(index) for index in range(1, pygame.mixer.get_num_channels())]

    def test_a_busy_mixer_never_steals_the_music_channel(self) -> None:
        """With every effect channel busy, a new effect replaces an effect, not the music."""

        for channel in self.effect_channels():
            channel.play(self.long)
        self.bank.play("beep")
        self.assertIs(self.music.get_sound(), self.long)
        self.assertIn(self.bank.sounds["beep"], [channel.get_sound() for channel in self.effect_channels()])

    def test_an_idle_music_channel_is_still_not_used_for_effects(self) -> None:
        """Even when the reserved channel is the only idle one, effects stay off it."""

        self.music.stop()
        for channel in self.effect_channels():
            channel.play(self.long)
        self.bank.play("beep")
        self.assertFalse(self.music.get_busy())

    def test_muting_stops_effects_already_playing_but_not_the_music(self) -> None:
        """Switching sound off silences a jingle mid-play; the music player handles its own channel."""

        self.bank.play("beep")
        self.assertTrue(any(channel.get_busy() for channel in self.effect_channels()))
        self.bank.muted = True
        self.assertFalse(any(channel.get_busy() for channel in self.effect_channels()))
        self.assertTrue(self.music.get_busy())


class ImportTests(unittest.TestCase):
    """The audio core can be imported without loading pygame."""

    def test_pygame_is_only_imported_inside_functions(self) -> None:
        """No top-level statement of ``audio.py`` imports pygame.

        settings.py imports ``Note`` and ``midi`` from the core, and the
        pygame-free rules engine imports settings, so the core must not pull
        pygame in at import time.
        """

        tree = ast.parse(Path(audio.__file__).read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Import):
                self.assertNotIn("pygame", [alias.name.split(".")[0] for alias in node.names])
            if isinstance(node, ast.ImportFrom):
                self.assertNotEqual((node.module or "").split(".")[0], "pygame")



class MusicPlayerTests(unittest.TestCase):
    """The music player renders its loop once and drives one reserved channel."""

    NOTES = [Note(220.0, 0.0, 0.1, "sine", 0.2), Note(330.0, 0.05, 0.1, "triangle", 0.2)]

    def setUp(self) -> None:
        """Start the dummy mixer and capture the music channel."""

        pygame.mixer.init()
        self.addCleanup(pygame.mixer.quit)
        self.channel = mock.Mock()
        patcher = mock.patch.object(pygame.mixer, "Channel", return_value=self.channel)
        self.channel_factory = patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, threaded: bool = False) -> MusicPlayer:
        """Build a short 0.25 s loop on reserved channel 1."""

        return MusicPlayer(lambda: list(self.NOTES), 0.25, 0.2, threaded=threaded, channel=1)

    def test_start_plays_the_loop_forever_on_its_channel(self) -> None:
        """``start`` loops the track on its channel at its volume, with the fade-in."""

        player = self.make()
        self.assertTrue(player.is_ready)
        player.start(300)
        self.channel_factory.assert_called_with(1)
        self.channel.set_volume.assert_called_once_with(0.2)
        sound = self.channel.play.call_args.args[0]
        self.assertEqual(self.channel.play.call_args.kwargs, {"loops": -1, "fade_ms": 300})
        self.assertAlmostEqual(sound.get_length(), 0.25, places=3)
        player.update()
        self.assertEqual(self.channel.play.call_count, 1)

    def test_loop_is_rendered_exactly_its_length(self) -> None:
        """The loop buffer is ``total`` seconds long for every channel layout."""

        for channels in (1, 2, 4, 6, 8):
            with (
                self.subTest(channels=channels),
                mock.patch.object(pygame.mixer, "get_init", return_value=(RATE, -16, channels)),
                mock.patch.object(pygame.mixer, "Sound") as fake_sound,
            ):
                self.make().update()
                self.assertEqual(len(fake_sound.call_args.kwargs["buffer"]), round(0.25 * RATE) * channels * 2)

    def test_stop_fades_or_cuts(self) -> None:
        """``stop`` fades out over the given time, or stops at once for 0."""

        player = self.make()
        player.start()
        player.stop(500)
        self.channel.fadeout.assert_called_once_with(500)
        player.start()
        player.stop()
        self.channel.stop.assert_called_once_with()
        player.stop()
        self.assertEqual(self.channel.stop.call_count, 1)

    def test_mute_stops_the_music_and_unmute_resumes_it(self) -> None:
        """Muting stops the channel at once; unmuting restarts a wanted track."""

        player = self.make()
        player.start()
        player.set_muted(True)
        self.channel.stop.assert_called_once_with()
        player.update()
        self.assertEqual(self.channel.play.call_count, 1)
        player.set_muted(False)
        self.assertEqual(self.channel.play.call_count, 2)

    def test_muted_player_does_not_start(self) -> None:
        """A track started while muted stays silent until unmuted."""

        player = self.make()
        player.set_muted(True)
        player.start()
        self.channel.play.assert_not_called()

    def test_threaded_render_plays_once_ready(self) -> None:
        """A daemon thread renders the loop; ``update`` starts it once it is done."""

        with mock.patch.object(audio.threading, "Thread") as thread_class:
            player = self.make(threaded=True)
        kwargs = thread_class.call_args.kwargs
        self.assertTrue(kwargs["daemon"])
        thread_class.return_value.start.assert_called_once_with()
        player.start()
        self.assertFalse(player.is_ready)
        self.channel.play.assert_not_called()
        # Do the thread's work here by hand, so that the test never waits.
        kwargs["target"](*kwargs["args"])
        self.assertTrue(player.is_ready)
        player.update()
        self.assertEqual(self.channel.play.call_count, 1)

    def test_player_is_disabled_without_a_mixer(self) -> None:
        """No mixer: no render, no thread, and every call is a no-op."""

        with (
            mock.patch.object(pygame.mixer, "get_init", return_value=None),
            mock.patch.object(audio.threading, "Thread") as thread_class,
        ):
            player = self.make(threaded=True)
            player.start()
            player.update()
            player.stop(100)
        self.assertFalse(player.enabled)
        thread_class.assert_not_called()
        self.channel_factory.assert_not_called()

    def test_sound_build_error_disables_the_player(self) -> None:
        """A mixer error while making the Sound disables the player quietly."""

        player = self.make()
        with mock.patch.object(pygame.mixer, "Sound", side_effect=pygame.error("broken")):
            player.start()
        self.assertFalse(player.enabled)
        self.channel.play.assert_not_called()



class RecipeTests(unittest.TestCase):
    """This game's own effects."""

    def kinds(self) -> set[str]:
        """Return every event that game.py can report."""

        source = (GAME_DIR / "game.py").read_text(encoding="utf-8")
        marks = {f"mark_{mark}" for mark in ("evasive", "answer", "gaffe", "silence", "wisdom")}
        return set(re.findall(r'_emit\("(\w+)"\)', source)) | marks

    def test_every_event_can_be_heard(self) -> None:
        """Each has a recipe of its own name. The end of the game has its jingle instead, and none is left over."""

        self.assertGreater(len(self.kinds()), 30)
        window = {"click", "win", "lose", *(name for name in SFX_RECIPES if name.startswith("hop"))}
        self.assertEqual(self.kinds() - {"game_over"}, set(SFX_RECIPES) - window)

    def test_recipes_are_well_formed_and_quiet_enough(self) -> None:
        """Known voices, nothing before the start, no longer than two seconds, and never near the limit."""

        for name, notes in SFX_RECIPES.items():
            with self.subTest(name):
                self.assertTrue(notes)
                self.assertTrue(all(note.voice in VOICES and note.start >= 0 and note.freq > 0 for note in notes))
                self.assertLessEqual(max(note.end for note in notes), 2.0)
                self.assertLess(max(abs(sample) for sample in render(notes, RATE, 1)) / 32767, 0.6)

    def test_a_knock_rings_for_as_long_as_it_is_told(self) -> None:
        """The latch of a briefcase is a tick, and a cymbal goes on for most of a second."""

        for ring in (0.02, 0.2, 0.8):
            with self.subTest(ring=ring):
                samples = render([settings.knock(0.0, 5000.0, 0.4, ring)], RATE, 1)
                heard = [place / RATE for place, sample in enumerate(samples) if abs(sample) > 0.02 * 32767]
                self.assertGreater(heard[-1], ring * 0.6)
                self.assertLess(heard[-1], ring + 0.05)

    def test_a_token_s_steps_climb(self) -> None:
        """A die moves it six spaces at most, and every step has its own pitch."""

        pitches = [SFX_RECIPES[f"hop@{step}"][0].freq for step in range(6)]
        self.assertEqual(pitches, sorted(set(pitches)))

    def test_the_dice_are_heard_while_they_tumble(self) -> None:
        """The last clack comes before the window lets the token walk."""

        self.assertLess(settings.DICE_LAND * 1000, settings.DICE_MS)

    def test_cooldowns_name_real_sounds(self) -> None:
        """A cooldown for a sound that does not exist would be a typo."""

        self.assertLessEqual(set(SFX_COOLDOWNS), set(SFX_RECIPES))


class MarchTests(unittest.TestCase):
    """The band."""

    def test_the_loop_is_as_long_as_its_bars(self) -> None:
        """24 bars of two beats at 104 beats a minute."""

        self.assertAlmostEqual(MUSIC_LOOP_SECONDS, len(settings.MARCH) * 2 * 60 / 104)
        for number, (chord, tune) in enumerate(settings.MARCH):
            with self.subTest(bar=number):
                self.assertIn(chord, settings.MARCH_CHORDS)
                self.assertTrue(all(0 <= at < 2 and at + length <= 2 for at, length, _pitch in tune))

    def test_every_note_fits_the_loop(self) -> None:
        """Nothing rings past the seam, where it would be cut off with a click."""

        notes = march_notes()
        self.assertGreater(len(notes), 300)
        self.assertGreaterEqual(min(note.start for note in notes), 0)
        self.assertLessEqual(max(note.end for note in notes), MUSIC_LOOP_SECONDS + 1e-6)

    def test_the_band_is_always_equally_drunk(self) -> None:
        """It strays from the beat, but the same way every time."""

        self.assertEqual(march_notes(), march_notes())
        beat = settings.MUSIC_BEAT_SECONDS
        tuba = [note.start for note in march_notes() if note.voice == "triangle"]
        astray = [abs(start - round(start / beat) * beat) for start in tuba]
        self.assertGreater(max(astray), 0.005)
        self.assertLessEqual(max(astray), settings.STUMBLE + 1e-9)


class ShellSoundTests(WindowTestCase):
    """When the window plays what."""

    def listen(self, app: main.LongGrassApp) -> list[str]:
        """Return a list that collects the names of all effects from now on."""

        heard: list[str] = []
        patcher = mock.patch.object(app.sounds, "play", lambda name, *_args, **_more: heard.append(name))
        patcher.start()
        self.addCleanup(patcher.stop)
        return heard

    def test_a_roll_is_heard_at_once_and_its_result_on_arrival(self) -> None:
        """First the dice, then the steps, and the scandal only when the token gets there. So does the news."""

        game = make_game()
        app = self.at_table(game)
        heard = self.listen(app)
        # Five steps from Parliament there is a scandal.
        load_dice(game, 5, 1)
        click(app, ("roll", ()))
        app._update(0)
        self.assertEqual([name for name in heard if name != "click"], ["roll"])
        # The dice come to rest, and the player picks the 5.
        app._update(settings.DICE_MS)
        click(app, ("choose_die", (0,)))
        # The engine knows of the scandal now, but nobody may hear or read about it yet.
        news = app._news_shown()
        app._update(0)
        self.assertEqual([name for name in heard if name != "click"], ["roll"])
        self.assertEqual(app._news_shown(), news)
        # A hop for every step, and then the news.
        while app._walking():
            app._update(16)
        app._update(16)
        self.assertEqual([name for name in heard if name != "click"], ["roll", *["hop"] * 5, "scandal"])
        self.assertIn("scandal", app._news_shown().kind)

    def test_skipping_ahead_is_quiet(self) -> None:
        """A token that jumps to its place does not rattle through all its steps."""

        app = self.at_table(make_game())
        app._send_token(0, 5)
        heard = self.listen(app)
        app._skip_ahead()
        self.assertEqual(heard, [])
        self.assertFalse(app._walking())

    def test_clicks_on_nothing_are_silent(self) -> None:
        """Only a button sounds like a stamp."""

        app = main.LongGrassApp(persist=False)
        heard = self.listen(app)
        app._handle_click((2, 2))
        self.assertEqual(heard, [])
        click(app, "shuffle")
        self.assertEqual(heard, ["click"])

    def test_sound_off_silences_effects_and_music(self) -> None:
        """At once, from the first frame of the next session, and back on with a click."""

        app = main.LongGrassApp()
        self.assertFalse(app.sounds.muted)
        press(app, pygame.K_m, mod=pygame.KMOD_CTRL)
        again = main.LongGrassApp()
        self.assertTrue(again.sounds.muted)
        with mock.patch.object(again.music, "set_muted") as music:
            press(again, pygame.K_m, mod=pygame.KMOD_CTRL)
        music.assert_called_once_with(False)
        self.assertFalse(again.sounds.muted)

    def test_the_game_ends_with_a_jingle(self) -> None:
        """A cheerful one if a human won or nobody was playing, and the band stops. It returns with the next game."""

        # Who wins, which seats are human, and what the band plays.
        for winner, humans, jingle in ((0, (0,), "win"), (1, (0,), "lose"), (1, (), "win")):
            with self.subTest(winner=winner, humans=humans):
                game = make_game(humans=humans)
                game.players[winner].months = 100
                app = self.at_table(game)
                heard = self.listen(app)
                with mock.patch.object(app.music, "stop") as stop:
                    app._finish()
                self.assertEqual(heard, [jingle])
                stop.assert_called_once_with(settings.MUSIC_GAME_OVER_FADE_MS)
                with mock.patch.object(app.music, "start") as start:
                    app._to_setup()
                start.assert_called_once_with(settings.MUSIC_FADE_IN_MS)

    def test_the_mixer_is_prepared_around_pygame(self) -> None:
        """The format is requested before pygame starts, and the music's channel reserved right after."""

        order: list[str] = []
        with mock.patch.object(main.audio, "init_mixer", lambda: order.append("format")), \
                mock.patch.object(main.pygame, "init", lambda: order.append("pygame")), \
                mock.patch.object(main.audio, "reserve_channels", lambda: order.append("channel")), \
                mock.patch.object(main, "LongGrassApp"), mock.patch.object(main.pygame, "quit"):
            main.main()
        self.assertEqual(order, ["format", "pygame", "channel"])

    def test_a_whole_election_sounds_like_one(self) -> None:
        """The drum roll starts with the count."""

        app = main.LongGrassApp(persist=False)
        game = new_game()
        app.start_game(game)
        heard = self.listen(app)
        while game.awaiting == "draft":
            game.pick_lobby(game.deals[game.actor()][0])
        app._update(0)
        self.assertEqual(heard, ["lobby", "election"])


if __name__ == "__main__":
    unittest.main()
