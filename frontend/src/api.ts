export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  let response: Response;
  try {
    const headers = new Headers(options?.headers);
    if (options?.method && !['GET', 'HEAD'].includes(options.method.toUpperCase())) {
      headers.set('X-EquityLab-Request', '1');
    }
    response = await fetch('/api' + path, { ...options, headers, credentials: 'same-origin' });
  } catch {
    throw new Error('Cannot connect to the local API. Check that the backend is running.');
  }
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/auth/')) {
      window.dispatchEvent(new Event('equitylab-session-expired'));
    }
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new Error(typeof detail === 'string' ? detail : detail?.[0]?.msg ?? 'Request failed. Check the submitted data.');
  }
  return response.json() as Promise<T>;
}

export const number = (value: number | null | undefined, digits = 0) =>
  value == null ? '—' : new Intl.NumberFormat('en-IN', { maximumFractionDigits: digits, minimumFractionDigits: digits }).format(value);
export const percent = (value: number | null | undefined) => value == null ? '—' : number(value, 1) + '%';
export const multiple = (value: number | null | undefined) => value == null ? '—' : number(value, 2) + '×';
export const rupees = (value: number | null | undefined) => value == null ? '—' :
  '₹' + new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2 }).format(value) + ' cr';

export const moneyUnit = (currency: string) => currency === 'INR' ? '₹ crore' : currency + ' millions';
export const money = (currency: string, value: number | null | undefined) =>
  currency === 'INR' ? rupees(value) : value == null ? '—' :
    currency + ' ' + new Intl.NumberFormat('en-US', { maximumFractionDigits: 3 }).format(value) + 'm';
