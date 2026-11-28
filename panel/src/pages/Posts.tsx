// The dashboard and the list of posts.
import { useState } from "react";
import { api } from "../api";
import { Link } from "../router";
import { useUser } from "../session";
import { formatDateTime, relative } from "../time";
import { can, STATUS_LABELS, type Category, type CommentStats, type PostListItem, type PostStatus } from "../types";
import { Button, Empty, ErrorNote, StatusBadge, useAction, useLoad } from "../ui";

export function Dashboard() {
  const user = useUser();
  const editor = can.writeAny(user.role);
  const [stats] = useLoad(() => api.get<Record<PostStatus, number>>("/api/v1/admin/stats"));
  const [review] = useLoad(() => api.get<PostListItem[]>("/api/v1/admin/posts", { status: "in_review", limit: 8 }));
  const [scheduled] = useLoad(() => api.get<PostListItem[]>("/api/v1/admin/posts", { status: "scheduled", limit: 8 }));
  const [drafts] = useLoad(() => api.get<PostListItem[]>("/api/v1/admin/posts", { status: "draft", limit: 8 }));

  return (
    <div className="page">
      <header className="page-head">
        <h1>Merhaba, {user.display_name.split(" ")[0]}</h1>
        <Link to="/yazilar/yeni" className="btn btn-primary">
          + Yeni yazı
        </Link>
      </header>
      <ul className="stat-cards">
        {(Object.keys(STATUS_LABELS) as PostStatus[]).map((s) => (
          <li key={s} className={`stat stat-${s}`}>
            <Link to={`/yazilar?durum=${s}`}>
              <strong>{stats?.[s] ?? "…"}</strong>
              <span>{STATUS_LABELS[s]}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="columns">
        <PostBox title={editor ? "İnceleme bekleyenler" : "İncelemedeki yazılarım"} posts={review} empty="İnceleme bekleyen yazı yok." />
        <PostBox title="Zamanlananlar" posts={scheduled} empty="Zamanlanmış yazı yok." when="scheduled_at" />
        <PostBox title={editor ? "Son taslaklar" : "Taslaklarım"} posts={drafts} empty="Taslak yok." />
      </div>
      <ReadsBox />
      {can.moderate(user.role) && <CommentBox />}
    </div>
  );
}

function ReadsBox() {
  const [data] = useLoad(() => api.get<{ days: number; posts: { id: number; title: string; slug: string; reads: number }[] }>("/api/v1/admin/stats/reads"));
  if (!data) return null;
  return (
    <section className="card">
      <h2>En çok okunanlar (son {data.days} gün)</h2>
      {data.posts.length === 0 && <Empty>Henüz okunma kaydı yok.</Empty>}
      <ol className="post-mini">
        {data.posts.map((p) => (
          <li key={p.id}>
            <Link to={`/yazilar/${p.id}`}>{p.title}</Link>
            <small>{p.reads} okunma</small>
          </li>
        ))}
      </ol>
      <p className="muted">Çerezsiz sayılır: sayfası birkaç saniye açık kalan her ziyaret, aynı adresten 30 dakikada bir.</p>
    </section>
  );
}

function CommentBox() {
  const [stats] = useLoad(() => api.get<CommentStats>("/api/v1/admin/comments/stats"));
  if (!stats) return null;
  return (
    <section className="card">
      <h2>Yorumlar ve beğeniler</h2>
      <p>
        {stats.pending ? (
          <Link to="/yorumlar">
            <strong>{stats.pending}</strong> yorum onay bekliyor{stats.flagged ? `, ${stats.flagged} tanesi şüpheli` : ""} →
          </Link>
        ) : (
          "Onay bekleyen yorum yok."
        )}
      </p>
      {stats.like_spikes.length > 0 && (
        <div className="warning" role="note">
          <strong>Olağandışı beğeni:</strong> son bir saatte {stats.spike_threshold}&apos;den fazla beğeni alan yazılar. Bir bot olabilir; sayılar
          yine de tarayıcı başına birdir.
          <ul>
            {stats.like_spikes.map((s) => (
              <li key={s.post_id}>
                <Link to={`/yazilar/${s.post_id}`}>{s.title}</Link>: {s.likes_last_hour}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function PostBox({ title, posts, empty, when }: { title: string; posts: PostListItem[] | null; empty: string; when?: "scheduled_at" }) {
  return (
    <section className="card">
      <h2>{title}</h2>
      {posts?.length === 0 && <Empty>{empty}</Empty>}
      <ul className="post-mini">
        {posts?.map((p) => (
          <li key={p.id}>
            <Link to={`/yazilar/${p.id}`}>{p.title}</Link>
            <small>
              {p.author.name} · {when ? formatDateTime(p[when]) : relative(p.updated_at)}
            </small>
          </li>
        ))}
      </ul>
    </section>
  );
}

const PAGE = 30;

export function PostList() {
  const user = useUser();
  const editor = can.writeAny(user.role);
  const params = new URLSearchParams(window.location.search);
  const [status, setStatus] = useState<string>(params.get("durum") ?? "");
  const [category, setCategory] = useState("");
  const [author, setAuthor] = useState("");
  const [q, setQ] = useState("");
  const [trash, setTrash] = useState(false);
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const { busy, run } = useAction();

  const [posts, error, reload] = useLoad(
    () => api.get<PostListItem[]>("/api/v1/admin/posts", { status, category, author_id: author, q, trash, limit: PAGE, offset }),
    [status, category, author, q, trash, offset],
  );
  const [categories] = useLoad(() => api.get<Category[]>("/api/v1/admin/categories"));
  const [team] = useLoad(() => (editor ? api.get<{ id: number; display_name: string }[]>("/api/v1/team/directory") : Promise.resolve([])));

  const toggle = (id: number) => setSelected((s) => (s.has(id) ? (s.delete(id), new Set(s)) : new Set(s).add(id)));

  async function bulk(kind: "archive" | "category" | "undelete" | "purge", value?: string) {
    const ids = [...selected];
    const labels = { archive: "arşivlensin", category: "taşınsın", undelete: "geri alınsın", purge: "KALICI olarak silinsin (geri alınamaz)" };
    if (!window.confirm(`${ids.length} yazı ${labels[kind]} mı?`)) return;
    await run(async () => {
      for (const id of ids) {
        if (kind === "archive") await api.post(`/api/v1/admin/posts/${id}/transition`, { action: "archive" });
        if (kind === "undelete") await api.post(`/api/v1/admin/posts/${id}/undelete`);
        if (kind === "purge") await api.delete(`/api/v1/admin/posts/${id}`, { permanent: true });
        if (kind === "category") {
          const post = await api.get<{ version: number }>(`/api/v1/admin/posts/${id}`);
          await api.patch(`/api/v1/admin/posts/${id}`, { version: post.version, category: value, minor: true });
        }
      }
    }, "Toplu işlem tamamlandı.");
    setSelected(new Set());
    reload();
  }

  return (
    <div className="page">
      <header className="page-head">
        <h1>{trash ? "Çöp kutusu" : "Yazılar"}</h1>
        <div className="row">
          <Button variant="ghost" onClick={() => (setTrash(!trash), setOffset(0), setSelected(new Set()))}>
            {trash ? "← Yazılara dön" : "Çöp kutusu"}
          </Button>
          <Link to="/yazilar/yeni" className="btn btn-primary">
            + Yeni yazı
          </Link>
        </div>
      </header>
      <div className="filters">
        <input type="search" placeholder="Başlıkta ara" value={q} onChange={(e) => (setQ(e.target.value), setOffset(0))} aria-label="Başlıkta ara" />
        <select value={status} onChange={(e) => (setStatus(e.target.value), setOffset(0))} aria-label="Durum">
          <option value="">Tüm durumlar</option>
          {Object.entries(STATUS_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select value={category} onChange={(e) => (setCategory(e.target.value), setOffset(0))} aria-label="Kategori">
          <option value="">Tüm kategoriler</option>
          {categories?.map((c) => (
            <option key={c.slug} value={c.slug}>
              {c.name}
            </option>
          ))}
        </select>
        {editor && (
          <select value={author} onChange={(e) => (setAuthor(e.target.value), setOffset(0))} aria-label="Yazar">
            <option value="">Tüm yazarlar</option>
            {team?.map((m) => (
              <option key={m.id} value={m.id}>
                {m.display_name}
              </option>
            ))}
          </select>
        )}
      </div>
      {selected.size > 0 && editor && (
        <div className="bulk" role="region" aria-label="Toplu işlem">
          <strong>{selected.size} seçili</strong>
          {trash ? (
            <>
              <Button busy={busy} onClick={() => void bulk("undelete")}>Geri al</Button>
              {can.purge(user.role) && <Button variant="danger" busy={busy} onClick={() => void bulk("purge")}>Kalıcı sil</Button>}
            </>
          ) : (
            <>
              <Button busy={busy} onClick={() => void bulk("archive")}>Arşivle (yayındakiler)</Button>
              <select aria-label="Kategoriye taşı" value="" onChange={(e) => e.target.value && void bulk("category", e.target.value)}>
                <option value="">Kategoriye taşı…</option>
                {categories?.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </select>
            </>
          )}
        </div>
      )}
      <ErrorNote error={error} />
      {posts?.length === 0 && <Empty>Bu filtreyle yazı yok.</Empty>}
      {!!posts?.length && (
        <table className="table">
          <thead>
            <tr>
              {editor && <th aria-label="Seç" />}
              <th>Başlık</th>
              <th>Durum</th>
              <th>Kategori</th>
              <th>Yazar</th>
              <th>Son değişiklik</th>
            </tr>
          </thead>
          <tbody>
            {posts.map((p) => (
              <tr key={p.id}>
                {editor && (
                  <td>
                    <input type="checkbox" aria-label={`${p.title} seç`} checked={selected.has(p.id)} onChange={() => toggle(p.id)} />
                  </td>
                )}
                <td>
                  <Link to={`/yazilar/${p.id}`}>{p.title}</Link>
                  {p.is_featured && <span className="tag-featured">öne çıkan</span>}
                </td>
                <td>
                  <StatusBadge status={p.status} />
                  {p.status === "scheduled" && <small> {formatDateTime(p.scheduled_at)}</small>}
                </td>
                <td>{categories?.find((c) => c.slug === p.category)?.name ?? p.category}</td>
                <td>{p.author.name}</td>
                <td>{relative(p.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <div className="row between">
        <Button disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
          ← Önceki
        </Button>
        <Button disabled={(posts?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>
          Sonraki →
        </Button>
      </div>
    </div>
  );
}

