"""The listener with a sound that can be read without a speech model: speech without a pause (a TV), OpenView called by
name in the middle of it, a long dictation, and OpenView's own voice that starts while somebody is talking."""
import json
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tandem import voice  # noqa: E402
from tandem.speech import Heard, Word  # noqa: E402
from tandem.voice import CALL, CHUNK, NOISY, OTHER, PIECE, SR, TAIL, Listener, Mic, called_for, from_name, gap, stops, strip_wake  # noqa: E402

VOC: dict[str, int] = {}
SILENCE = np.zeros(CHUNK, np.float32)


def say(text: str, chunks: int = 9, db: float = 0.0) -> list:
    """Sound in which every word is told by how much quieter the second half of its chunks is; between two words it is quieter.
    db: how much louder than usual."""
    out, half, loud = [], CHUNK // 2, 0.3 * 10 ** (db / 20)
    for w in text.split():
        i = VOC.setdefault(w, len(VOC) + 1)
        out += [np.repeat(np.float32([loud, loud * i / 4000]), half)] * chunks + [np.repeat(np.float32([loud / 3, 0]), half)]
    return out


def pause(seconds: float) -> list:
    return [SILENCE] * int(seconds * SR / CHUNK)


class ReadingSTT:
    """Reads what say() has made, and when each word began. A word of which less than half is there is lost."""
    stop = 0.9                   # how sure it is of a "stop"

    def __init__(self):
        self.given = []          # seconds of sound for every reading

    def hear(self, audio, name=True):
        self.given.append(len(audio) / SR)
        words, last, n = [], None, 0
        for at, c in enumerate([*audio.reshape(-1, CHUNK), SILENCE]):
            i = round(float(c[-1] / c[0]) * 4000) if c[0] else 0
            if i == last:
                n += 1
                continue
            if last and n >= 5:
                words.append(Word(next(w for w, k in VOC.items() if k == last), self.stop, (at - n) * CHUNK / SR))
            last, n = i, 1
        return self.heard(words)

    def heard(self, words):
        """Like the real one: where the name is, and the words without it."""
        text = " ".join(w.text for w in words)
        k = next((k for k in range(len(words) - 1, -1, -1) if words[k].text.strip(".,!?").lower() == "openview"), None)
        if k is None:
            return Heard(text, words=words)
        return Heard(text, 1.0, words[k].at, words[k].at + 9 * CHUNK / SR, words[:k] + words[k + 1:])


class FakeVAD:
    def reset(self): pass
    def prob(self, chunk): return 1.0 if float(np.abs(chunk).mean()) > 0.003 else 0.0


def listen(chunks, wanted=lambda text: False, stt=None, noisy=lambda: False, **kw):
    """Everything the listener says about this sound. A function among the chunks is called with the listener at that moment."""
    clock = types.SimpleNamespace(t=1000.0)
    stt = stt or ReadingSTT()

    def unbroken(chs):
        for c in chs:
            if callable(c):
                c(li)
                continue
            clock.t += CHUNK / SR
            yield clock.t, c
    with mock.patch.object(voice, "StreamingVAD", FakeVAD), \
            mock.patch.object(voice, "time", types.SimpleNamespace(time=lambda: clock.t, sleep=lambda s: None)), \
            mock.patch.object(Listener, "_unbroken", staticmethod(unbroken)):
        li = Listener(ListMic(chunks), stt=stt, **kw)
        li.wanted, li.noisy = wanted, noisy
        li.run()
    out = []
    while not li.events.empty():
        out.append(li.events.get())
    return out, stt, li


class ListMic(Mic):
    def __init__(self, chunks):
        super().__init__()
        self.list = chunks

    def chunks(self):
        yield from self.list


TV = ("and now the weather for the coming days in the north there will be rain while the south stays dry with "
      "temperatures around twenty degrees later in the week the wind turns and brings colder air from the sea ") * 6


def kinds(ev):
    return [e.kind for e in ev]


def finals(ev):
    return [e.text for e in ev if e.kind == "final"]


