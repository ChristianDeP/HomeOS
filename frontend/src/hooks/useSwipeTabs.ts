import { useCallback, useRef } from "react";
import { useNavigate } from "react-router-dom";

/** Horizontal swipe between sibling kitchen tabs (Weather ↔ News). */
export function useSwipeTabs(prevPath: string | null, nextPath: string | null) {
  const navigate = useNavigate();
  const startX = useRef(0);
  const startY = useRef(0);

  const finish = useCallback(
    (endX: number, endY: number) => {
      const dx = endX - startX.current;
      const dy = endY - startY.current;
      if (Math.abs(dx) < 70 || Math.abs(dx) < Math.abs(dy) * 1.2) {
        return;
      }
      if (dx < 0 && nextPath) {
        navigate(nextPath);
      } else if (dx > 0 && prevPath) {
        navigate(prevPath);
      }
    },
    [navigate, nextPath, prevPath],
  );

  const onTouchStart = useCallback((event: React.TouchEvent) => {
    startX.current = event.touches[0]!.clientX;
    startY.current = event.touches[0]!.clientY;
  }, []);

  const onTouchEnd = useCallback(
    (event: React.TouchEvent) => {
      finish(event.changedTouches[0]!.clientX, event.changedTouches[0]!.clientY);
    },
    [finish],
  );

  // Pointer events help desktop browser verification and some touchscreens.
  const onPointerDown = useCallback((event: React.PointerEvent) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    startX.current = event.clientX;
    startY.current = event.clientY;
  }, []);

  const onPointerUp = useCallback(
    (event: React.PointerEvent) => {
      finish(event.clientX, event.clientY);
    },
    [finish],
  );

  return { onTouchStart, onTouchEnd, onPointerDown, onPointerUp };
}
