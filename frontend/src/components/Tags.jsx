import { useState } from 'react';
import { api } from '../api';
import { useAppData } from '../appdata';
import { useTheme } from '../theme';
import Icon from './icons';

// One tag as a small pill: colored dot and name, with an optional remove button.
export function TagChip({ tag, onRemove, onClick, title }) {
  const t = useTheme();
  const body = (
    <>
      <i className="dot" style={{ background: t.series(tag.color) }} />
      {tag.name}
      {onRemove && (
        <span role="button" tabIndex={0} className="tag-x" aria-label={`Remove ${tag.name}`}
          onClick={(e) => { e.stopPropagation(); onRemove(); }}
          onKeyDown={(e) => e.key === 'Enter' && (e.stopPropagation(), onRemove())}>
          <Icon name="x" width={11} height={11} />
        </span>
      )}
    </>
  );
  return onClick
    ? <button type="button" className="tag-chip" onClick={onClick} title={title}>{body}</button>
    : <span className="tag-chip" title={title}>{body}</span>;
}

// Make a tag from a name and return it, refreshing the app's tag list.
export function useCreateTag() {
  const { reloadMeta, pushToast } = useAppData();
  return async (name) => {
    try {
      const tag = await api.post('/api/tags', { name });
      await reloadMeta();
      return tag;
    } catch (e) {
      pushToast({ kind: 'error', text: e.message });
      return null;
    }
  };
}

// Dropdown of tags. value: tag id | ''. Archived tags show only when already chosen or asked for.
// allowNew adds a "New tag…" choice that asks for a name and picks the new tag.
export function TagSelect({ value, onChange, placeholder = 'Choose a tag…', exclude = [], allowNew = false, includeArchived = false, extra, ...rest }) {
  const { tags } = useAppData();
  const create = useCreateTag();
  const shown = tags.filter((g) => !exclude.includes(g.id) && (includeArchived || !g.archived || g.id === Number(value)));
  const pick = async (v) => {
    if (v === '__new') {
      const name = window.prompt('Name the new tag, for example “Lisbon 2026” or “Apartment move”');
      if (!name || !name.trim()) return;
      const tag = await create(name.trim());
      if (tag) onChange(tag.id);
      return;
    }
    onChange(v === '' ? '' : /^\d+$/.test(v) ? Number(v) : v);
  };
  return (
    <select value={value ?? ''} onChange={(e) => pick(e.target.value)} {...rest}>
      <option value="">{placeholder}</option>
      {extra}
      {shown.map((g) => <option key={g.id} value={g.id}>{g.name}{g.archived ? ' (archived)' : ''}</option>)}
      {allowNew && <option value="__new">＋ New tag…</option>}
    </select>
  );
}

// Editable set of tags: chips you can remove, and a dropdown to add one (or make a new one).
export function TagPicker({ value, onChange }) {
  const { tagsById } = useAppData();
  const [picking, setPicking] = useState('');
  const chosen = value.map((id) => tagsById[id]).filter(Boolean);
  return (
    <div className="row wrap" style={{ gap: 6 }}>
      {chosen.map((g) => <TagChip key={g.id} tag={g} onRemove={() => onChange(value.filter((id) => id !== g.id))} />)}
      <TagSelect className="sm" value={picking} exclude={value} allowNew placeholder={chosen.length ? 'Add another…' : 'Add a tag…'}
        aria-label="Add a tag" onChange={(id) => { if (id) onChange([...value, id]); setPicking(''); }} />
    </div>
  );
}
