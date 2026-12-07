import { useEffect, useState } from "react";
import { nextSceneIndex, sceneDurationMs } from "../../lib/idle/idleLogic";
import "./idleScreen.css";

export type IdleSlide = {
  id: string;
  src: string;
};

type IdleScreenProps = {
  slides: IdleSlide[];
  leaving: boolean;
};

export default function IdleScreen({ slides, leaving }: IdleScreenProps) {
  const [index, setIndex] = useState(0);
  const [previous, setPrevious] = useState<number | null>(null);
  const count = slides.length;
  const safeIndex = count === 0 ? 0 : index % count;
  const reduceMotion =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {
    if (count < 2 || reduceMotion) return;
    const timer = window.setTimeout(() => {
      setPrevious(safeIndex);
      setIndex((current) => nextSceneIndex(current, count));
    }, sceneDurationMs());
    return () => window.clearTimeout(timer);
  }, [count, safeIndex, reduceMotion]);

  useEffect(() => {
    if (count < 2) return;
    const next = slides[nextSceneIndex(safeIndex, count)];
    if (!next) return;
    const preload = new Image();
    preload.src = next.src;
  }, [count, safeIndex, slides]);

  if (count === 0) return null;

  const current = slides[safeIndex];
  if (!current) return null;
  const under = previous !== null ? slides[previous % count] : null;
  const motionClass = `kb-${safeIndex % 4}`;

  return (
    <div
      className={leaving ? "idle-screen is-leaving" : "idle-screen"}
      role="img"
      aria-label="Scenic idle screen"
    >
      {under && under.id !== current.id ? (
        <img className="idle-photo is-under" src={under.src} alt="" draggable={false} />
      ) : null}
      <img
        key={`${current.id}-${safeIndex}`}
        className={`idle-photo is-top ${reduceMotion ? "" : `is-motion ${motionClass}`}`}
        src={current.src}
        alt=""
        draggable={false}
      />
    </div>
  );
}