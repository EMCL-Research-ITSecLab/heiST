import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from '@/components/ui/dropdown-menu';
import { Button } from '@/components/ui/button';
import { useI18n } from '../lib/i18n.tsx';
import { Avatar } from './Avatar.tsx';

export function AccountMenu({
  name,
  avatar,
  role,
  busy,
  onProfile,
  onSignOut,
}: {
  name: string;
  avatar: string;
  role: string;
  busy: boolean;
  onProfile: () => void;
  onSignOut: () => void;
}) {
  const { t } = useI18n();
  const label = t('navigation.accountMenu');
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="secondary small user-chip"
            aria-label={label}
          />
        }
      >
        <Avatar src={avatar} />
        <span>
          {name}
          <small>{role}</small>
        </span>
        <span className="account-chevron" aria-hidden="true">
          ⌄
        </span>
      </DropdownMenuTrigger>
      <DropdownMenuContent
        align="end"
        sideOffset={6}
        className="account-popover rounded-md border border-line bg-surface p-1 shadow-panel"
        aria-label={label}
      >
        <DropdownMenuItem
          className="cursor-pointer rounded-sm px-3 py-2 outline-none data-highlighted:bg-subtle"
          onClick={onProfile}
        >
          {t('navigation.profile')}
        </DropdownMenuItem>
        <DropdownMenuItem
          className="cursor-pointer rounded-sm px-3 py-2 outline-none data-highlighted:bg-subtle"
          disabled={busy}
          onClick={onSignOut}
        >
          {t('auth.logout')}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
