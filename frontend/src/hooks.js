import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';

// Fetch JSON for a GET endpoint; refetches when path/params change.
export function useApi(path, params, deps = []) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(true);
  const key = path + JSON.stringify(params || {});
  const seq = useRef(0);
  const load = useCallback(() => {
    if (!path) return Promise.resolve();
    const n = ++seq.current;
    setLoading(true);
    return api
      .get(path, params)
      .then((d) => {
        if (n === seq.current) {
          setData(d);
          setError(null);
        }
      })
      .catch((e) => n === seq.current && setError(e.message))
      .finally(() => n === seq.current && setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, ...deps]);
  useEffect(() => {
    load();
  }, [load]);
  return { data, error, loading, reload: load, setData };
}

export function useDebounced(value, ms = 300) {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
