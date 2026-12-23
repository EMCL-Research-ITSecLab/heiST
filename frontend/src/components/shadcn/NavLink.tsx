import { useRouter } from '../../lib/router.tsx';

export function NavLink({
  href,
  label,
  current,
  icon,
}: {
  href: string;
  label: string;
  current: boolean;
  icon?: string;
}) {
  const { navigate } = useRouter();
  return (
    <a
      href={href}
      aria-current={current ? 'page' : undefined}
      className="heist-nav-link flex items-center gap-3 rounded-md px-3 py-2"
      onClick={(event) => {
        if (
          event.defaultPrevented ||
          event.button !== 0 ||
          event.ctrlKey ||
          event.metaKey ||
          event.altKey ||
          event.shiftKey
        )
          return;
        event.preventDefault();
        navigate(href);
      }}
    >
      {icon && (
        <span className="heist-nav-icon" aria-hidden="true">
          {icon}
        </span>
      )}
      <span>{label}</span>
    </a>
  );
}