class EndlessTalkTest(unittest.TestCase):
    def test_a_tv_is_read_once_and_then_only_listened_through(self):
        ev, stt, li = listen(say(TV) + pause(2))
        self.assertGreater(len(say(TV)) * CHUNK / SR, 60)
        self.assertEqual(kinds(ev).count("start"), 1)
        self.assertEqual(kinds(ev).count("final"), 1)                       # so that a paused task goes on, after 10 s and not after minutes
        last = [e for e in ev if e.kind == "final"][-1]
        self.assertTrue(last.more)
        self.assertLess(last.t - 1000, OTHER + 1)
        self.assertLess(max(stt.given), OTHER + 0.1)                        # nothing is read again and again as it grows
        self.assertLessEqual(max(stt.given[-10:]), TAIL + 0.1)
        self.assertFalse(li.speaking)

    def test_in_a_noisy_room_it_is_given_up_sooner_but_not_a_stop(self):
        ev, stt, _ = listen(say(TV) + pause(2), noisy=lambda: True)
        self.assertEqual((kinds(ev).count("start"), kinds(ev).count("final")), (1, 1))
        self.assertLess(next(e.t for e in ev if e.kind == "final") - 1000, NOISY + 1)
        self.assertEqual(finals(listen(say("stop") + pause(2), noisy=lambda: True)[0]), ["stop"])
        self.assertEqual(finals(listen(say("no the other one please") + pause(2), noisy=lambda: True)[0]), ["no the other one please"])
        words = " ".join(f"thing{i}" for i in range(60))
        self.assertEqual(finals(listen(say("OpenView, write " + words) + pause(2), noisy=lambda: True)[0]), ["OpenView, write " + words])
        self.assertEqual(finals(listen(say("no, take " + words) + pause(2), noisy=lambda: True, wanted=lambda t: t.startswith("no, take"))[0]), ["no, take " + words])

    def test_no_word_is_lost_or_said_twice_where_a_long_dictation_is_cut(self):
        words = " ".join(f"word{i}" for i in range(200))
        ev, stt, _ = listen(say("OpenView, write this down: " + words) + pause(2))
        self.assertGreater(200 * 10 * CHUNK / SR, 3 * PIECE)
        self.assertEqual(finals(ev), ["OpenView, write this down: " + words])
        self.assertLess(max(stt.given), PIECE + 0.1)
        self.assertTrue(all(e.text.startswith("OpenView,") for e in ev if e.kind == "partial"))    # also shown as one text

    def test_a_long_answer_without_the_name_is_kept_while_openview_waits_for_one(self):
        words = " ".join(f"answer{i}" for i in range(120))
        self.assertEqual(finals(listen(say(words) + pause(2), wanted=lambda text: True)[0]), [words])
        self.assertNotEqual(finals(listen(say(words) + pause(2), wanted=lambda text: False)[0]), [words])

    def test_the_cut_is_in_a_quiet_moment(self):
        loud, quiet = np.full(CHUNK, 0.3, np.float32), np.full(CHUNK, 0.01, np.float32)
        buf = [loud] * 550 + [quiet] * 5 + [loud] * 70
        self.assertEqual(gap(buf), 552)
        self.assertLessEqual(gap([loud] * 20), 20)


