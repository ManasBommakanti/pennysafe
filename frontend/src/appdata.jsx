import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api } from './api';

const Ctx = createContext(null);
let toastId = 0;

export function AppDataProvider({ children }) {
  const [categories, setCategories] = useState([]);
  const [accounts, setAccounts] = useState([]);
  const [tags, setTags] = useState([]);
  const [meta, setMeta] = useState(null);
  const [toasts, setToasts] = useState([]);
  const [version, setVersion] = useState(0); // bump to make pages refetch after data changes

  const reloadMeta = useCallback(async () => {
    const [c, a, m, g] = await Promise.all([api.get('/api/categories'), api.get('/api/accounts'), api.get('/api/meta'), api.get('/api/tags')]);
    setCategories(c);
    setTags(g);
    setAccounts(a);
    setMeta(m);
  }, []);

  useEffect(() => {
    reloadMeta().catch((e) => pushToast({ kind: 'error', text: e.message }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [reloadMeta]);

  const dismiss = useCallback((id) => setToasts((t) => t.filter((x) => x.id !== id)), []);
  const pushToast = useCallback(
    (t) => {
      const id = ++toastId;
      setToasts((list) => [...list.slice(-3), { ...t, id }]);
      if (!t.actions) setTimeout(() => dismiss(id), t.kind === 'error' ? 7000 : 3500);
      return id;
    },
    [dismiss],
  );

  const dataChanged = useCallback(() => {
    setVersion((v) => v + 1);
    reloadMeta().catch(() => {});
  }, [reloadMeta]);

  const value = useMemo(() => {
    const byId = Object.fromEntries(categories.map((c) => [c.id, c]));
    const tagsById = Object.fromEntries(tags.map((g) => [g.id, g]));
    return { categories, categoriesById: byId, tags, tagsById, accounts, meta, reloadMeta, toasts, pushToast, dismiss, version, dataChanged };
  }, [categories, tags, accounts, meta, reloadMeta, toasts, pushToast, dismiss, version, dataChanged]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAppData = () => useContext(Ctx);
