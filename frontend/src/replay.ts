/** Playback state for the timeline replay. Kept separate from the component so the rules are testable. */
import { useEffect, useState } from "react";

export const STEP_MS = 650;

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function useReplay(length: number, resetKey: string) {
  const [step, setStep] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (prefersReducedMotion()) {
      setStep(length);
      setPlaying(false);
      return;
    }
    setStep(0);
    setPlaying(true);
    // Restart playback when a different run is shown; the length is read from the current run.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resetKey]);

  useEffect(() => {
    if (!playing) return undefined;
    if (step >= length) {
      setPlaying(false);
      return undefined;
    }
    const timer = setTimeout(() => setStep((current) => current + 1), STEP_MS);
    return () => clearTimeout(timer);
  }, [playing, step, length]);

  return {
    step,
    playing,
    play: () => setPlaying(true),
    pause: () => setPlaying(false),
    restart: () => {
      setStep(0);
      setPlaying(true);
    },
    finish: () => {
      setStep(length);
      setPlaying(false);
    },
  };
}