class CalledInTheMiddleTest(unittest.TestCase):
    """A video plays and is heard by the microphone: there is no pause, and the name comes in the middle."""

    def test_stop_and_plain_commands(self):
        for said, want in (("OpenView, stop.", "stop"), ("OpenView, scroll down.", "scroll down."), ("OpenView, pause.", "pause.")):
            ev, _, _ = listen(say(TV[:900]) + say(said) + say(TV[:500]) + pause(2))
            self.assertEqual(kinds(ev).count("start"), 2, said)
            f = finals(ev)
            self.assertEqual(len(f), 2, f)
            self.assertEqual(strip_wake(f[1]), (True, want))
            at = next(e.t for e in ev if e.kind == "final" and e.text == f[1])
            end = 1000 + (len(say(TV[:900])) + len(say(said))) * CHUNK / SR
            self.assertLess(at - end, 2.1, said)

    def test_a_task_ends_where_the_next_sentence_begins(self):
        ev, _, _ = listen(say(TV[:900]) + say("OpenView, open the mail and read the newest one.") + say("And now the sports " + TV[:700]) + pause(2))
        self.assertEqual(finals(ev)[1:], ["OpenView, open the mail and read the newest one."])
        self.assertTrue([e for e in ev if e.kind == "final"][-1].more)

    def test_a_task_ends_with_a_pause_too(self):
        ev, _, _ = listen(say(TV[:900]) + say("OpenView, open the mail and read the newest one") + pause(2))
        self.assertEqual(finals(ev)[1:], ["OpenView, open the mail and read the newest one"])

    def test_without_any_end_it_counts_what_came_in_ten_seconds(self):
        ev, _, li = listen(say(TV[:900]) + say("OpenView, open the mail") + say(TV) + pause(2))
        self.assertEqual(len(finals(ev)), 2)
        self.assertTrue(finals(ev)[1].startswith("OpenView, open the mail and now the weather"))
        self.assertLess(len(finals(ev)[1].split()), 60)
        self.assertFalse(li.speaking)

    def test_only_the_name_calls(self):
        self.assertEqual(from_name("we had an open view of the sea and it was fine"), ("", ""))
        self.assertEqual(from_name("they worked in tandem with us"), ("", ""))
        self.assertEqual(from_name("and rain tomorrow. OpenView, stop."), ("and rain tomorrow.", "OpenView, stop."))
        self.assertEqual(from_name("and rain tomorrow, open view, stop."), ("and rain tomorrow,", "OpenView, stop."))
        self.assertEqual(from_name("OpenView, wait. OpenView, go on"), ("OpenView, wait.", "OpenView, go on"))

    def test_which_words_are_for_openview_when_a_tv_is_as_loud(self):
        for said in ("", "open the calculator", "yes", "yes but only", "no the", "wait until the download", "close the", "volume up and the next guest", "scroll down", "stop", "stop the"):
            self.assertIsNone(called_for(said), said)                               # more may come
        self.assertEqual(called_for("stop the new president said"), "stop")
        self.assertEqual(called_for("stop", same=0.6), "stop")
        self.assertEqual(called_for("volume up. And the"), "volume up.")
        self.assertEqual(called_for("scroll down", same=0.4), "scroll down")
        self.assertEqual(called_for("paste the address into the form the president said that", late=True), "paste the address into the form the president said that")
        self.assertEqual(called_for("Yes. But only two tickets. And now the news"), "Yes. But only two tickets.")
        self.assertEqual(called_for("Yes. And now the news"), "Yes.")
        self.assertNotEqual(called_for("yes the president said that he", late=True), "yes")      # nobody can know that it was a yes
        self.assertEqual(called_for("", late=True, same=11), "")

    def test_what_is_a_stop(self):
        for said in ("stop.", "stop it now", "Stop, that is wrong", "cancel that", "stop the president", "abort", "stop working", "stop playing"):
            self.assertTrue(stops(said, all_said=True), said)
        for said in ("stop the music", "stop this song now", "stop my video", "stop using the blue one", "stop playing the game music", "open the mail", "don't stop", ""):
            self.assertIs(stops(said, all_said=True), False, said)
        for said in ("stop", "stop the", "stop my", "stop playing"):
            self.assertIsNone(stops(said), said)

    def test_the_name_after_a_filler(self):
        for t in ("Um, OpenView, open the mail", "So, OpenView, open the mail", "Okay, um, OpenView. open the mail", "hello OpenView open the mail"):
            self.assertEqual(strip_wake(t), (True, "open the mail"), t)
        self.assertFalse(strip_wake("I told you about OpenView, open the mail")[0])


