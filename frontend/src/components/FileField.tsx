import { Input } from '@/components/ui/input';
import { useState, type ComponentProps } from 'react';
import { useI18n } from '../lib/i18n.tsx';
import { FieldFrame } from './Controls.tsx';

export function FileField({
  label,
  accept,
  disabled,
  multiple,
  required,
  onChange,
  ...props
}: Omit<ComponentProps<'input'>, 'type'> & { label: string }) {
  const { t } = useI18n();
  const [dragging, setDragging] = useState(false);
  return (
    <FieldFrame label={label} required={required}>
      {(id, labelId) => (
        <span
          className="file-drop"
          data-dragging={dragging || undefined}
          data-disabled={disabled || undefined}
          onDragOver={(event) => {
            if (!event.dataTransfer.types.includes('Files')) return;
            event.preventDefault();
            if (event.currentTarget.querySelector('input')?.matches(':disabled')) return;
            event.dataTransfer.dropEffect = 'copy';
            setDragging(true);
          }}
          onDragLeave={(event) => {
            if (!(
              event.relatedTarget instanceof Node &&
              event.currentTarget.contains(event.relatedTarget)
            ))
              setDragging(false);
          }}
          onDrop={(event) => {
            if (!event.dataTransfer.files.length) return;
            event.preventDefault();
            setDragging(false);
            const input = event.currentTarget.querySelector('input');
            if (!input || input.matches(':disabled')) return;
            const files = new DataTransfer();
            for (const file of event.dataTransfer.files) {
              files.items.add(file);
              if (!multiple) break;
            }
            const formats =
              accept
                ?.toLowerCase()
                .split(',')
                .map((format) => format.trim())
                .filter(Boolean) ?? [];
            const allowed = Array.from(files.files).every(
              (file) =>
                formats.length === 0 ||
                formats.some((format) =>
                  format.startsWith('.')
                    ? file.name.toLowerCase().endsWith(format)
                    : format.endsWith('/*')
                      ? file.type.toLowerCase().startsWith(format.slice(0, -1))
                      : file.type.toLowerCase() === format,
                ),
            );
            input.setCustomValidity(allowed ? '' : t('common.unsupportedFileType'));
            if (!allowed) {
              input.reportValidity();
              return;
            }
            input.files = files.files;
            input.dispatchEvent(new Event('change', { bubbles: true }));
          }}
        >
          <Input
            {...props}
            type="file"
            accept={accept}
            disabled={disabled}
            multiple={multiple}
            required={required}
            onChange={(event) => {
              event.currentTarget.setCustomValidity('');
              onChange?.(event);
            }}
            id={id}
            aria-labelledby={labelId}
            aria-describedby={`${labelId}-file-hint`}
          />
          <small id={`${labelId}-file-hint`}>{t('common.dropFilesHere')}</small>
        </span>
      )}
    </FieldFrame>
  );
}
