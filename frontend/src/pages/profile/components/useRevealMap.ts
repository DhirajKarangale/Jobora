import * as React from "react";

/**
 * Per-field reveal state paired with a global Reveal All / Mask All toggle.
 * Defaults every field to masked (false).
 */
export function useRevealMap() {
  const [globalRevealed, setGlobalRevealed] = React.useState(false);
  const [overrides, setOverrides] = React.useState<Record<string, boolean>>({});

  const isRevealed = React.useCallback(
    (key: string) => (key in overrides ? overrides[key] : globalRevealed),
    [overrides, globalRevealed]
  );

  const toggle = React.useCallback(
    (key: string) => {
      setOverrides((prev) => {
        const current = key in prev ? prev[key] : globalRevealed;
        return { ...prev, [key]: !current };
      });
    },
    [globalRevealed]
  );

  const toggleAll = React.useCallback(() => {
    setGlobalRevealed((prev) => !prev);
    setOverrides({});
  }, []);

  return { globalRevealed, isRevealed, toggle, toggleAll };
}
