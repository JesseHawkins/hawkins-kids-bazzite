#!/usr/bin/env python3
"""Starter LMMS projects for the kids' MIDI controller (Akai MPK Mini MK II).

Writes plain .mmp files to ansible/files/lmms/. Ansible copies them to ~/Documents/lmms/projects/ on each PC
(ansible/lmms.yml). Sounds come from the GeneralUser GS SoundFont that lmms.yml puts in
~/Documents/lmms/samples/soundfonts/. The projects open ready to play: no setup inside LMMS.

  python3 admin/make-lmms-projects.py
"""
import pathlib
from xml.sax.saxutils import quoteattr

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "ansible/files/lmms"
SF2 = "@HOME@/Documents/lmms/samples/soundfonts/GeneralUser-GS.sf2"  # lmms.yml swaps @HOME@ for each kid home

# MPK Mini MK II: set from the live capture (see docs/plan.md). 0 = any channel.
KEYS_CHANNEL = 0
PADS_CHANNEL = 0

ELDATA = (
    '<eldata fwet="0" ftype="0" fres="0.5" fcut="14000">'
    + "".join(
        '<%s lspd="0.1" ctlenvamt="0" lpdel="0" pdel="0" amt="0" hold="0.5" syncmode="0" userwavefile="" '
        'latt="0" sustain="0.5" lamt="0" lshp="0" lspd_denominator="4" lspd_numerator="4" x100="0" '
        'rel="0.1" dec="0.5" att="0"/>' % n
        for n in ("elvol", "elcut", "elres")
    )
    + "</eldata>"
)
CHORD = '<chordcreator chordrange="1" chord="0" chord-enabled="0"/>'
ARP = ('<arpeggiator arpdir="0" arpgate="100" arptime_denominator="4" syncmode="0" arp-enabled="0" '
       'arprange="1" arptime_numerator="4" arpmode="0" arp="0" arptime="100"/>')


def track(name, bank, patch, channel, live, notes=(), length=0, gain="1", fx=True):
    """One SoundFont instrument track.

    live: the track listens to the MIDI controller (channel 0 = any).
    notes: (tick, key, ticks_long) played by the song. 192 ticks = one bar.
    """
    midiport = (
        '<midiport inputchannel="%d" fixedinputvelocity="-1" outputcontroller="0" outputchannel="1" '
        'readable="%d" fixedoutputnote="-1" outputprogram="1" writable="0" basevelocity="127" '
        'inputcontroller="0" fixedoutputvelocity="-1"/>' % (channel, 1 if live else 0)
    )
    pattern = ""
    if notes:
        body = "".join('<note pan="0" key="%d" vol="100" pos="%d" len="%d"/>' % (k, t, n) for t, k, n in notes)
        pattern = '<pattern type="1" muted="0" name="" steps="16" pos="0" len="%d" frozen="0">%s</pattern>' % (length, body)
    return (
        '<track type="0" muted="0" name=%s solo="0">'
        '<instrumenttrack pitch="0" vol="100" fxch="0" pan="0" basenote="57" usemasterpitch="1" pitchrange="1">'
        '<instrument name="sf2player"><sf2player src=%s bank="%d" patch="%d" gain="%s" '
        'reverbOn="%d" reverbRoomSize="0.2" reverbDamping="0" reverbWidth="0.5" reverbLevel="0.9" '
        'chorusOn="0" chorusNum="3" chorusLevel="2" chorusSpeed="0.3" chorusDepth="8"/></instrument>'
        '%s%s%s%s<fxchain numofeffects="0" enabled="0"/></instrumenttrack>%s</track>'
        % (quoteattr(name), quoteattr(SF2), bank, patch, gain, 1 if fx else 0, ELDATA, CHORD, ARP, midiport, pattern)
    )


def project(bpm, tracks, loop_bars=0):
    lp = '<timeline lp1pos="%d" lp0pos="0" lpstate="%d"/>' % (loop_bars * 192, 1 if loop_bars else 0)
    return (
        '<?xml version="1.0"?>\n<!DOCTYPE lmms-project>\n'
        '<lmms-project type="song" version="1.0" creator="LMMS" creatorversion="1.2.2">'
        '<head timesig_denominator="4" bpm="%d" masterpitch="0" mastervol="100" timesig_numerator="4"/>'
        '<song><trackcontainer visible="1" width="600" height="300" type="song" x="6" y="5" maximized="0" minimized="0">'
        '%s</trackcontainer>'
        '<fxmixer width="543" x="5" y="310" maximized="0" height="335" visible="0" minimized="0">'
        '<fxchannel num="0" muted="0" volume="1" name="Master" soloed="0"><fxchain numofeffects="0" enabled="0"/></fxchannel>'
        '</fxmixer>%s<controllers/></song></lmms-project>\n' % (bpm, "".join(tracks), lp)
    )


# General MIDI drum notes: 36 kick, 38 snare, 42 closed hat, 46 open hat, 49 crash.
def drum_loop(bars=2):
    n = []
    for b in range(bars):
        base = b * 192
        for beat in range(4):
            n.append((base + beat * 48, 36 if beat % 2 == 0 else 38, 40))
        for eighth in range(8):
            n.append((base + eighth * 24, 42, 12))
    return n


def bass_line(bars=2):
    # A simple walking bass: C, C, G, F (MIDI 36..).
    seq = [36, 36, 43, 41]
    return [(b * 192 + i * 48, seq[i], 44) for b in range(bars) for i in range(4)]


PROJECTS = {
    # Piano on the keys. Pads play piano too, which is fine for a first try.
    "1 Piano Keys.mmp": project(100, [
        track("Piano (keys)", 0, 0, 0, True),
    ]),
    # Real drum kit on the pads. Each pad is a different drum.
    "2 Drum Pads.mmp": project(100, [
        track("Drum kit (pads)", 128, 0, 0, True, fx=False),
    ]),
    # Pads are drums, keys are a synth, and a beat plays when you press Play.
    "3 Band.mmp": project(100, [
        track("Drum kit (pads)", 128, 0, PADS_CHANNEL, True, fx=False),
        track("Keys (synth pad)", 0, 89, KEYS_CHANNEL, True),
        track("Beat (plays by itself)", 128, 0, 0, False, drum_loop(), 384, gain="0.6", fx=False),
        track("Bass (plays by itself)", 0, 38, 0, False, bass_line(), 384, gain="0.8"),
    ], loop_bars=2),
}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, xml in PROJECTS.items():
        (OUT / name).write_text(xml)
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
