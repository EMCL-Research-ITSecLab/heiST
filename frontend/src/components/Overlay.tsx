import { useI18n } from '../lib/i18n.tsx';
import type { ReactNode } from 'react';
import { Button } from './shadcn/primitives/button';
import { DialogSurface } from './shadcn/DialogSurface.tsx';

export function Overlay({
  title,
  onClose,
  children,
  drawer = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  drawer?: boolean;
}) {
  const { t } = useI18n();
  return (
    <DialogSurface
      title={title}
      onClose={onClose}
      layout={drawer ? 'drawer' : 'wide'}
      action={
        <Button type="button" variant="outline" className="secondary" onClick={onClose}>
          {t('common.actions.close')}
        </Button>
      }
    >
      {children}
    </DialogSurface>
  );
}
