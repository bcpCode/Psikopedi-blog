// Screens shown before the panel opens: sign-in, 2FA, invitations, password reset.
import QRCode from "qrcode";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "../api";
import { Link, useRouter } from "../router";
import { useSession } from "../session";
import type { SessionState } from "../types";
import { Button, ErrorNote, TextInput } from "../ui";

function AuthCard({ title, children, footer }: { title: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <main className="auth">
      <div className="auth-card">
        <div className="auth-brand" aria-hidden="true">
          <span className="brand-heart">♥</span> Psiko<span>pedi</span>
        </div>
        <h1>{title}</h1>
        {children}
      </div>
      {footer && <div className="auth-footer">{footer}</div>}
    </main>
  );
}

// --- Sign in ---------------------------------------------------------------

type Challenge = { status: "mfa_required"; ticket: string; expires_in: number };

export function Login() {
  const { accept } = useSession();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [remember, setRemember] = useState(false);
  const [ticket, setTicket] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (!ticket) {
        const res = await api.post<SessionState | Challenge>("/api/v1/auth/login", { email, password, remember });
        if (res.status === "mfa_required") setTicket(res.ticket);
        else accept(res);
      } else {
        const body = useRecovery ? { ticket, recovery_code: code.trim() } : { ticket, code: code.replace(/\s/g, "") };
        accept(await api.post<SessionState>("/api/v1/auth/login/2fa", body));
      }
    } catch (err) {
      setError(err);
      if (err instanceof ApiError && err.status === 401 && ticket && err.message.includes("baştan")) {
        setTicket(null);
        setCode("");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard
      title={ticket ? "Doğrulama kodu" : "Panele giriş"}
      footer={<Link to="/sifremi-unuttum">Parolamı unuttum</Link>}
    >
      <form onSubmit={submit}>
        {!ticket ? (
          <>
            <TextInput label="E-posta" type="email" autoComplete="username" required value={email} onChange={(e) => setEmail(e.target.value)} />
            <TextInput label="Parola" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
            <label className="check">
              <input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> Bu cihazda 14 gün açık kalsın
            </label>
          </>
        ) : (
          <>
            <p className="muted">
              {useRecovery ? "Kurtarma kodlarından birini yaz (her kod bir kez çalışır)." : "Doğrulama uygulamandaki 6 haneli kodu yaz."}
            </p>
            <TextInput
              label={useRecovery ? "Kurtarma kodu" : "Kod"}
              autoComplete="one-time-code"
              inputMode={useRecovery ? "text" : "numeric"}
              autoFocus
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
            <button type="button" className="link-btn" onClick={() => setUseRecovery(!useRecovery)}>
              {useRecovery ? "Uygulamadaki kodu kullan" : "Telefonum yanımda değil: kurtarma kodu kullan"}
            </button>
          </>
        )}
        <ErrorNote error={error} />
        <Button type="submit" variant="primary" busy={busy} className="wide">
          {ticket ? "Doğrula" : "Giriş yap"}
        </Button>
      </form>
    </AuthCard>
  );
}

// --- 2FA setup -------------------------------------------------------------

