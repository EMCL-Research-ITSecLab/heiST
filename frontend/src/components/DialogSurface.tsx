import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog';
import { useEffect, useState, type ReactNode } from 'react';

export function DialogSurface({
  title,
  children,
  action,
  onClose,
  busy = false,
  layout = 'modal',
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
  onClose: () => void;
  busy?: boolean;
  layout?: 'modal' | 'wide' | 'drawer';
}) {
  const [opener] = useState(() => document.activeElement);
  useEffect(
    () => () => {
      requestAnimationFrame(() => {
        if (!(opener instanceof HTMLElement) || !opener.isConnected) return;
        opener.focus({ preventScroll: true });
        // A grid can move focus to its active cell when it is re-entered.
        if (document.activeElement !== opener && opener.closest('[role="gridcell"]')) {
          opener.focus({ preventScroll: true });
        }
      });
    },
    [opener],
  );
  return (
    <Dialog
      open
      disablePointerDismissal
      onOpenChange={(open, event) => {
        if (busy) event.cancel();
        else if (!open) onClose();
      }}
    >
      <DialogContent
        className={`dialog-content dialog-${layout}`}
        showCloseButton={false}
        aria-describedby={undefined}
        aria-busy={busy || undefined}
      >
        <div className="dialog-heading">
          <DialogTitle>{title}</DialogTitle>
          {action}
        </div>
        {children}
      </DialogContent>
    </Dialog>
  );
}