class EarlyStopTest(unittest.TestCase):
    """"Stop" has to count at once, also while somebody is still speaking. But the beginning of another word may look like it."""
    class Guesses(ReadingSTT):
        """Takes the first moment of a word behind the name for "stop", and is not sure of it."""
        def heard(self, words):
            if words and words[-1].text == "OpenView,":
                words = [*words, Word("stop.", 0.3, words[-1].at + 9 * CHUNK / SR)]
            return super().heard(words)

    def test_half_a_scroll_is_no_stop(self):
        for said in ("OpenView, scroll down.", "OpenView, what is the phone number on this page?", "OpenView, make it bigger"):
            for before, after in (([], pause(2)), (say(TV[:900]), say("And now the sports " + TV[:300]) + pause(2))):
                ev, _, _ = listen(before + say(said) + after, stt=self.Guesses())
                self.assertTrue(finals(ev)[-1].startswith(said), (said, finals(ev)))
                self.assertFalse([e.text for e in ev if "stop" in e.text], said)

    def when(self, said, after, before=(), stt=None):
        """Seconds from the end of the word itself until somebody is told."""
        ev, _, _ = listen([*before, *say(said), *after], stt=stt or ReadingSTT())
        first = next(e for e in ev if e.kind in ("partial", "final") and voice.STOP.match(strip_wake(e.text)[1]))
        return first.t - 1000 - (len(before) + len(say(said.split("stop")[0] + "stop"))) * CHUNK / SR

    def test_a_real_stop_counts_at_once(self):
        self.assertLess(self.when("OpenView, stop.", pause(2)), 0.15)
        self.assertLess(self.when("stop", pause(2)), 0.35)                                  # over before anything was read: the short pause ends it
        self.assertLess(self.when("OpenView, stop it now please, that is the wrong file", pause(2)), 0.3)
        self.assertLess(self.when("OpenView, stop.", say(TV[:600]) + pause(2), say(TV[:900])), 2.5)                # with a TV: when the name is found

    def test_one_it_is_not_sure_of_is_looked_at_again(self):
        unsure = type("Unsure", (ReadingSTT, ), {"stop": 0.4})
        self.assertLess(self.when("OpenView, stop it now please, that is the wrong file", pause(2), stt=unsure()), 0.6)     # still there a moment later: it counts
        self.assertLess(self.when("OpenView, stop.", pause(2), stt=unsure()), 0.4)                                  # quiet: at the latest when the short pause is over
        ev, _, _ = listen(say(TV[:900]) + say("OpenView, stop.") + say(TV[:500]) + pause(2), stt=unsure())
        self.assertEqual(strip_wake(finals(ev)[1]), (True, "stop"))

    def test_a_cancel_has_no_measure_of_its_own_and_counts_the_second_time(self):
        ev, _, _ = listen(say("OpenView,") + say("cancel", 30) + say("that now please it was wrong") + pause(2))
        first = next(e for e in ev if e.kind == "partial" and "cancel" in e.text)
        self.assertLess(first.t - 1000 - 10 * CHUNK / SR, 0.9)


