# Akai MPK Mini MK II in LMMS

Projects in this folder: `1 Piano Keys`, `2 Drum Pads`, `3 Band`.
Sounds come from the GeneralUser GS SoundFont in `~/Documents/lmms/samples/soundfonts/`.

Status when this file was written (Dec 5, 2026):
- PROVEN: the three projects load in LMMS 1.2.2 and make sound (rendered without a screen).
- NOT PROVEN: live input from the controller. Nobody has pressed the keys or pads on a real MPK yet.
  The steps in part 3 are from the LMMS docs and our notes, not from a tested session.
  Write down what you see and fix this file.

## 1. Set up (once per PC)

1. Plug the MPK Mini into a USB port. Wait 5 seconds.
2. Open LMMS. Open a project from this folder (File, Open).
3. Open Settings (Edit menu, Settings). Go to the Audio/MIDI tab.
4. Under MIDI settings, set Interface to `ALSA-Sequencer`. Click OK. Restart LMMS if it asks.
5. Click the instrument track name (for example "Piano (keys)"). The instrument window opens.
6. Click the MIDI tab (plug icon) in that window.
7. Tick `ENABLE MIDI INPUT`.
8. Click the small connector button next to it. Tick the port named `MPKmini2 ... MIDI 1`.
9. Do steps 5 to 8 for each track that should hear the controller.

Why by hand: LMMS saves the port name with a client number (for example `24:0 MPKmini2`).
The number changes per PC and per plug order, so the project cannot hold it. Open fix: issue #73.

## 2. Test the controller without LMMS (terminal)

Run on the PC as `jesse` (a kid account may lack the `audio` group):

```
aseqdump -l
```

Expected: a line with `MPKmini2` and `MIDI 1`. Note its client number (the first column).

```
sudo aseqdump -p MPKmini2
```

Press keys, pads and turn knobs. Press Ctrl+C to stop. What to look for:
- Keys: `Note on` lines. Check `velocity` changes with how hard you press.
- Pads: `Note on` lines on another channel or note range. Write down the channel and notes.
- Knobs: `Controller` lines. Write down the `controller` numbers (K1 to K8).

If `aseqdump -l` shows no MPK: try another USB port or cable, then run `lsusb | grep -i akai`.

## 3. Test in LMMS

1. Open `1 Piano Keys`. Press a key on the MPK. You should hear a piano.
   Press hard and soft: loudness should change (velocity).
2. Open `2 Drum Pads`. Hit the pads. Each pad should be a different drum.
3. Open `3 Band`. Press Play. A beat and bass play by themselves. Hit pads for drums on top. Play keys for the synth pad.
4. No sound? Check, in order:
   - The track's MIDI tab: `ENABLE MIDI INPUT` ticked and the MPK port ticked (part 1).
   - Part 2 shows events when you press keys. If not, it is the USB or the controller.
   - The volume knob on the speakers. LMMS master volume (top bar).
   - The soundfont file exists: `~/Documents/lmms/samples/soundfonts/GeneralUser-GS.sf2`.

## 4. Use

- Press the red record button and play to record into a track. Press Play to hear it back.
- Save your own copy with File, Save As, so the starter project stays clean.
  Ansible never overwrites a project that is already in this folder.
- Pads play the drum kit. Keys play piano or synth. Octave buttons on the MPK shift the keys.
- Knobs: not mapped to anything yet. Use part 2 to find their numbers, then we can add a project.

## 5. Open items (issue #73)

- Auto-connect the MPK on every PC. Options: a udev rule to the fixed `Midi Through` port, or `amidiminder`.
- Separate MIDI channels for keys and pads (set `KEYS_CHANNEL` and `PADS_CHANNEL` in `admin/make-lmms-projects.py`).
- A knob project (filter cutoff, volume) once the controller numbers are known.
