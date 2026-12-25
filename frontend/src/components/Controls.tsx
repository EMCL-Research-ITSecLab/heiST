import { useId, type ComponentProps, type ReactNode } from 'react';
import { Checkbox } from '@/components/ui/checkbox';
import { Field, FieldLabel } from '@/components/ui/field';

export function FieldFrame({
  label,
  required,
  children,
}: {
  label: string;
  required?: boolean;
  children: (controlId: string, labelId: string) => ReactNode;
}) {
  const id = useId();
  return (
    <Field className="field">
      <FieldLabel htmlFor={id}>
        <span id={id + '-label'}>{label}</span>
        {required && (
          <span className="field-required" aria-hidden="true">
            *
          </span>
        )}
      </FieldLabel>
      {children(id, id + '-label')}
    </Field>
  );
}

export function CheckboxField({
  label,
  className,
  ...props
}: Omit<ComponentProps<typeof Checkbox>, 'id' | 'className'> & {
  label: ReactNode;
  className?: string;
}) {
  const id = useId();
  return (
    <Field orientation="horizontal" className={className}>
      <Checkbox id={id} aria-labelledby={id + '-label'} {...props} />
      <FieldLabel id={id + '-label'} htmlFor={id}>
        {label}
      </FieldLabel>
    </Field>
  );
}
