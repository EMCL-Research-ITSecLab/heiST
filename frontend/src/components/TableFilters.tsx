import type { ComponentProps } from 'react';
import { useI18n } from '../lib/i18n.tsx';
import { FieldFrame } from './Controls';
import { Input } from '@/components/ui/input';
import { NativeSelect, NativeSelectOption } from '@/components/ui/native-select';

export function TableFilterInput({
  label,
  ...props
}: ComponentProps<typeof Input> & {
  label: string;
}) {
  return (
    <FieldFrame label={label}>
      {(id, labelId) => <Input type="search" {...props} id={id} aria-labelledby={labelId} />}
    </FieldFrame>
  );
}

export function TableFilterSelect({
  label,
  options,
  ...props
}: ComponentProps<typeof NativeSelect> & {
  label: string;
  options: readonly (string | [string, string])[];
}) {
  const { optionLabel } = useI18n();
  return (
    <FieldFrame label={label}>
      {(id, labelId) => (
        <NativeSelect {...props} id={id} aria-labelledby={labelId}>
          {options.map((option) => {
            const [value, name] = Array.isArray(option) ? option : [option, optionLabel(option)];
            return (
              <NativeSelectOption key={value} value={value}>
                {name}
              </NativeSelectOption>
            );
          })}
        </NativeSelect>
      )}
    </FieldFrame>
  );
}
