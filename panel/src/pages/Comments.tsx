// Comment moderation: every reader comment waits here until someone approves it.
import { useState } from "react";
import { api } from "../api";
import { Link } from "../router";
import { relative } from "../time";
import type { AdminComment } from "../types";
import { Button, Empty, ErrorNote, useAction, useLoad } from "../ui";

const FLAG_LABELS: Record<string, string> = {
  words: "Uygunsuz kelime",
  duplicate: "Aynı metin daha önce geldi",
  links: "Çok bağlantı",
};
const PAGE = 50;

export function Comments() {
  const [tab, setTab] = useState<"pending" | "approved">("pending");
  const [limit, setLimit] = useState(PAGE);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [items, error, reload] = useLoad(
    () => api.get<AdminComment[]>("/api/v1/admin/comments", { status: tab, limit }),
    [tab, limit],
  );
  const { busy, run } = useAction();

  const switchTab = (next: "pending" | "approved") => {
    setTab(next);
    setLimit(PAGE);
    setSelected(new Set());
  };
  const toggle = (id: number) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const done = () => {
    setSelected(new Set());
    reload();
  };

  const bulk = async (action: "approve" | "delete") => {
    if (action === "delete" && !window.confirm(`${selected.size} yorum (ve yanıtları) kalıcı olarak silinsin mi?`)) return;
    const result = await run(
      () => api.post<{ done: number[]; skipped: number[] }>("/api/v1/admin/comments/bulk", { ids: [...selected], action }),
      action === "approve" ? "Seçilen yorumlar onaylandı." : "Seçilen yorumlar silindi.",
    );
    if (result?.skipped.length) window.alert(`${result.skipped.length} yanıt atlandı: önce yanıtladıkları yorumu onayla.`);
    done();
  };

  return (
    <div className="page">
      <header className="page-head">
        <h1>Yorumlar</h1>
        <div className="seg" role="group" aria-label="Hangi yorumlar">
          <button type="button" aria-pressed={tab === "pending"} onClick={() => switchTab("pending")}>
            Onay bekleyen
          </button>
          <button type="button" aria-pressed={tab === "approved"} onClick={() => switchTab("approved")}>
            Yayında
          </button>
        </div>
      </header>
      <p className="muted">
        Okur yorumları onaylanmadan sitede görünmez. Şüpheli görünenler (uygunsuz kelime, tekrar, çok bağlantı) en üstte. Yanıt yazarsan
        senin adınla ve "Yazar" rozetiyle hemen yayınlanır; bekleyen bir yoruma yanıt onu da onaylar.
      </p>
      {selected.size > 0 && (
        <div className="bulk" role="region" aria-label="Toplu işlem">
          <strong>{selected.size} seçili</strong>
          {tab === "pending" && (
            <Button variant="primary" busy={busy} onClick={() => void bulk("approve")}>
              Onayla
            </Button>
          )}
          <Button variant="danger" busy={busy} onClick={() => void bulk("delete")}>
            Sil
          </Button>
        </div>
      )}
      <ErrorNote error={error} />
      {items?.length === 0 && <Empty>{tab === "pending" ? "Onay bekleyen yorum yok." : "Yayında yorum yok."}</Empty>}
      <ul className="comment-queue">
        {items?.map((c) => (
          <CommentCard key={c.id} comment={c} checked={selected.has(c.id)} onToggle={() => toggle(c.id)} onChange={done} />
        ))}
      </ul>
      {items?.length === limit && (
        <p>
          <Button onClick={() => setLimit(limit + PAGE)}>Daha fazla göster</Button>
        </p>
      )}
    </div>
  );
}

function CommentCard({
  comment: c,
  checked,
  onToggle,
  onChange,
}: {
  comment: AdminComment;
  checked: boolean;
  onToggle: () => void;
  onChange: () => void;
}) {
  const { busy, run } = useAction();
  const [replying, setReplying] = useState(false);
  const [answer, setAnswer] = useState("");

  const approve = async () => {
    await run(() => api.post(`/api/v1/admin/comments/${c.id}/approve`), "Yorum onaylandı.");
    onChange();
  };
  const remove = async () => {
    if (!window.confirm("Yorum (ve varsa yanıtları) kalıcı olarak silinsin mi?")) return;
    await run(() => api.delete(`/api/v1/admin/comments/${c.id}`), "Yorum silindi.");
    onChange();
  };
  const reply = async () => {
    const saved = await run(() => api.post(`/api/v1/admin/comments/${c.id}/reply`, { body: answer }), "Yanıtın yayınlandı.");
    if (saved) {
      setAnswer("");
      setReplying(false);
      onChange();
    }
  };

  return (
    <li className={`card comment-card ${c.flags.length ? "is-flagged" : ""}`}>
      <div className="row between">
        <label className="check">
          <input type="checkbox" checked={checked} onChange={onToggle} aria-label={`${c.author_name} yorumunu seç`} />
          <strong>{c.author_name}</strong>
          {c.is_team && <span className="badge">Ekip</span>}
        </label>
        <small className="muted">{relative(c.created_at)}</small>
      </div>
      {c.flags.length > 0 && (
        <ul className="chips" aria-label="Uyarılar">
          {c.flags.map((f) => (
            <li key={f} className="badge badge-flag">
              {FLAG_LABELS[f] ?? f}
            </li>
          ))}
        </ul>
      )}
      <p className="muted comment-on">
        <Link to={`/yazilar/${c.post_id}`}>{c.post_title}</Link> ·{" "}
        <a href={`/yazi/${c.post_slug}#yorumlar`} target="_blank" rel="noopener">
          sitede aç ↗
        </a>
      </p>
      {c.parent_excerpt && <blockquote className="comment-parent">Yanıtladığı yorum: {c.parent_excerpt}</blockquote>}
      <p className="comment-text">{c.body}</p>
      <div className="row">
        {c.status === "pending" && (
          <Button variant="primary" busy={busy} onClick={() => void approve()}>
            Onayla
          </Button>
        )}
        {!c.is_team && (
          <Button busy={busy} onClick={() => setReplying(!replying)} aria-expanded={replying}>
            Yanıtla
          </Button>
        )}
        <Button variant="danger" busy={busy} onClick={() => void remove()}>
          Sil
        </Button>
      </div>
      {replying && (
        <div className="comment-reply">
          <label htmlFor={`yanit-${c.id}`}>Yanıtın (senin adınla yayınlanır)</label>
          <textarea id={`yanit-${c.id}`} rows={3} maxLength={2000} value={answer} onChange={(e) => setAnswer(e.target.value)} />
          <div className="row">
            <Button variant="primary" busy={busy} disabled={!answer.trim()} onClick={() => void reply()}>
              Yanıtı yayınla
            </Button>
            <Button variant="ghost" onClick={() => setReplying(false)}>
              Vazgeç
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}
