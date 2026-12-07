import React, { useRef, useEffect } from 'react';
import type { IOutsideClickHandlerProperties } from './types';

export const OutsideClickHandler = ({
  children,
  onOutsideClick,
  disabled = false,
  useCapture = true,
  display = 'block',
  ignoredClasses = [],
}: IOutsideClickHandlerProperties) => {
  const wrapperReference = useRef<HTMLDivElement>(null);
  const onOutsideClickReference = useRef(onOutsideClick);
  onOutsideClickReference.current = onOutsideClick;

  useEffect(() => {
    if (disabled) {
      return undefined;
    }

    let removeMouseUpListener: (() => void) | null = null;

    const isTargetIgnored = (target: EventTarget | null): boolean => {
      if (!(target instanceof HTMLElement)) {
        return false;
      }
      if (ignoredClasses && ignoredClasses.length > 0) {
        return ignoredClasses.some((cls) => {
          if (!cls) return false;
          const selector = cls.startsWith('.') || cls.startsWith('#') ? cls : `.${cls}`;
          return target.closest(selector) !== null;
        });
      }
      return false;
    };

    const handleMouseUp = (event: MouseEvent) => {
      if (removeMouseUpListener) {
        removeMouseUpListener();
        removeMouseUpListener = null;
      }

      const wrapperElement = wrapperReference.current;
      const isDescendant = wrapperElement && event.target instanceof Node && (
        wrapperElement.contains(event.target) || isTargetIgnored(event.target)
      );

      if (!isDescendant) {
        onOutsideClickReference.current(event);
      }
    };

    const handleMouseDown = (event: MouseEvent) => {
      const wrapperElement = wrapperReference.current;
      const isDescendant = wrapperElement && event.target instanceof Node && (
        wrapperElement.contains(event.target) || isTargetIgnored(event.target)
      );

      if (!isDescendant) {
        if (removeMouseUpListener) {
          removeMouseUpListener();
          removeMouseUpListener = null;
        }

        document.addEventListener('mouseup', handleMouseUp, { capture: useCapture });
        removeMouseUpListener = () => {
          document.removeEventListener('mouseup', handleMouseUp, { capture: useCapture });
        };
      }
    };

    document.addEventListener('mousedown', handleMouseDown, { capture: useCapture });

    return () => {
      document.removeEventListener('mousedown', handleMouseDown, { capture: useCapture });
      if (removeMouseUpListener) {
        removeMouseUpListener();
      }
    };
  }, [disabled, useCapture]);

  const style = display !== 'block' ? { display } : undefined;

  return (
    <div ref={wrapperReference} style={style}>
      {children}
    </div>
  );
};

export default OutsideClickHandler;
