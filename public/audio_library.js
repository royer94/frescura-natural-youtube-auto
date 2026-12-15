/**
 * Biblioteca de 10 pistas musicales 100% originales (Web Audio API)
 * libres de derechos de autor para YouTube Shorts de Frescura Natural Cosméticos.
 */
(function (global) {
  "use strict";

  const NOTE_FREQ = {
    C2: 65.41, D2: 73.42, Eb2: 77.78, E2: 82.41, F2: 87.31, G2: 98.0, Ab2: 103.83, A2: 110.0, Bb2: 116.54, B2: 123.47,
    C3: 130.81, D3: 146.83, Eb3: 155.56, E3: 164.81, F3: 174.61, Fs3: 185.0, G3: 196.0, Ab3: 207.65, A3: 220.0, Bb3: 233.08, B3: 246.94,
    C4: 261.63, Cs4: 277.18, D4: 293.66, Eb4: 311.13, E4: 329.63, F4: 349.23, Fs4: 369.99, G4: 392.0, Ab4: 415.3, A4: 440.0, Bb4: 466.16, B4: 493.88,
    C5: 523.25, D5: 587.33, Eb5: 622.25, E5: 659.25, F5: 698.46, Fs5: 739.99, G5: 783.99, A5: 880.0, Bb5: 932.33, B5: 987.77,
    C6: 1046.5,
  };

  const TRACKS = [
    {
      id: "brisa-botanica",
      name: "1. Brisa Botánica — Lo-Fi Suave",
      bpm: 76,
      style: "lofi",
      rain: 0.04,
      chords: [
        ["F3", "A3", "C4", "E4"],
        ["E3", "G3", "B3", "D4"],
        ["D3", "F3", "A3", "C4"],
        ["C3", "E3", "G3", "B3"],
      ],
      melody: ["A4", "G4", "E4", "C5", "B4", "G4", "F4", "E4"],
    },
    {
      id: "spa-lavanda",
      name: "2. Spa de Lavanda — Ambient Relajante",
      bpm: 64,
      style: "pad",
      rain: 0.03,
      chords: [
        ["G3", "B3", "D4", "Fs4"],
        ["E3", "G3", "B3", "D4"],
        ["C3", "E3", "G3", "B3"],
        ["D3", "Fs3", "A3", "B3"],
      ],
      melody: ["D5", null, "B4", null, "G4", null, "A4", null],
    },
    {
      id: "manana-fresca",
      name: "3. Mañana Fresca — Skincare Luminoso",
      bpm: 88,
      style: "pluck",
      rain: 0.0,
      chords: [
        ["C3", "E3", "G3", "B3"],
        ["A2", "E3", "G3", "C4"],
        ["F3", "A3", "C4", "E4"],
        ["G3", "B3", "D4", "E4"],
      ],
      melody: ["E5", "G5", "E5", "C5", "A4", "C5", "D5", "B4"],
    },
    {
      id: "ritual-romero",
      name: "4. Ritual de Romero — Lo-Fi Herbal",
      bpm: 80,
      style: "lofi",
      rain: 0.05,
      chords: [
        ["A2", "C3", "E3", "G3", "B3"],
        ["D3", "F3", "A3", "C4", "E4"],
        ["G2", "B2", "F3", "A3", "E4"],
        ["C3", "E3", "G3", "B3", "D4"],
      ],
      melody: ["E4", "G4", "A4", "C5", "B4", "A4", "G4", "E4"],
    },
    {
      id: "lluvia-bosque",
      name: "5. Lluvia en el Bosque — Naturaleza + Piano",
      bpm: 70,
      style: "piano",
      rain: 0.14,
      chords: [
        ["D3", "Fs3", "A3", "Cs4"],
        ["B2", "D3", "Fs3", "A3"],
        ["G2", "B2", "D3", "Fs3"],
        ["A2", "Cs4", "E4", "Fs4"],
      ],
      melody: ["Fs5", null, "D5", "A4", "B4", null, "A4", "Fs4"],
    },
    {
      id: "piel-radiante",
      name: "6. Piel Radiante — Aesthetic Pop Suave",
      bpm: 96,
      style: "groove",
      rain: 0.0,
      chords: [
        ["Eb3", "G3", "Bb3", "D4"],
        ["C3", "Eb3", "G3", "Bb3"],
        ["F3", "Ab3", "C4", "Eb4"],
        ["Bb2", "D3", "F3", "Ab3"],
      ],
      melody: ["Bb4", "D5", "Eb5", "G5", "F5", "Eb5", "D5", "C5"],
    },
    {
      id: "calma-nocturna",
      name: "7. Calma Nocturna — Rutina de Noche",
      bpm: 68,
      style: "lofi",
      rain: 0.06,
      chords: [
        ["Bb2", "D3", "F3", "A3"],
        ["G2", "Bb2", "D3", "F3"],
        ["Eb3", "G3", "Bb3", "D4"],
        ["F3", "A3", "C4", "G4"],
      ],
      melody: ["F4", "A4", "G4", "D4", "G4", "Bb4", "A4", "F4"],
    },
    {
      id: "jardin-calendula",
      name: "8. Jardín de Caléndula — Acústico Orgánico",
      bpm: 84,
      style: "pluck",
      rain: 0.02,
      chords: [
        ["G3", "B3", "D4", "Fs4"],
        ["B2", "D3", "Fs3", "A3"],
        ["C3", "E3", "G3", "B3"],
        ["D3", "G3", "A3", "C4"],
      ],
      melody: ["G4", "B4", "D5", "Fs5", "E5", "D5", "B4", "A4"],
    },
    {
      id: "eucalipto-zen",
      name: "9. Eucalipto Zen — Spa Minimalista",
      bpm: 60,
      style: "zen",
      rain: 0.08,
      chords: [
        ["C3", "G3", "D4", "E4"],
        ["A2", "E3", "B3", "C4"],
        ["F2", "C3", "G3", "A3"],
        ["G2", "D3", "A3", "B3"],
      ],
      melody: ["G5", null, null, "E5", "D5", null, "C5", null],
    },
    {
      id: "navidad-calida",
      name: "10. Navidad Cálida — Festivo Suave",
      bpm: 82,
      style: "celesta",
      rain: 0.0,
      chords: [
        ["F3", "A3", "C4", "F4"],
        ["C3", "E3", "G3", "C4"],
        ["D3", "F3", "A3", "D4"],
        ["Bb2", "D3", "F3", "Bb3"],
      ],
      melody: ["C5", "F5", "E5", "C5", "D5", "A4", "Bb4", "C5"],
    },
  ];

  function createNoiseBuffer(ctx, seconds) {
    const length = Math.floor(ctx.sampleRate * seconds);
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    let lastOut = 0;
    for (let i = 0; i < length; i++) {
      const white = Math.random() * 2 - 1;
      data[i] = (lastOut + 0.03 * white) / 1.03;
      lastOut = data[i];
      data[i] *= 1.8;
    }
    return buffer;
  }

  function playTone(ctx, dest, freq, startTime, duration, options) {
    if (!freq) return;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    const filter = ctx.createBiquadFilter();

    osc.type = options.wave || "sine";
    osc.frequency.setValueAtTime(freq, startTime);

    filter.type = "lowpass";
    filter.frequency.setValueAtTime(options.cutoff || 1400, startTime);

    const attack = options.attack || 0.04;
    const peak = options.gain || 0.12;
    gain.gain.setValueAtTime(0.0001, startTime);
    gain.gain.linearRampToValueAtTime(peak, startTime + attack);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + Math.max(attack + 0.05, duration));

    osc.connect(filter);
    filter.connect(gain);
    gain.connect(dest);

    osc.start(startTime);
    osc.stop(startTime + duration + 0.05);
  }

  function playSoftKick(ctx, dest, startTime, vol) {
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(115, startTime);
    osc.frequency.exponentialRampToValueAtTime(42, startTime + 0.14);
    gain.gain.setValueAtTime(vol, startTime);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + 0.22);
    osc.connect(gain);
    gain.connect(dest);
    osc.start(startTime);
    osc.stop(startTime + 0.24);
  }

  function playSoftHat(ctx, dest, noiseBuf, startTime, vol) {
    const src = ctx.createBufferSource();
    src.buffer = noiseBuf;
    const hp = ctx.createBiquadFilter();
    hp.type = "highpass";
    hp.frequency.setValueAtTime(5500, startTime);
    const gain = ctx.createGain();
    gain.gain.setValueAtTime(vol, startTime);
    gain.gain.exponentialRampToValueAtTime(0.0001, startTime + 0.05);
    src.connect(hp);
    hp.connect(gain);
    gain.connect(dest);
    src.start(startTime);
    src.stop(startTime + 0.06);
  }

  /**
   * Inicia la reproducción sintetizada de una pista en un AudioContext y destino dado.
   * Devuelve `{ stop() }` para detener limpiamente.
   */
  function startTrackEngine(ctx, destination, trackId, volume = 0.7) {
    const track = TRACKS.find((t) => t.id === trackId) || TRACKS[0];
    const master = ctx.createGain();
    master.gain.setValueAtTime(0.001, ctx.currentTime);
    master.gain.linearRampToValueAtTime(Math.max(0.05, Math.min(1, volume)), ctx.currentTime + 0.6);
    master.connect(destination);

    let stopped = false;
    let rainSource = null;
    const noiseBuf = createNoiseBuffer(ctx, 2.5);

    if (track.rain > 0) {
      rainSource = ctx.createBufferSource();
      rainSource.buffer = noiseBuf;
      rainSource.loop = true;
      const lp = ctx.createBiquadFilter();
      lp.type = "bandpass";
      lp.frequency.setValueAtTime(900, ctx.currentTime);
      lp.Q.setValueAtTime(0.7, ctx.currentTime);
      const rGain = ctx.createGain();
      rGain.gain.setValueAtTime(track.rain, ctx.currentTime);
      rainSource.connect(lp);
      lp.connect(rGain);
      rGain.connect(master);
      rainSource.start(ctx.currentTime);
    }

    const beatSec = 60 / track.bpm;
    let step = 0;
    let nextTime = ctx.currentTime + 0.05;

    function scheduleStep(t, s) {
      const chordIdx = Math.floor(s / 4) % track.chords.length;
      const beatInBar = s % 4;
      const chord = track.chords[chordIdx];

      // Acorde al inicio de cada compás
      if (beatInBar === 0) {
        const wave = track.style === "pad" || track.style === "zen" ? "sine" : "triangle";
        const cutoff = track.style === "pad" ? 950 : track.style === "lofi" ? 1100 : 1800;
        const attack = track.style === "pad" || track.style === "zen" ? 0.45 : 0.04;
        const chordDur = beatSec * 3.9;
        chord.forEach((note, nIdx) => {
          const strum = track.style === "pluck" ? nIdx * 0.05 : 0;
          playTone(ctx, master, NOTE_FREQ[note], t + strum, chordDur, {
            wave,
            cutoff,
            attack,
            gain: 0.075,
          });
        });
      }

      // Melodía suave / arpegio
      const melNote = track.melody[s % track.melody.length];
      if (melNote && (track.style !== "pad" || beatInBar % 2 === 0)) {
        const isBell = track.style === "celesta" || track.style === "zen";
        playTone(ctx, master, NOTE_FREQ[melNote], t + (track.style === "lofi" ? 0.02 : 0), beatSec * (isBell ? 2.2 : 1.3), {
          wave: isBell ? "sine" : "triangle",
          cutoff: isBell ? 2800 : 1500,
          attack: isBell ? 0.01 : 0.03,
          gain: isBell ? 0.09 : 0.07,
        });
      }

      // Pulso rítmico suave para estilos lo-fi y groove
      if (track.style === "lofi" || track.style === "groove") {
        if (beatInBar === 0 || (track.style === "groove" && beatInBar === 2)) {
          playSoftKick(ctx, master, t, track.style === "groove" ? 0.18 : 0.14);
        }
        if (beatInBar === 1 || beatInBar === 3) {
          playSoftHat(ctx, master, noiseBuf, t, 0.045);
        }
        if (track.style === "lofi" && beatInBar === 2) {
          playSoftKick(ctx, master, t + beatSec * 0.5, 0.09);
        }
      }
    }

    const timer = setInterval(() => {
      if (stopped) return;
      while (nextTime < ctx.currentTime + 0.35) {
        scheduleStep(nextTime, step);
        nextTime += beatSec;
        step++;
      }
    }, 100);

    return {
      fadeOut(fadeSeconds = 0.8) {
        try {
          const now = ctx.currentTime;
          master.gain.cancelScheduledValues(now);
          master.gain.setValueAtTime(master.gain.value, now);
          master.gain.linearRampToValueAtTime(0.0001, now + fadeSeconds);
        } catch {}
      },
      stop() {
        if (stopped) return;
        stopped = true;
        clearInterval(timer);
        if (rainSource) {
          try { rainSource.stop(); } catch {}
        }
        try { master.disconnect(); } catch {}
      },
    };
  }

  global.FrescuraAudioLibrary = {
    TRACKS,
    startTrackEngine,
  };
})(window);
