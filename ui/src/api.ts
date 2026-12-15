export const api = async <T,>(path: string): Promise<T> => {
  const response = await fetch('/api' + path);
  if (!response.ok) throw new Error('Could not load this view');
  return response.json();
};
export const post = async <T,>(path: string, body: unknown): Promise<T> => {
  const response = await fetch('/api' + path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!response.ok) throw new Error('Request failed');
  return response.json();
};
