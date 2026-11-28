// Small shared UI pieces.
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type TextareaHTMLAttributes,
} from "react";
import { ApiError } from "./api";
import { STATUS_LABELS, type PostStatus } from "./types";

export function Button({
  variant = "default",
  busy = false,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "default" | "primary" | "danger" | "ghost"; busy?: boolean }) {
  return (
    <button type="button" {...props} className={`btn btn-${variant} ${props.className ?? ""}`} disabled={props.disabled || busy}>
      {busy ? "…" : children}
    </button>
  );
}

export function Field({
  label,
  hint,
  error,
  counter,
  id: given,
  children,
}: {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  counter?: { value: number; max: number; min?: number };
  id?: string;
  children: (id: string) => ReactNode;
}) {
  const generated = useId();
  const id = given ?? generated;
  const over = counter && (counter.value > counter.max || (counter.min !== undefined && counter.value > 0 && counter.value < counter.min));
  return (
    <div className="field">
      <div className="field-label">
        <label htmlFor={id}>{label}</label>
        {counter && (
          <span className={`counter ${over ? "counter-bad" : ""}`}>
            {counter.value}/{counter.max}
          </span>
        )}
      </div>
      {children(id)}
      {hint && <div className="field-hint">{hint}</div>}
      {error && (
        <div className="field-error" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export function TextInput({ label, hint, counter, error, ...props }: InputHTMLAttributes<HTMLInputElement> & {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  counter?: { value: number; max: number; min?: number };
}) {
  return (
    <Field label={label} hint={hint} error={error} counter={counter} id={props.id}>
      {(id) => <input {...props} id={id} />}
    </Field>
  );
}

/** A rough guide while choosing a password; the server's policy (length, not the e-mail, not a
 * common password) is what decides. Long phrases score best, as they are hard to guess. */
export function passwordStrength(value: string): { level: number; label: string } {
  if (value.length < 12) return { level: 0, label: "Çok kısa (en az 12 karakter)" };
  const kinds = [/[a-zçğıöşü]/, /[A-ZÇĞİÖŞÜ]/, /\d/, /[^\p{L}\d]/u].filter((re) => re.test(value)).length;
  const words = value.trim().split(/\s+/).length;
  let level = 1;
  if (value.length >= 16) level++;
  if (value.length >= 20 || words >= 4 || kinds >= 3) level++;
  if (new Set(value).size < 6) level = 1; // "aaaaaaaaaaaa", "121212121212"
  return { level, label: ["Çok kısa", "Zayıf", "İyi", "Güçlü"][level] };
}

/** A password field with a show/hide button (ASVS 2.1.12) and, for new passwords, a strength meter (2.1.8). */
export function PasswordInput({
  label,
  hint,
  strength = false,
  ...props
}: Omit<InputHTMLAttributes<HTMLInputElement>, "type"> & { label: string; hint?: ReactNode; strength?: boolean }) {
  const [shown, setShown] = useState(false);
  const value = String(props.value ?? "");
  const rating = passwordStrength(value);
  return (
    <Field label={label} hint={hint} id={props.id}>
      {(id) => (
        <>
          <div className="password-input">
            <input {...props} id={id} type={shown ? "text" : "password"} />
            <button
              type="button"
              className="password-toggle"
              aria-controls={id}
              aria-pressed={shown}
              onClick={() => setShown(!shown)}
            >
              {shown ? "Gizle" : "Göster"}
            </button>
          </div>
          {strength && value && (
            <div className="password-strength" aria-live="polite">
              <meter min={0} max={3} low={1.5} high={2.5} optimum={3} value={rating.level} aria-label="Parola gücü" />
              <span>{rating.label}</span>
            </div>
          )}
        </>
      )}
    </Field>
  );
}

export function TextArea({ label, hint, counter, ...props }: TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string;
  hint?: ReactNode;
  counter?: { value: number; max: number; min?: number };
}) {
  return (
    <Field label={label} hint={hint} counter={counter} id={props.id}>
      {(id) => <textarea {...props} id={id} />}
    </Field>
  );
}

export function Modal({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      className={`modal ${wide ? "modal-wide" : ""}`}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      aria-labelledby="modal-title"
    >
      <header className="modal-head">
        <h2 id="modal-title">{title}</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Kapat">
          ✕
        </button>
      </header>
      <div className="modal-body">{children}</div>
    </dialog>
  );
}

export function StatusBadge({ status }: { status: PostStatus }) {
  return <span className={`badge badge-${status}`}>{STATUS_LABELS[status]}</span>;
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>;
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p className="error-note" role="alert">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}

// --- Toasts ---------------------------------------------------------------

interface Toast {
  id: number;
  text: string;
  kind: "ok" | "error";
}

const ToastContext = createContext<(text: string, kind?: "ok" | "error") => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((text: string, kind: "ok" | "error" = "ok") => {
    const id = Date.now() + Math.random();
    setToasts((all) => [...all, { id, text, kind }]);
    setTimeout(() => setToasts((all) => all.filter((t) => t.id !== id)), kind === "error" ? 7000 : 3500);
  }, []);
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={`toast toast-${t.kind}`}>
            {t.text}
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export const useToast = () => useContext(ToastContext);

/** Run an async action and report failure as a toast. */
export function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const run = useCallback(
    async <T,>(action: () => Promise<T>, success?: string): Promise<T | undefined> => {
      setBusy(true);
      try {
        const result = await action();
        if (success) toast(success);
        return result;
      } catch (error) {
        toast(error instanceof ApiError || error instanceof Error ? error.message : String(error), "error");
        return undefined;
      } finally {
        setBusy(false);
      }
    },
    [toast],
  );
  return { busy, run };
}

/** Load data on mount (and when `deps` change); returns [data, error, reload]. */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setError(null);
    load().then(
      (value) => !cancelled && setData(value),
      (err) => !cancelled && setError(err),
    );
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return [data, error, () => setTick((t) => t + 1), setData] as const;
}
