import { useId, type ComponentProps, type ReactNode } from 'react';

export function FieldFrame({
  label,
  required,
  children,
}: {
  label: string;
  required?: boolean;
  children: (labelId: string) => ReactNode;
}) {
  const labelId = useId();
  return (
    <label className="field">
      <span>
        <span id={labelId}>{label}</span>
        {required && (
          <span className="field-required" aria-hidden="true">
            {' '}
            *
          </span>
        )}
      </span>
      {children(labelId)}
    </label>
  );
}

export function Checkbox(props: Omit<ComponentProps<'input'>, 'type'>) {
  return <input {...props} type="checkbox" className={`heist-checkbox ${props.className ?? ''}`} />;
}