class OverATvTest(unittest.TestCase):
    """22 December 2026: with a TV on, "yes but only two tickets" was taken as "yes", and "open the text editor and write ..." as "open the
    text editor": the words were cut off as soon as their beginning alone made sense."""
    SAID = ("yes but only two tickets", "don't delete the old ones", "no the other one", "paste the address into the form", "click the second link",
            "open the text editor and write a poem about the sea", "wait until the download is finished", "stop the music", "scroll down", "what time is it?",
            "volume up", "continue with the second chapter", "write hello in the first box and send it")

    def over(self, said, db, shift=0, noisy=True, before=TV[:230], after=TV[TV.index("later"):330]):
        """The final for OpenView, and how long after its last word it came."""
        tv = say(before, db=db)[shift:]
        ev, _, li = listen(tv + say("OpenView, " + said) + say(after, db=db) + pause(2), noisy=lambda: noisy)
        f = next(e for e in ev if e.kind == "final" and strip_wake(e.text)[0])
        return strip_wake(f.text)[1], f.t - 1000 - (len(tv) + len(say("OpenView, " + said))) * CHUNK / SR, f, ev

    def test_a_quieter_tv_is_told_apart_by_its_loudness(self):
        for db in (-12, -9, -6):
            for said in self.SAID:
                for shift in (0, 7, 13, 22, 29):
                    got, late, f, _ = self.over(said, db, shift)
                    self.assertTrue(got.startswith(said), (said, got, db, shift))
                    self.assertLessEqual(len(got.split()) - len(said.split()), 1)       # a word of the TV that begins right behind the last one
                    self.assertTrue(f.more)
                    self.assertLess(late, 1.0, (said, db, shift))

    def test_and_in_a_room_where_nobody_knew_of_a_tv_yet(self):
        for said in self.SAID:
            got, late, _, _ = self.over(said, -12, noisy=False)             # longer than 10 s: it is only listened through by then
            self.assertTrue(got.startswith(said), got)
            self.assertLess(late, 1.0)

    def test_one_as_loud_as_the_person_cuts_nothing_off(self):
        for said in self.SAID:
            for shift in (0, 7, 13, 22):
                got, late, _, _ = self.over(said, 0, shift)
                self.assertTrue(got.startswith(said), (said, got))
                self.assertLess(late, CALL + 1)
                self.assertFalse(voice.YES.match(got), got)

    def test_and_ends_with_the_sentence(self):
        for said in self.SAID:
            got, late, _, _ = self.over(said + ".", 0, after="And now " + TV[TV.index("later"):330])
            self.assertEqual(got, said + ".")
            self.assertLess(late, 1.2)

    def test_stop(self):
        for db, soon in ((-12, 1.0), (-6, 1.0), (0, 0.9)):
            for shift in range(0, 32, 5):
                got, late, _, ev = self.over("stop", db, shift)
                self.assertTrue(stops(got, all_said=True), got)
                self.assertLess(late, soon, (db, shift))

    def test_the_tvs_first_word_is_not_kept_at_the_end(self):
        for tv in ("the", "and", "a", "but"):
            got, _, _, _ = self.over("stop", -3.2, after=" ".join([tv] * 2) + " " + TV[TV.index("later"):330])
            self.assertEqual(got.split()[0], "stop")

    def test_the_tv_is_off_but_the_room_still_counts_as_noisy(self):
        """Nothing but silence ends a sentence then, also when it has a full stop in the middle."""
        said = "OpenView, write a note. It says buy milk. And bread for tomorrow"
        ev, _, _ = listen(say(TV[:900]) + pause(5) + say(said) + pause(2), noisy=lambda: True)
        self.assertEqual(finals(ev)[-1], said)
        ev, _, _ = listen(say(said) + pause(2), noisy=lambda: True)
        self.assertEqual(finals(ev), [said])

    def test_a_tv_that_starts_while_somebody_speaks_to_openview(self):
        said = "OpenView, write a note. It says buy milk"
        ev, _, _ = listen(say(said) + say(TV, db=-12) + pause(2), noisy=lambda: True)
        self.assertTrue(finals(ev)[0].startswith("OpenView, write a note."))
        self.assertLess(next(e.t for e in ev if e.kind == "final") - 1000, CALL + 7)


class SpokenOfTest(unittest.TestCase):
    """The name in the middle of ordinary talk."""

    def test_openview_is_called_in_the_middle_of_talk_in_a_quiet_room(self):
        """22 December 2026: only heard when the talk had gone on for 10 s without a pause."""
        for said in ("stop", "stop that please", "wait", "yes"):
            ev, _, _ = listen(say("so I told him that he can come later OpenView, " + said) + pause(2))
            self.assertEqual(finals(ev), ["OpenView, " + said])
        ev, _, _ = listen(say("so he can come later. OpenView, write a note. It says that dinner is late") + pause(2))
        self.assertEqual(finals(ev), ["OpenView, write a note. It says that dinner is late"])
        for shift in range(0, 40, 9):                       # a TV that nobody knows of yet
            tv = say(TV[:100])[shift:]
            ev, _, _ = listen(tv + say("OpenView, stop.") + say(TV[TV.index("later"):330]) + pause(2))
            f = next(e for e in ev if e.kind == "final")
            self.assertEqual(f.text, "OpenView, stop")
            self.assertLess(f.t - 1000 - len(tv) * CHUNK / SR, 1.6)
            self.assertTrue(f.more)
            self.assertEqual([t for t in finals(ev)[1:] if "OpenView" in t], [])
        ev, _, _ = listen(say("so he can come later. OpenView, is the door closed?") + pause(2))
        self.assertEqual(finals(ev), ["OpenView, is the door closed?"])

    def test_and_spoken_of(self):
        for said in ("I showed him OpenView and he liked it", "this week OpenView is free for everybody", "my program is done. OpenView was fun to make",
                     "I wrote it with OpenView yesterday"):
            for noisy in (False, True):
                ev, _, _ = listen(say(said) + pause(2), noisy=lambda: noisy)
                if noisy and "yesterday" in said:
                    continue                                            # nobody can know: with a TV on every name in the talk is a call
                self.assertFalse([e.text for e in ev if e.kind == "final" and strip_wake(e.text)[0]], (said, noisy))
                self.assertEqual(kinds(ev)[-1], "final")
                self.assertEqual(kinds(ev).count("final"), 1)


