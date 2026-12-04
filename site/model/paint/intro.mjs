// A short plucked-string performance of the opening of “Paint It, Black”.
// Beats are quarter notes. The open tonic string answers the fretted melody.
const phrase = [
  [0, 65], [2, 67], [3, 68],
  [4, 70], [5, 68], [6, 67], [7, 65],
  [8, 65], [9, 64], [10, 65], [11, 67],
  [12, 65], [12.38, 64], [12.81, 62], [13.43, 64]
];
const beat = 60 / 154;
let playing;

export function stopIntro() {
  if (!playing) return;
  const {context, master, tail} = playing;
  playing = null;
  clearTimeout(tail);
  const now = context.currentTime;
  master.gain.setTargetAtTime(0, now, .009);
  setTimeout(() => context.close().catch(() => {}), 50);
}

export function playIntro() {
  stopIntro();
  const Audio = window.AudioContext || window.webkitAudioContext;
  if (!Audio) return;
  const context = new Audio();
  const master = context.createGain();
  master.gain.value = .46;
  master.connect(context.destination);
  const performance = playing = {context, master};
  const wave = context.createPeriodicWave(new Float32Array(10),
    Float32Array.from([0, 1, .6, .33, .5, .22, .24, .12, .09, .065]));

  function pluck(start, midi, volume, ring) {
    const string = context.createOscillator();
    const bridge = context.createBiquadFilter();
    const envelope = context.createGain();
    string.setPeriodicWave(wave);
    string.frequency.value = 440 * 2 ** ((midi - 69) / 12);
    string.detune.setValueAtTime(9, start);
    string.detune.exponentialRampToValueAtTime(.1, start + .065);
    bridge.type = 'lowpass';
    bridge.Q.value = .7;
    bridge.frequency.setValueAtTime(5900, start);
    bridge.frequency.exponentialRampToValueAtTime(1250, start + ring);
    envelope.gain.setValueAtTime(.0001, start);
    envelope.gain.exponentialRampToValueAtTime(volume, start + .005);
    envelope.gain.exponentialRampToValueAtTime(.0001, start + ring);
    string.connect(bridge).connect(envelope).connect(master);
    string.start(start);
    string.stop(start + ring);
  }

  // Resume inside the activating click, including on iOS. A fast toggle off
  // invalidates this performance even if the audio device is still waking up.
  context.resume().then(() => {
    if (playing !== performance) return;
    const start = context.currentTime + .018;
    for (const [at, midi] of phrase) {
      const final = at === phrase.at(-1)[0];
      pluck(start + at * beat, midi, .40, final ? 1.20 : .74);
      pluck(start + at * beat + .009, midi + 12, .058, .52);
    }
    for (const at of [.5, 1.5, 2.5, 3.5, 4.5, 5.5, 6.5, 7.5, 8.5, 9.5, 10.5])
      pluck(start + at * beat, 53, .24, .57);
    performance.tail = setTimeout(stopIntro, (phrase.at(-1)[0] * beat + 1.30) * 1000);
  }).catch(() => { if (playing === performance) stopIntro(); });
}
