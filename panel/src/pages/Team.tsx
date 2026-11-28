// The team (admins), the audit log (admins) and one's own account.
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { useSession, useUser } from "../session";
import { formatDateTime, relative } from "../time";
import { ROLE_LABELS, type AuditEntry, type Role, type SessionInfo, type SessionState, type User } from "../types";
import { Button, ErrorNote, PasswordInput, TextArea, TextInput, useAction, useLoad } from "../ui";
import { RecoveryCodes } from "./auth";

export function Team() {
  const me = useUser();
  const [users, error, reload] = useLoad(() => api.get<User[]>("/api/v1/team/users"));
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState<Role>("author");
  const { busy, run } = useAction();

  async function invite(e: FormEvent) {
    e.preventDefault();
    const done = await run(() => api.post("/api/v1/team/invites", { email, display_name: name, role }), "Davet e-postası gönderildi.");
    if (done) {
      setEmail("");
      setName("");
      reload();
    }
  }

  const patch = (user: User, body: Record<string, unknown>, message: string) =>
    run(() => api.patch(`/api/v1/team/users/${user.id}`, body).then(reload), message);

  return (
    <div className="page">
      <header className="page-head">
        <h1>Ekip</h1>
      </header>
      <section className="card">
        <h2>Davet et</h2>
        <form className="invite" onSubmit={invite}>
          <TextInput label="E-posta" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          <TextInput label="Ad soyad" required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
          <label className="field">
            <span className="field-label">Rol</span>
            <select value={role} onChange={(e) => setRole(e.target.value as Role)}>
              {Object.entries(ROLE_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit" variant="primary" busy={busy}>
            Davet gönder
          </Button>
        </form>
        <p className="muted">Yazar kendi taslaklarını yazıp incelemeye gönderir; editör her yazıyı düzenleyip yayınlar; yönetici ayrıca ekibi ve site ayarlarını yönetir.</p>
      </section>
      <ErrorNote error={error} />
      <table className="table">
        <thead>
          <tr>
            <th>Kişi</th>
            <th>Rol</th>
            <th>Durum</th>
            <th>2FA</th>
            <th>Son giriş</th>
            <th />
          </tr>
        </thead>
        <tbody>
          {users?.map((u) => {
            const self = u.id === me.id;
            return (
              <tr key={u.id}>
                <td>
                  {u.display_name}
                  <small className="muted"> {u.email}</small>
                </td>
                <td>
                  <select
                    aria-label={`${u.display_name} rolü`}
                    value={u.role}
                    disabled={self}
                    onChange={(e) => void patch(u, { role: e.target.value }, "Rol değişti.")}
                  >
                    {Object.entries(ROLE_LABELS).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                </td>
                <td>{{ invited: "Davet edildi", active: "Etkin", suspended: "Askıda" }[u.status]}</td>
                <td>{u.totp_enabled ? "✓" : "—"}</td>
                <td>{u.last_login_at ? relative(u.last_login_at) : "—"}</td>
                <td className="row">
                  {u.status === "invited" && (
                    <Button onClick={() => void run(() => api.post(`/api/v1/team/users/${u.id}/invite`), "Davet yeniden gönderildi.")}>Daveti yenile</Button>
                  )}
                  {!self && u.status === "active" && (
                    <Button
                      variant="ghost"
                      onClick={() => window.confirm(`${u.display_name} askıya alınsın mı? Tüm oturumları hemen kapanır.`) && void patch(u, { status: "suspended" }, "Hesap askıya alındı.")}
                    >
                      Askıya al
                    </Button>
                  )}
                  {!self && u.status === "suspended" && <Button onClick={() => void patch(u, { status: "active" }, "Hesap etkinleşti.")}>Etkinleştir</Button>}
                  {!self && u.totp_enabled && (
                    <Button
                      variant="ghost"
                      onClick={() =>
                        window.confirm(`${u.display_name} telefonunu kaybettiyse: 2FA sıfırlansın mı? Oturumları kapanır, bir sonraki girişte yeniden kurar.`) &&
                        void run(() => api.post(`/api/v1/team/users/${u.id}/reset-2fa`).then(reload), "2FA sıfırlandı.")
                      }
                    >
                      2FA sıfırla
                    </Button>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const ACTIONS: Record<string, string> = {
  login: "Giriş",
  "login.failed": "Başarısız giriş",
  "login.2fa_failed": "Hatalı doğrulama kodu",
  "login.password_only": "Parolayla giriş (2FA kurulmadan)",
  logout: "Çıkış",
  "password.changed": "Parola değişti",
  "password.reset_requested": "Parola sıfırlama istendi",
  "password.reset": "Parola sıfırlandı",
  "2fa.enabled": "2FA kuruldu",
  "2fa.reset": "2FA sıfırlandı",
  "2fa.recovery_code_used": "Kurtarma kodu kullanıldı",
  "invite.created": "Davet",
  "invite.accepted": "Davet kabul edildi",
  "user.updated": "Üye değişti",
  "post.created": "Yazı oluşturuldu",
  "post.updated": "Yazı değişti",
  "post.transition": "Yazının durumu değişti",
  "post.published_on_schedule": "Zamanında yayınlandı",
  "post.deleted": "Çöp kutusuna taşındı",
  "post.purged": "Kalıcı silindi",
  "media.uploaded": "Görsel yüklendi",
  "media.deleted": "Görsel silindi",
  "setting.updated": "Ayar değişti",
};

export function Audit() {
  const [before, setBefore] = useState<number | undefined>(undefined);
  const [entries, error] = useLoad(() => api.get<AuditEntry[]>("/api/v1/team/audit", { before_id: before, limit: 50 }), [before]);
  const [users] = useLoad(() => api.get<User[]>("/api/v1/team/users"));
  const name = (id: number | null) => (id === null ? "Sistem" : users?.find((u) => u.id === id)?.display_name ?? `#${id}`);
  return (
    <div className="page">
      <header className="page-head">
        <h1>Denetim kaydı</h1>
      </header>
      <p className="muted">Güvenlikle ilgili her işlem burada; kayıtlar değiştirilemez ve silinemez.</p>
      <ErrorNote error={error} />
      <table className="table">
        <thead>
          <tr>
            <th>Zaman</th>
            <th>Kim</th>
            <th>Ne</th>
            <th>Hedef</th>
            <th>Ayrıntı</th>
          </tr>
        </thead>
        <tbody>
          {entries?.map((e) => (
            <tr key={e.id}>
              <td>{formatDateTime(e.created_at)}</td>
              <td>{name(e.actor_id)}</td>
              <td>{ACTIONS[e.action] ?? e.action}</td>
              <td>{e.target_type ? `${e.target_type} ${e.target_id ?? ""}` : ""}</td>
              <td>
                <code className="details">{Object.keys(e.details).length ? JSON.stringify(e.details) : ""}</code>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="row between">
        <Button disabled={before === undefined} onClick={() => setBefore(undefined)}>
          ← En yeniler
        </Button>
        <Button disabled={(entries?.length ?? 0) < 50} onClick={() => entries?.length && setBefore(entries[entries.length - 1].id)}>
          Daha eski →
        </Button>
      </div>
    </div>
  );
}

export function Account() {
  const user = useUser();
  const { accept } = useSession();
  const [sessions, , reloadSessions] = useLoad(() => api.get<SessionInfo[]>("/api/v1/auth/sessions"));
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [avatar, setAvatar] = useState<string | null>(null);
  const [profile, setProfile] = useState({ display_name: user.display_name, bio: user.bio ?? "", website: user.website ?? "" });
  const { busy, run } = useAction();
  const { reload } = useSession();

  async function saveProfile(e: FormEvent) {
    e.preventDefault();
    const saved = await run(() => api.patch<User>("/api/v1/auth/profile", profile), "Profil kaydedildi.");
    if (saved) void reload();
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    if (next !== again) return window.alert("Yeni parolalar eşleşmiyor.");
    const state = await run(
      () => api.post<SessionState>("/api/v1/auth/password", { current_password: current, new_password: next }),
      "Parola değişti; diğer cihazlardaki oturumlar kapandı.",
    );
    if (state) {
      accept(state);
      setCurrent("");
      setNext("");
      setAgain("");
      reloadSessions();
    }
  }

  async function uploadAvatar(file: File) {
    const form = new FormData();
    form.append("file", file);
    const res = await run(() => api.put<{ avatar: string }>("/api/v1/auth/avatar", form), "Profil fotoğrafı güncellendi.");
    if (res) setAvatar(res.avatar);
  }

  return (
    <div className="page narrow">
      <header className="page-head">
        <h1>Hesabım</h1>
      </header>
      <section className="card">
        <h2>{user.display_name}</h2>
        <p className="muted">
          {user.email} · {ROLE_LABELS[user.role]}
        </p>
        <div className="row">
          {avatar && <img className="avatar" src={avatar} alt="" width={64} height={64} />}
          <label className="btn">
            Profil fotoğrafı yükle
            <input type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(e) => e.target.files?.[0] && void uploadAvatar(e.target.files[0])} />
          </label>
          <Button variant="ghost" onClick={() => void run(() => api.delete("/api/v1/auth/avatar").then(() => setAvatar(null)), "Profil fotoğrafı kaldırıldı.")}>
            Kaldır
          </Button>
        </div>
      </section>
      <section className="card">
        <h2>Yazar sayfan</h2>
        <p className="muted">
          Yazılarının altında ve <a href={`/yazar/${user.username}`} target="_blank" rel="noopener">yazar sayfanda ↗</a> görünür (en az bir yazın
          yayındaysa).
        </p>
        <form onSubmit={saveProfile}>
          <TextInput label="Görünen ad" required maxLength={100} value={profile.display_name} onChange={(e) => setProfile({ ...profile, display_name: e.target.value })} />
          <TextArea
            label="Kısa biyografi"
            rows={3}
            maxLength={300}
            counter={{ value: profile.bio.length, max: 300 }}
            value={profile.bio}
            onChange={(e) => setProfile({ ...profile, bio: e.target.value })}
          />
          <TextInput label="Web sitesi ya da profil bağlantısı (https://…)" type="url" maxLength={300} value={profile.website} onChange={(e) => setProfile({ ...profile, website: e.target.value })} />
          <Button type="submit" busy={busy}>
            Profili kaydet
          </Button>
        </form>
      </section>
      <section className="card">
        <h2>Parola</h2>
        <form onSubmit={changePassword}>
          <PasswordInput label="Şu anki parola" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} />
          <PasswordInput label="Yeni parola" strength autoComplete="new-password" required minLength={12} maxLength={128} value={next} onChange={(e) => setNext(e.target.value)} />
          <PasswordInput label="Yeni parola (tekrar)" autoComplete="new-password" required value={again} onChange={(e) => setAgain(e.target.value)} />
          <Button type="submit" busy={busy}>
            Parolayı değiştir
          </Button>
        </form>
      </section>
      <section className="card">
        <h2>Açık oturumlar</h2>
        <ul className="sessions">
          {sessions?.map((s) => (
            <li key={s.id}>
              <span>
                {s.current ? <strong>Bu tarayıcı</strong> : s.user_agent.slice(0, 80) || "Bilinmeyen tarayıcı"}
                <small className="muted"> son görülme {relative(s.last_seen_at)}</small>
              </span>
              {!s.current && <Button onClick={() => void run(() => api.delete(`/api/v1/auth/sessions/${s.id}`).then(reloadSessions), "Oturum kapatıldı.")}>Kapat</Button>}
            </li>
          ))}
        </ul>
        <Button onClick={() => void run(() => api.post("/api/v1/auth/sessions/revoke-others").then(reloadSessions), "Diğer tüm oturumlar kapatıldı.")}>
          Diğer tüm cihazlardan çık
        </Button>
      </section>
      <section className="card">
        <h2>Kurtarma kodları</h2>
        {codes ? (
          <RecoveryCodes codes={codes} />
        ) : (
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault();
              void run(() => api.post<string[]>("/api/v1/auth/2fa/recovery-codes", { code }), "Yeni kodlar oluşturuldu; eskiler artık çalışmaz.").then(
                (c) => c && (setCodes(c), setCode("")),
              );
            }}
          >
            <TextInput label="Doğrulama uygulamasındaki kod" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} />
            <Button type="submit" disabled={code.length < 6}>
              Yeni kurtarma kodları oluştur
            </Button>
          </form>
        )}
      </section>
    </div>
  );
}