class AlwaysAnEndTest(unittest.TestCase):
    def test_the_microphone_breaks_off_in_the_middle_of_a_sentence(self):
        """22 December 2026: the task stood still for 120 s and then ended."""
        for before in ([], say(TV[:900])):
            ev, _, li = listen(before + say("OpenView, open the newest letter from the") + [np.zeros(0, np.float32)] + pause(1) + say("OpenView, scroll down") + pause(1))
            self.assertEqual(finals(ev)[-2:], ["", "OpenView, scroll down"])
            self.assertFalse(li.speaking)

    def test_openview_speaks_into_somebodys_words(self):
        ev, _, li = listen(say("are you coming to dinner today") + [lambda li: li.mute(3)] + say("or tomorrow maybe") + pause(1))
        self.assertEqual(kinds(ev)[0], "start")
        self.assertEqual((ev[-1].kind, ev[-1].text), ("final", ""))           # a task that was paused goes on
        self.assertFalse(li.speaking)

    def test_what_was_heard_before_openview_spoke_counts(self):
        """The words waited to be read (that takes up to a second) when OpenView began to speak: they were dropped."""
        ev = []

        class Slow(Listener):
            pass
        li = Slow.__new__(Slow)
        li.barge_in, li.muted_from, li.muted_until = False, 0.0, 0.0
        with mock.patch.object(voice, "time", types.SimpleNamespace(time=lambda: 50.0)):
            li.mute(2)
        self.assertEqual((li.muted_from, li.muted_until), (50.0, 52.0))
        with mock.patch.object(voice, "time", types.SimpleNamespace(time=lambda: 51.0)):
            li.mute(3)                                                          # the next sentence: one stretch
        self.assertEqual((li.muted_from, li.muted_until), (50.0, 54.0))
        with mock.patch.object(voice, "time", types.SimpleNamespace(time=lambda: 60.0)):
            li.mute(1)
        self.assertEqual((li.muted_from, li.muted_until), (60.0, 61.0))
        self.assertEqual(ev, [])

    def test_the_microphone_ends_in_the_middle_of_a_sentence(self):
        ev, _, li = listen(say("OpenView, open the"))
        self.assertEqual((ev[-1].kind, ev[-1].text), ("final", ""))
        self.assertFalse(li.speaking)

    def test_one_failed_reading_does_not_make_it_deaf(self):
        class Breaks(ReadingSTT):
            def hear(self, audio, name=True):
                if not self.given:
                    self.given.append(0)
                    raise RuntimeError("out of memory")
                return super().hear(audio)
        with mock.patch.object(sys, "stderr"):
            ev, _, _ = listen(say("OpenView, stop.") + pause(2) + say("OpenView, scroll down.") + pause(2), stt=Breaks())
        self.assertEqual(finals(ev)[-1], "OpenView, scroll down.")


