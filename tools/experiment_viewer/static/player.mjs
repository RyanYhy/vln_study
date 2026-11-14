// Playback state has no experiment-specific fields.
export function createPlayer(onChange, clock = globalThis) {
  let count = 0, index = 0, timer = null, delay = 1000;
  const playing = () => timer !== null;
  const state = () => ({ count, index, playing: playing(), delay });
  const emit = () => onChange(state());
  function pause(emitChange = true) { if (timer !== null) clock.clearInterval(timer); timer = null; if (emitChange) emit(); }
  function select(value, manual = true) {
    if (manual) pause(false);
    index = Math.max(0, Math.min(Math.max(0, count - 1), Number(value) || 0));
    emit();
  }
  function play() {
    if (!count) return;
    pause(false);
    if (index >= count - 1) index = 0;
    timer = clock.setInterval(() => {
      if (index < count - 1) index++;
      if (index >= count - 1) pause(false);
      emit();
    }, delay);
    emit();
  }
  return { state, pause, play, select,
    reset(n) { pause(false); count = Math.max(0, n); index = 0; emit(); },
    speed(value) { delay = Number(value); if (playing()) play(); },
    toggle() { playing() ? pause() : play(); },
  };
}
