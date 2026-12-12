import { useCallback } from 'react';
import { api } from './api';
import { useAppData } from './appdata';

// Categorize or rename one transaction, then offer to turn it into a rule
// (the "learn from what I do" flow borrowed from Actual Budget).
export function useTransactionEdit(onChanged) {
  const { pushToast, categoriesById, dataChanged } = useAppData();

  return useCallback(
    async (txn, patch) => {
      let res;
      try {
        res = await api.patch(`/api/transactions/${txn.id}`, patch);
      } catch (e) {
        pushToast({ kind: 'error', text: e.message });
        return null;
      }
      onChanged && onChanged(res.transaction);
      const s = res.suggestion;
      if (s && s.type === 'category' && (s.other_count > 0 || !s.rule_exists)) {
        const cat = categoriesById[s.category_id]?.name || 'this category';
        pushToast({
          title: `Always put “${s.payee}” in ${cat}?`,
          text: s.other_count > 0
            ? `Creates a rule for future imports and updates ${s.other_count} other ${s.payee} transaction${s.other_count === 1 ? '' : 's'}.`
            : 'Creates a rule so future imports are categorized the same way.',
          actions: [
            { label: 'Just this one', onClick: () => {} },
            {
              label: 'Create rule', primary: true,
              onClick: async () => {
                try {
                  const r = await api.post('/api/rules/learn', s);
                  pushToast({ text: `Rule saved. ${r.changed} transaction${r.changed === 1 ? '' : 's'} updated.` });
                  dataChanged();
                } catch (e) {
                  pushToast({ kind: 'error', text: e.message });
                }
              },
            },
          ],
        });
      } else if (s && s.type === 'rename') {
        pushToast({
          title: `Rename “${s.from_payee}” to “${s.to_payee}” everywhere?`,
          text: s.other_count > 0
            ? `Updates ${s.other_count} other transaction${s.other_count === 1 ? '' : 's'} and future imports.`
            : 'Future imports with this payee will be renamed too.',
          actions: [
            { label: 'Just this one', onClick: () => {} },
            {
              label: 'Rename all', primary: true,
              onClick: async () => {
                try {
                  const r = await api.post('/api/rules/learn', s);
                  pushToast({ text: `Renamed ${r.changed} transaction${r.changed === 1 ? '' : 's'}.` });
                  dataChanged();
                } catch (e) {
                  pushToast({ kind: 'error', text: e.message });
                }
              },
            },
          ],
        });
      }
      return res.transaction;
    },
    [pushToast, categoriesById, dataChanged, onChanged],
  );
}