class PoliteTest(unittest.TestCase):
    def speaker(self, **kw):
        s = voice.Speaker.__new__(voice.Speaker)
        s.listener, s.hush = types.SimpleNamespace(**kw), voice.threading.Event()
        return s

    def waited(self, s, until=lambda t: False):
        clock = types.SimpleNamespace(t=0.0)

        def sleep(x):
            clock.t += x
            if until(clock.t):
                s.listener.speaking = False
        with mock.patch.object(voice, "time", types.SimpleNamespace(time=lambda: clock.t, sleep=sleep)):
            s._polite()
        return clock.t

    def test_openview_does_not_talk_into_somebodys_words(self):
        self.assertEqual(self.waited(self.speaker(speaking=False, mine=False)), 0)
        self.assertAlmostEqual(self.waited(self.speaker(speaking=True, mine=False)), 1.5, delta=0.1)      # a TV: only a moment
        self.assertAlmostEqual(self.waited(self.speaker(speaking=True, mine=True), lambda t: t > 6), 6, delta=0.1)
        s = self.speaker(speaking=True, mine=True)
        s.hush.set()
        self.assertEqual(self.waited(s), 0)
        self.assertEqual(self.waited(self.speaker()), 0)                      # the phone's or a test's listener


class AfterOtherTalkTest(unittest.TestCase):
    """Two sentences to a guest, or a TV that was on a moment ago: the room counts as noisy, but it is quiet when somebody turns to OpenView."""
    ASKED = "OpenView, delete the old photos. But keep the ones from Lisbon"

    def said(self, chunks, **how):
        return [x for x in finals(listen(chunks + pause(2), **how)[0]) if strip_wake(x)[0]]

    def test_a_request_of_two_sentences_stays_whole(self):
        for s in (0.7, 1.5, 3.5):
            before = say("yes I will ask the computer just a moment please wait") + pause(s)
            self.assertEqual(self.said(before + say(self.ASKED), noisy=lambda: True), [self.ASKED])

    def test_a_long_one_too(self):
        text = "OpenView, write this down. " + " ".join(f"noisy{i}{'.' if i % 8 == 7 else ''}" for i in range(80)) + " end"
        sound = []
        for part in text.split(". "):
            sound += say(part + ("." if not part.endswith("end") else "")) + pause(0.3)
        self.assertEqual(self.said(pause(1) + sound, noisy=lambda: True), [text])

    def test_the_name_said_again(self):
        for text in ("OpenView, write a post about OpenView.", "OpenView, tell Anna that OpenView is ready."):
            self.assertEqual(self.said(say(text), noisy=lambda: True), [text])

    def test_a_tv_behind_it_still_gets_no_say(self):
        text = "OpenView, open the report."
        got = self.said(say(text) + say(TV), noisy=lambda: True)
        self.assertEqual(got[:1], [text])

    def test_cancel_the_meeting_stops_nothing(self):
        for text, want in (("cancel the meeting with Tom on Friday", False), ("cancel my order", False), ("cancel", True), ("cancel the task", True), ("cancel that", True)):
            self.assertEqual(bool(stops(text, True)), want, text)

    def test_a_yes_that_goes_on(self):
        for s in (0.2, 0.35, 0.5):
            self.assertEqual(finals(listen(say("yes") + pause(s) + say("but only two tickets") + pause(2), wanted=lambda t: True)[0]), ["yes but only two tickets"])


class PauseTest(unittest.TestCase):
    def test_how_long_a_silence_ends_the_sentence(self):
        quick, usual, long = voice.QUICK_PAUSE, voice.PAUSE, voice.LONG_PAUSE
        for text, want in (("OpenView, scroll down.", quick), ("OpenView, stop.", quick), ("Yes, do it.", usual), ("No.", quick), ("OpenView, open the report.", usual),
                           ("OpenView, what does this say?", usual), ("", usual), ("So I told him", usual),
                           ("OpenView, send the report to", long), ("OpenView, write a note that says.", long), ("OpenView, tell me about", long), ("OpenView, rename this file and", long),
                           # 22 December 2026: "OpenView, ... what is the phone number?" was cut after the name, and "Yes?" talked into the question
                           ("OpenView.", long), ("Hey OpenView", long)):
            self.assertEqual(voice.pause_needed(text), want, text)

    def test_a_pause_after_the_name_keeps_the_sentence_whole(self):
        ev, _, _ = listen(say("OpenView,") + pause(0.9) + say("open the report") + pause(2))
        self.assertEqual(finals(ev), ["OpenView, open the report"])


