// Single source of truth for timing, shared by picture and sound (seconds).
export const CUES = {
  duration: 30,
  doorShut: 1.95,
  bagDrop: 2.2, bagLand: 2.47,
  seesEnvelope: 3.0, sting: 3.1,
  steps: [0.32, 0.62, 0.92, 1.22, 1.55, 3.85, 4.2, 4.55],
  grab: 5.35, flap: 6.9, pull: 7.7, unfold: 9.0, shock: 11.0,
  lightning: [{ at: 0.35, power: 0.45 }, { at: 16.6, power: 1 }, { at: 21.9, power: 1.15 }],
  tears: [{ side: 1, at: 18.3, dur: 2.6 }, { side: -1, at: 19.9, dur: 2.7 }, { side: 1, at: 21.6, dur: 2.4 }, { side: -1, at: 23.3, dur: 2.6 }],
  // dialogue: recorded voice + mouth shapes, seconds from the start of the file
  lines: [{
    file: 'voice/ep01-awa-01.wav', text: "Non... c'est pas possible.", at: 12.4, end: 14.42,
    visemes: [[0, 'N'], [0.14, 'O'], [0.6, 'rest'], [0.78, 'S'], [0.91, 'E'], [1.02, 'M'], [1.15, 'A'], [1.27, 'M'], [1.38, 'O'], [1.5, 'S'], [1.69, 'I'], [1.81, 'M'], [1.88, 'E'], [2.0, 'rest']],
  }],
  knocks: [25.35, 25.6, 25.85, 27.0, 27.2, 27.4],
  black: 27.85, title: 28.15,
};
