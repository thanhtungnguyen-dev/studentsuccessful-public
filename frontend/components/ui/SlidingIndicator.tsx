"use client";

import { useEffect, useRef, type RefObject } from "react";

/**
 * A background pill that glides to the selected item of a group (tabs, filters, nav)
 * instead of the highlight jumping. The container needs the `has-sliding-indicator` class.
 * Placement is measured after layout and on resize; the first placement is instant.
 */
export function SlidingIndicator({ containerRef, selector, watch, tone = "soft" }: {
  containerRef: RefObject<HTMLElement | null>;
  selector: string;
  watch: unknown;
  tone?: "soft" | "solid";
}) {
  const ref = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    const container = containerRef.current;
    const pill = ref.current;
    if (!container || !pill) return;
    let first = !pill.dataset.ready;
    const place = () => {
      const target = container.querySelector<HTMLElement>(selector);
      if (!target) {
        pill.style.opacity = "0";
        return;
      }
      pill.style.opacity = "1";
      pill.style.width = `${target.offsetWidth}px`;
      pill.style.height = `${target.offsetHeight}px`;
      pill.style.transform = `translate3d(${target.offsetLeft}px, ${target.offsetTop}px, 0)`;
      if (first) {
        first = false;
        requestAnimationFrame(() => { pill.dataset.ready = "true"; });
      }
    };
    place();
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(place);
    observer?.observe(container);
    return () => observer?.disconnect();
  }, [containerRef, selector, watch]);

  return <span ref={ref} className="sliding-indicator" data-tone={tone} aria-hidden="true" />;
}