class KeptPhraseTest(unittest.TestCase):
    """"On it." at the start of every task: made once, then played from the disk."""

    def speaker(self, folder):
        class Proc:
            asked = []
            stdin = stdout = property(lambda s: s)
            flush = poll = lambda s: None

            def write(s, line):
                s.asked.append(json.loads(line))

            def readline(s):
                r = s.asked[-1]
                with wave.open(r["out"], "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
                    w.writeframes(bytes(2 * 12000))
                return json.dumps({"id": r["id"], "ok": True, "seconds": 0.4, "audio_s": 0.5})
        sp = voice.Speaker.__new__(voice.Speaker)
        sp.listener = types.SimpleNamespace(speaking=False, mine=False, saying="", muted=[], mute=lambda s: sp.listener.muted.append(s))
        sp.proc, sp.ready, sp.lock, sp.n, sp.last, sp.play_proc = Proc(), True, voice.threading.Lock(), 0, {}, None
        sp.hush, sp.voice, sp.speed, sp.proc.asked = voice.threading.Event(), "af_heart", 1.05, []
        played = []
        for p in (mock.patch.object(voice.osp, "data_dir", lambda: Path(folder)), mock.patch.object(voice.sys, "platform", "linux"),
                  mock.patch.object(voice.subprocess, "Popen", lambda cmd, **k: played.append(cmd[-1]) or types.SimpleNamespace(wait=lambda: None, poll=lambda: 0))):
            p.start()
            self.addCleanup(p.stop)
        return sp, played

    def test_made_once_then_from_the_disk(self):
        with tempfile.TemporaryDirectory() as d:
            sp, played = self.speaker(d)
            self.assertEqual(sp._say("On it.")["audio_s"], 0.5)
            self.assertEqual(len(sp.proc.asked), 1)
            self.assertEqual(sp._say("On it.")["seconds"], 0.0)
            self.assertEqual((len(sp.proc.asked), len(played)), (1, 2))                    # the second time nobody was asked to make it
            self.assertEqual((sp.listener.muted, sp.listener.saying), ([0.9, 0.9], "On it."))      # and the microphone is deaf meanwhile, as before
            sp.voice = "bf_emma"
            sp._say("On it.")
            self.assertEqual(len(sp.proc.asked), 2)                                        # another voice, another sound
            sp.ready = False                                                               # the voice model still loads: the phrase does not wait for it
            self.assertEqual(sp._say("On it.")["seconds"], 0.0)

    def test_only_what_is_always_the_same_is_kept(self):
        with tempfile.TemporaryDirectory() as d:
            sp, _ = self.speaker(d)
            sp._say("Your PIN is 1234.")
            sp._say("The model is busy. I am waiting a moment and trying again.")          # in one piece, or half of it would be kept
            self.assertEqual([p.name for p in Path(d, "voice").iterdir()], ["af_heart-1.05-the-model-is-busy-i-am-waiting-a-moment-and-trying-again.wav"])

    def test_a_broken_sound_is_made_again(self):
        with tempfile.TemporaryDirectory() as d:
            sp, _ = self.speaker(d)
            Path(d, "voice").mkdir()
            sp._kept("Yes?").write_bytes(b"RIFF")
            self.assertEqual(sp._say("Yes?")["seconds"], 0.4)
            self.assertEqual(sp._say("Yes?")["seconds"], 0.0)

    def test_the_first_task_finds_it_ready(self):
        with tempfile.TemporaryDirectory() as d:
            sp, played = self.speaker(d)
            sp.ready, line = False, ['{"ready": true}']
            made = sp.proc.readline
            sp.proc.readline = lambda: line.pop() if line else made()
            sp._wait_ready()
            self.assertTrue(sp.ready and sp._kept("On it.").exists())
            self.assertEqual(played, [])


if __name__ == "__main__":
    unittest.main()
