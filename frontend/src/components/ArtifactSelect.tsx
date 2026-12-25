import {
  Button,
  ComboBox,
  Input,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
} from 'react-aria-components';
import { useI18n } from '../lib/i18n.tsx';

export function ArtifactSelect({
  label,
  options,
  value,
  disabled,
  onChange,
}: {
  label: string;
  options: [string, string][];
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const { t } = useI18n();
  const items = options.filter(([id]) => id).map(([id, name]) => ({ id, name }));
  // A registered artifact may be missing from the list when inspecting an older definition.
  if (value && !items.some((item) => item.id === value)) items.push({ id: value, name: value });

  return (
    <ComboBox
      className="field searchable-select"
      defaultItems={items}
      value={value || null}
      onChange={(key) => onChange(String(key ?? ''))}
      isDisabled={disabled}
      isRequired
      validationBehavior="native"
    >
      <Label>{label}</Label>
      <div className="searchable-select-input">
        <Input placeholder={t('authoring.selectAnArtifact')} />
        <Button aria-label={t('authoring.selectAnArtifact')} className="secondary small">
          <span aria-hidden="true">⌄</span>
        </Button>
      </div>
      <Popover className="searchable-select-popover">
        <ListBox<{ id: string; name: string }>
          renderEmptyState={() => (
            <span className="p-3 text-muted-foreground">{t('tables.noMatchingRows')}</span>
          )}
        >
          {(item) => (
            <ListBoxItem id={item.id} className="searchable-select-option">
              {item.name}
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </ComboBox>
  );
}