export function SetupTwoFactor() {
  const { accept, signOut, user } = useSession();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [next, setNext] = useState<SessionState | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.post<{ secret: string; otpauth_uri: string }>("/api/v1/auth/2fa/setup").then(async (res) => {
      setSetup(res);
      setQr(await QRCode.toDataURL(res.otpauth_uri, { margin: 1, width: 220 }));
    }, setError);
  }, []);

  async function confirm(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api.post<{ recovery_codes: string[]; session: SessionState }>("/api/v1/auth/2fa/confirm", { code: code.replace(/\s/g, "") });
      setCodes(res.recovery_codes);
      setNext(res.session);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  if (codes && next) {
    return (
      <AuthCard title="Kurtarma kodların">
        <RecoveryCodes codes={codes} />
        <Button variant="primary" className="wide" onClick={() => accept(next)}>
          Kodları kaydettim, panele geç
        </Button>
      </AuthCard>
    );
  }

  return (
    <AuthCard title="İki aşamalı doğrulamayı kur" footer={<button className="link-btn" onClick={() => void signOut()}>Çıkış yap</button>}>
      <p className="muted">
        Merhaba {user?.display_name}. Hesabını korumak için panel her girişte telefonundaki bir doğrulama uygulamasından kod ister
        (Google Authenticator, Microsoft Authenticator, 1Password…).
      </p>
      <ol className="steps">
        <li>Uygulamada yeni hesap ekle ve bu kodu tara:</li>
      </ol>
      {qr ? <img className="qr" src={qr} alt="Doğrulama uygulaması için QR kodu" width={220} height={220} /> : <p>…</p>}
      {setup && (
        <details className="secret">
          <summary>Tarayamıyorum: kodu elle gir</summary>
          <code>{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
        </details>
      )}
      <form onSubmit={confirm}>
        <ol className="steps" start={2}>
          <li>Uygulamanın gösterdiği 6 haneli kodu yaz:</li>
        </ol>
        <TextInput label="Kod" inputMode="numeric" autoComplete="one-time-code" required value={code} onChange={(e) => setCode(e.target.value)} />
        <ErrorNote error={error} />
        <Button type="submit" variant="primary" busy={busy} className="wide">
          Doğrula ve kur
        </Button>
      </form>
    </AuthCard>
  );
}

export function RecoveryCodes({ codes }: { codes: string[] }) {
  const text = `Psikopedi panel kurtarma kodları\n\n${codes.join("\n")}\n\nHer kod bir kez kullanılabilir.\n`;
  const download = () => {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "psikopedi-kurtarma-kodlari.txt";
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="recovery">
      <p>
        Telefonuna erişemezsen bu kodlarla girebilirsin. Her biri <strong>bir kez</strong> çalışır ve bir daha gösterilmez: şimdi güvenli bir
        yere kaydet.
      </p>
      <ul className="codes">
        {codes.map((c) => (
          <li key={c}>
            <code>{c}</code>
          </li>
        ))}
      </ul>
      <div className="row">
        <Button onClick={download}>İndir (.txt)</Button>
        <Button onClick={() => void navigator.clipboard.writeText(text)}>Kopyala</Button>
      </div>
    </div>
  );
}

// --- Invitation ------------------------------------------------------------

export function AcceptInvite() {
  const { hash } = useRouter();
  const { accept } = useSession();
  const [invite, setInvite] = useState<{ email: string; display_name: string; role: string } | null>(null);
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!hash) {
      setError(new Error("Davet bağlantısı eksik; e-postadaki bağlantıyı yeniden aç."));
      return;
    }
    api.post<typeof invite>("/api/v1/auth/invites/lookup", { token: hash }).then(setInvite, setError);
  }, [hash]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password !== again) return setError(new Error("Parolalar eşleşmiyor."));
    setBusy(true);
    setError(null);
    try {
      const state = await api.post<SessionState>("/api/v1/auth/invites/accept", { token: hash, password });
      window.history.replaceState(null, "", "/panel/"); // the token leaves the address bar
      accept(state);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Ekibe hoş geldin">
      {invite && (
        <p className="muted">
          {invite.display_name}, <strong>{invite.email}</strong> için bir parola belirle. Ardından iki aşamalı doğrulamayı kuracaksın.
        </p>
      )}
      <form onSubmit={submit}>
        <PasswordPair password={password} again={again} setPassword={setPassword} setAgain={setAgain} />
        <ErrorNote error={error} />
        <Button type="submit" variant="primary" busy={busy} disabled={!invite} className="wide">
          Hesabımı aç
        </Button>
      </form>
    </AuthCard>
  );
}

function PasswordPair(props: { password: string; again: string; setPassword: (v: string) => void; setAgain: (v: string) => void }) {
  return (
    <>
      <TextInput
        label="Yeni parola"
        type="password"
        autoComplete="new-password"
        required
        minLength={12}
        maxLength={128}
        hint="En az 12 karakter. Birkaç kelimelik bir cümle hem güçlü hem akılda kalıcıdır."
        value={props.password}
        onChange={(e) => props.setPassword(e.target.value)}
      />
      <TextInput label="Parola (tekrar)" type="password" autoComplete="new-password" required value={props.again} onChange={(e) => props.setAgain(e.target.value)} />
    </>
  );
}

// --- Password reset --------------------------------------------------------

export function ForgotPassword() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      setSent((await api.post<{ detail: string }>("/api/v1/auth/password-reset", { email })).detail);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Parola sıfırlama" footer={<Link to="/">Girişe dön</Link>}>
      {sent ? (
        <p>{sent} Bağlantı 30 dakika geçerli.</p>
      ) : (
        <form onSubmit={submit}>
          <TextInput label="E-posta" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <ErrorNote error={error} />
          <Button type="submit" variant="primary" busy={busy} className="wide">
            Sıfırlama bağlantısı gönder
          </Button>
        </form>
      )}
    </AuthCard>
  );
}

export function ResetPassword() {
  const { hash, navigate } = useRouter();
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (password !== again) return setError(new Error("Parolalar eşleşmiyor."));
    setBusy(true);
    setError(null);
    try {
      await api.post("/api/v1/auth/password-reset/confirm", { token: hash, new_password: password });
      window.history.replaceState(null, "", "/panel/sifre-sifirla");
      setDone(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title="Yeni parola">
      {done ? (
        <>
          <p>Parolan değişti; tüm cihazlardaki oturumların kapandı. Yeni parolan ve doğrulama koduyla giriş yapabilirsin.</p>
          <Button variant="primary" className="wide" onClick={() => navigate("/", { replace: true })}>
            Girişe git
          </Button>
        </>
      ) : (
        <form onSubmit={submit}>
          <PasswordPair password={password} again={again} setPassword={setPassword} setAgain={setAgain} />
          <ErrorNote error={error} />
          <Button type="submit" variant="primary" busy={busy} disabled={!hash} className="wide">
            Parolayı değiştir
          </Button>
        </form>
      )}
    </AuthCard>
  );
}
