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
  knocks: [25.35, 25.6, 25.85, 27.0, 27.2, 27.4],
  black: 27.85, title: 28.15,
};
