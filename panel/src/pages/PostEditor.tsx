// Writing and publishing one post.
import { diffWords } from "diff";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../api";
import { Editor, type Doc } from "../editor/Editor";
import { MediaPicker } from "../editor/MediaPicker";
import { setNavigationGuard, useRouter } from "../router";
import { useUser } from "../session";
import { fromLocalInput, formatDateTime, formatTime, toLocalInput } from "../time";
import { can, type Category, type Check, type Post, type Revision, type RevisionFull, type Source, type TagWithCount } from "../types";
import { Button, ErrorNote, Field, Modal, StatusBadge, TextArea, TextInput, useAction, useLoad, useToast } from "../ui";

interface Draft {
  title: string;
  excerpt: string;
  content_json: Doc | null;
  category: string;
  tags: string[];
  cover_media_id: string | null;
  cover_alt: string;
  slug: string;
  meta_title: string;
  meta_description: string;
  canonical_url: string;
  noindex: boolean;
  allow_comments: boolean;
  sources: Source[];
}

type Field_ = keyof Draft;

function fromPost(post: Post): Draft {
  return {
    title: post.title,
    excerpt: post.excerpt,
    content_json: post.content_json,
    category: post.category,
    tags: post.tags.map((t) => t.name),
    cover_media_id: post.cover_media_id,
    cover_alt: post.cover_alt,
    slug: post.slug,
    meta_title: post.meta_title,
    meta_description: post.meta_description,
    canonical_url: post.canonical_url,
    noindex: post.noindex,
    allow_comments: post.allow_comments,
    sources: post.sources,
  };
}

const AUTOSAVE_MS = 3000;

// The id of a post this editor just created. Its route keeps the same editor
// instance (App.tsx), so typing during the first save is not lost.
export const created = { id: null as number | null };
const SITE = window.location.origin;

export function PostEditor({ id }: { id: number | null }) {
  const user = useUser();
  const toast = useToast();
  const { navigate } = useRouter();
  const editor = can.writeAny(user.role);

  const [post, setPost] = useState<Post | null>(null);
  const postRef = useRef<Post | null>(null);
  postRef.current = post;
  const [draft, setDraft] = useState<Draft | null>(null);
  const [dirty, setDirty] = useState<Set<Field_>>(new Set());
  const [saving, setSaving] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [conflict, setConflict] = useState(false);
  const [minor, setMinor] = useState(false);
  const [checks, setChecks] = useState<{ ready: boolean; checks: Check[] } | null>(null);
  const [modal, setModal] = useState<null | "cover" | "preview" | "revisions" | "schedule">(null);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [editorKey, setEditorKey] = useState(0);
  const { busy, run } = useAction();

  const [categories] = useLoad(() => api.get<Category[]>("/api/v1/admin/categories"));
  const [allTags] = useLoad(() => api.get<TagWithCount[]>("/api/v1/admin/tags"));

  const loadChecklist = useCallback(async (postId: number) => {
    setChecks(await api.get(`/api/v1/admin/posts/${postId}/checklist`));
  }, []);

  // Load the post (or start a blank one).
  useEffect(() => {
    setLoadError(null);
    if (id !== null && id === created.id && postRef.current?.id === id) return; // just created here
    if (id === null) {
      created.id = null;
      setEditorKey((k) => k + 1);
      setPost(null);
      setDraft({
        title: "", excerpt: "", content_json: null, category: "", tags: [], cover_media_id: null, cover_alt: "", slug: "",
        meta_title: "", meta_description: "", canonical_url: "", noindex: false, allow_comments: true, sources: [],
      }); // fmt: skip
      return;
    }
    api.get<Post>(`/api/v1/admin/posts/${id}`).then((p) => {
      setPost(p);
      setDraft(fromPost(p));
      setDirty(new Set());
      setConflict(false);
      setEditorKey((k) => k + 1);
      void loadChecklist(p.id);
    }, setLoadError);
  }, [id, loadChecklist]);

  useEffect(() => {
    if (draft && !draft.category && categories?.[0]) setDraft((d) => d && { ...d, category: categories[0].slug });
  }, [categories, draft]);

  const readOnly = !!post && (post.deleted_at !== null || (!editor && !["draft", "in_review"].includes(post.status)));
  const live = post?.status === "published";

  const update = <K extends Field_>(field: K, value: Draft[K]) => {
    setDraft((d) => (d ? { ...d, [field]: value } : d));
    setDirty((s) => new Set(s).add(field));
    setSaving("idle");
  };

  // Leaving with unsaved changes asks first.
  useEffect(() => {
    const unsaved = dirty.size > 0;
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (unsaved) e.preventDefault();
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    setNavigationGuard(unsaved ? () => window.confirm("Kaydedilmemiş değişiklikler var. Sayfadan çıkılsın mı?") : null);
    return () => {
      window.removeEventListener("beforeunload", onBeforeUnload);
      setNavigationGuard(null);
    };
  }, [dirty]);

  const saveRef = useRef<() => Promise<Post | null>>(async () => null);
  const draftRef = useRef<Draft | null>(null);
  draftRef.current = draft;

  const save = useCallback(async (): Promise<Post | null> => {
    if (!draft || conflict) return post;
    if (!draft.title.trim()) {
      setSaving("error");
      toast("Kaydetmek için bir başlık yaz.", "error");
      return null;
    }
    setSaving("saving");
    try {
      let saved: Post;
      if (!post) {
        const body: Record<string, unknown> = { ...draft, slug: draft.slug || undefined };
        if (!draft.content_json) delete body.content_json;
        saved = await api.post<Post>("/api/v1/admin/posts", body);
        // Fields changed while the request was on its way stay dirty and go in the next save.
        setDirty((now) => new Set([...now].filter((f) => draftRef.current?.[f] !== body[f])));
        created.id = saved.id;
        postRef.current = saved;
        setNavigationGuard(null);
        navigate(`/yazilar/${saved.id}`, { replace: true });
      } else {
        if (!dirty.size) return post;
        const body: Record<string, unknown> = { version: post.version, minor };
        for (const field of dirty) body[field] = draft[field];
        saved = await api.patch<Post>(`/api/v1/admin/posts/${post.id}`, body);
        setDirty((now) => new Set([...now].filter((f) => draftRef.current?.[f] !== body[f])));
      }
      setPost(saved);
      setDraft((d) => (d ? { ...d, slug: saved.slug } : d));
      setSaving("saved");
      setSavedAt(new Date());
      void loadChecklist(saved.id);
      return saved;
    } catch (error) {
      setSaving("error");
      if (error instanceof ApiError && error.status === 409) setConflict(true);
      else toast((error as Error).message, "error");
      return null;
    }
  }, [draft, post, dirty, minor, conflict, navigate, toast, loadChecklist]);
  saveRef.current = save;

  // Autosave drafts a few seconds after the last change. Published posts are
  // saved by hand: their changes go live at once.
  useEffect(() => {
    if (!dirty.size || live || readOnly || conflict) return;
    const timer = setTimeout(() => void saveRef.current(), AUTOSAVE_MS);
    return () => clearTimeout(timer);
  }, [dirty, draft, live, readOnly, conflict]);

  // Ctrl+S saves.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void saveRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  async function act(action: string, extra: Record<string, unknown> = {}) {
    const saved = dirty.size ? await save() : post;
    if (!saved) return;
    const result = await run(() => api.post<Post>(`/api/v1/admin/posts/${saved.id}/transition`, { action, ...extra }), "Durum güncellendi.");
    if (result) {
      setPost(result);
      void loadChecklist(result.id);
    }
  }

  async function trash() {
    if (!post || !window.confirm("Yazı çöp kutusuna taşınsın mı? Siteden hemen kalkar; çöp kutusundan geri alınabilir.")) return;
    if (await run(() => api.delete(`/api/v1/admin/posts/${post.id}`), "Yazı çöp kutusuna taşındı.")) {
      setNavigationGuard(null);
      navigate("/yazilar");
    }
  }

  if (loadError) return <ErrorNote error={loadError} />;
  if (!draft) return <p>Yükleniyor…</p>;

  const focus = (field: string) => document.getElementById(`f-${field}`)?.focus();
  const status = post?.status ?? "draft";
  const ready = checks?.ready ?? false;

  return (
    <div className="post-editor">
      <div className="post-main">
        {conflict && (
          <div className="banner banner-error" role="alert">
            Bu yazı sen açtıktan sonra başka bir yerde değişti; üzerine yazmamak için kaydetmeyi durdurdum.
            <Button
              onClick={() => {
                setConflict(false);
                setDirty(new Set());
                if (post) api.get<Post>(`/api/v1/admin/posts/${post.id}`).then((p) => (setPost(p), setDraft(fromPost(p)), setEditorKey((k) => k + 1)));
              }}
            >
              Güncel hâli yükle (değişikliklerim silinsin)
            </Button>
          </div>
        )}
        {readOnly && post && (
          <div className="banner">
            {post.deleted_at ? "Bu yazı çöp kutusunda; düzenlemek için önce geri al." : "Yayına çıkmış bir yazıyı yalnızca editörler değiştirebilir."}
          </div>
        )}
        {post && !post.content_json && post.content_html && (
          <div className="banner">Bu yazı eski biçimde kaydedilmiş. Düzenleyip kaydettiğinde editörün biçimine dönüşür; görünümünü önizlemede kontrol et.</div>
        )}
        <input
          id="f-title"
          className="title-input"
          placeholder="Başlık"
          maxLength={200}
          value={draft.title}
          disabled={readOnly}
          onChange={(e) => update("title", e.target.value)}
          aria-label="Başlık"
        />
        <TextArea
          id="f-excerpt"
          label="Özet (kartlarda ve aramada görünür)"
          rows={2}
          maxLength={500}
          counter={{ value: draft.excerpt.length, max: 160, min: 50 }}
          value={draft.excerpt}
          disabled={readOnly}
          onChange={(e) => update("excerpt", e.target.value)}
        />
        <div id="f-content" tabIndex={-1}>
          <Editor
            key={editorKey}
            initial={draft.content_json}
            initialHtml={post?.content_json ? undefined : post?.content_html}
            editable={!readOnly}
            onChange={(doc) => update("content_json", doc)}
          />
        </div>
        <SeoPanel draft={draft} post={post} update={update} disabled={readOnly} />
      </div>

      <aside className="post-side">
        <section className="card">
          <div className="row between">
            <StatusBadge status={status} />
            <SaveState state={saving} at={savedAt} dirty={dirty.size > 0} />
          </div>
          {post?.scheduled_at && <p className="muted">Yayın zamanı: {formatDateTime(post.scheduled_at)}</p>}
          {post?.published_at && <p className="muted">İlk yayın: {formatDateTime(post.published_at)}</p>}
          {live && (
            <label className="check">
              <input type="checkbox" checked={minor} onChange={(e) => setMinor(e.target.checked)} /> Küçük düzeltme ("son güncelleme" tarihi değişmesin)
            </label>
          )}
          <div className="stack">
            {!readOnly && (
              <Button variant={live ? "primary" : "default"} onClick={() => void save()} disabled={!dirty.size && !!post} busy={saving === "saving"}>
                {live ? "Değişiklikleri yayınla" : "Kaydet"}
              </Button>
            )}
            {post && <Actions status={status} editor={editor} ready={ready} busy={busy} onAct={act} onSchedule={() => setModal("schedule")} />}
            {post && (
              <Button onClick={() => void (dirty.size ? save() : Promise.resolve()).then(() => setModal("preview"))}>Önizle / paylaş</Button>
            )}
            {post && <Button onClick={() => setModal("revisions")}>Sürüm geçmişi</Button>}
            {post && !post.deleted_at && (editor || ["draft", "in_review"].includes(status)) && (
              <Button variant="ghost" onClick={() => void trash()}>
                Çöp kutusuna taşı
              </Button>
            )}
          </div>
        </section>

        {checks && <Checklist report={checks} onFocus={focus} />}

        <section className="card">
          <Field label="Kategori">
            {(fid) => (
              <select id={fid} value={draft.category} disabled={readOnly} onChange={(e) => update("category", e.target.value)}>
                {categories?.map((c) => (
                  <option key={c.slug} value={c.slug}>
                    {c.name}
                  </option>
                ))}
              </select>
            )}
          </Field>
          <TagsInput value={draft.tags} all={allTags ?? []} disabled={readOnly} canCreate={can.manageTaxonomy(user.role)} onChange={(tags) => update("tags", tags)} />
        </section>

        <section className="card" id="f-cover" tabIndex={-1}>
          <h3>Kapak görseli</h3>
          {post?.cover && draft.cover_media_id === post.cover_media_id ? (
            <img className="cover-preview" src={post.cover.src} alt={post.cover.alt} />
          ) : draft.cover_media_id ? (
            <p className="muted">Yeni kapak kaydedilince görünür.</p>
          ) : (
            <p className="muted">Seçilmezse kategorinin çizimi kullanılır.</p>
          )}
          {!readOnly && (
            <div className="row">
              <Button onClick={() => setModal("cover")}>{draft.cover_media_id ? "Değiştir" : "Görsel seç"}</Button>
              {draft.cover_media_id && <Button variant="ghost" onClick={() => update("cover_media_id", null)}>Kaldır</Button>}
            </div>
          )}
          <TextInput
            label="Kapak alt metni (boşsa görselinki)"
            maxLength={300}
            value={draft.cover_alt}
            disabled={readOnly}
            onChange={(e) => update("cover_alt", e.target.value)}
          />
        </section>

        {post && <LinkSuggestions postId={post.id} />}

        <section className="card">
          <TextInput
            label="Adres (slug)"
            id="f-slug"
            value={draft.slug}
            disabled={readOnly}
            pattern="[a-z0-9]+(-[a-z0-9]+)*"
            hint={post?.published_at ? "Değiştirirsen eski adres yenisine yönlenir." : "Yayına kadar başlığı izler."}
            onChange={(e) => update("slug", e.target.value)}
          />
          <label className="check">
            <input type="checkbox" checked={draft.allow_comments} disabled={readOnly} onChange={(e) => update("allow_comments", e.target.checked)} /> Yorumlara açık
          </label>
          <p className="muted">Yazar: {post?.author.name ?? user.display_name}</p>
        </section>

        <SourcesEditor value={draft.sources} disabled={readOnly} onChange={(s) => update("sources", s)} />
      </aside>

      {modal === "cover" && (
        <MediaPicker
          onClose={() => setModal(null)}
          onPick={([media]) => {
            setModal(null);
            if (media) update("cover_media_id", media.id);
          }}
        />
      )}
      {modal === "schedule" && post && (
        <ScheduleModal
          initial={post.scheduled_at}
          onClose={() => setModal(null)}
          onConfirm={(iso) => {
            setModal(null);
            void act("schedule", { scheduled_at: iso });
          }}
        />
      )}
      {modal === "preview" && post && <PreviewModal postId={post.id} onClose={() => setModal(null)} />}
      {modal === "revisions" && post && (
        <RevisionsModal
          post={post}
          canRestore={!readOnly}
          onClose={() => setModal(null)}
          onRestored={(p) => {
            setModal(null);
            setPost(p);
            setDraft(fromPost(p));
            setDirty(new Set());
            setEditorKey((k) => k + 1);
            void loadChecklist(p.id);
          }}
        />
      )}
    </div>
  );
}

function SaveState({ state, at, dirty }: { state: string; at: Date | null; dirty: boolean }) {
  if (state === "saving") return <span className="save-state">Kaydediliyor…</span>;
  if (state === "error") return <span className="save-state bad">Kaydedilemedi</span>;
  if (dirty) return <span className="save-state">Kaydedilmemiş değişiklik</span>;
  if (at) return <span className="save-state ok">Kaydedildi {formatTime(at)}</span>;
  return null;
}

function Actions({
  status,
  editor,
  ready,
  busy,
  onAct,
  onSchedule,
}: {
  status: string;
  editor: boolean;
  ready: boolean;
  busy: boolean;
  onAct: (action: string) => void;
  onSchedule: () => void;
}) {
  const notReady = editor && !ready ? "Önce kontrol listesindeki eksikleri tamamla." : undefined;
  const b = (label: string, action: string, variant: "default" | "primary" = "default", blocked = false) => (
    <Button key={action} variant={variant} busy={busy} disabled={blocked} title={blocked ? notReady : undefined} onClick={() => onAct(action)}>
      {label}
    </Button>
  );
  const out = [];
  if (status === "draft") {
    if (editor) out.push(b("Yayınla", "publish", "primary", !ready), <Button key="s" disabled={!ready} title={notReady} onClick={onSchedule}>Zamanla…</Button>);
    else out.push(b("İncelemeye gönder", "submit", "primary"));
  }
  if (status === "in_review") {
    if (editor) out.push(b("Yayınla", "publish", "primary", !ready), <Button key="s" disabled={!ready} title={notReady} onClick={onSchedule}>Zamanla…</Button>);
    out.push(b(editor ? "Taslağa döndür" : "İncelemeden geri çek", "withdraw"));
  }
  if (status === "scheduled" && editor) out.push(b("Şimdi yayınla", "publish", "primary", !ready), b("Zamanlamayı kaldır", "unschedule"));
  if (status === "published" && editor) out.push(b("Yayından kaldır", "unpublish"), b("Arşivle", "archive"));
  if (status === "archived" && editor) out.push(b("Arşivden çıkar (taslak)", "restore"));
  return <>{out}</>;
}

function Checklist({ report, onFocus }: { report: { ready: boolean; checks: Check[] }; onFocus: (field: string) => void }) {
  return (
    <section className="card checklist" aria-label="Yayın kontrol listesi">
      <h3>{report.ready ? "Yayına hazır ✓" : "Yayından önce"}</h3>
      <ul>
        {report.checks.map((c) => (
          <li key={c.key} className={c.ok ? "ok" : c.level}>
            <button type="button" className="link-btn" onClick={() => onFocus(c.field)}>
              {c.ok ? "✓" : c.level === "error" ? "✕" : "!"} {c.message}
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function TagsInput({
  value,
  all,
  disabled,
  canCreate,
  onChange,
}: {
  value: string[];
  all: TagWithCount[];
  disabled: boolean;
  canCreate: boolean;
  onChange: (tags: string[]) => void;
}) {
  const [text, setText] = useState("");
  const add = (name: string) => {
    const clean = name.trim().replace(/\s+/g, " ");
    if (!clean || value.some((v) => v.toLocaleLowerCase("tr") === clean.toLocaleLowerCase("tr")) || value.length >= 10) return;
    onChange([...value, clean]);
    setText("");
  };
  const suggestions = text
    ? all.filter((t) => t.name.toLocaleLowerCase("tr").includes(text.toLocaleLowerCase("tr")) && !value.includes(t.name)).slice(0, 6)
    : [];
  return (
    <Field label="Etiketler" hint={canCreate ? "Enter ile ekle; olmayan etiket oluşturulur." : "Var olan etiketlerden seç; yenisini bir editör ekler."}>
      {(id) => (
        <div className="tags">
          <ul className="chips">
            {value.map((tag) => (
              <li key={tag}>
                {tag}
                {!disabled && (
                  <button type="button" aria-label={`${tag} etiketini kaldır`} onClick={() => onChange(value.filter((v) => v !== tag))}>
                    ✕
                  </button>
                )}
              </li>
            ))}
          </ul>
          {!disabled && (
            <input
              id={id}
              value={text}
              maxLength={40}
              placeholder="Etiket ekle"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === ",") {
                  e.preventDefault();
                  add(text);
                }
              }}
            />
          )}
          {suggestions.length > 0 && (
            <ul className="suggestions">
              {suggestions.map((t) => (
                <li key={t.slug}>
                  <button type="button" onClick={() => add(t.name)}>
                    {t.name} <small>({t.count})</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Field>
  );
}

function SourcesEditor({ value, disabled, onChange }: { value: Source[]; disabled: boolean; onChange: (s: Source[]) => void }) {
  const set = (i: number, patch: Partial<Source>) => onChange(value.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  return (
    <section className="card">
      <h3>Kaynakça / okuduklarım (isteğe bağlı)</h3>
      {value.map((s, i) => (
        <div key={i} className="source-row">
          <input aria-label="Kaynak" placeholder="Yazar, yıl, başlık" value={s.citation} maxLength={500} disabled={disabled} onChange={(e) => set(i, { citation: e.target.value })} />
          <input aria-label="Bağlantı" placeholder="https://… (isteğe bağlı)" value={s.url} maxLength={500} disabled={disabled} onChange={(e) => set(i, { url: e.target.value })} />
          {!disabled && (
            <button type="button" className="icon-btn" aria-label="Kaynağı sil" onClick={() => onChange(value.filter((_, j) => j !== i))}>
              ✕
            </button>
          )}
        </div>
      ))}
      {!disabled && value.length < 30 && <Button onClick={() => onChange([...value, { citation: "", url: "" }])}>+ Kaynak ekle</Button>}
    </section>
  );
}

function SeoPanel({
  draft,
  post,
  update,
  disabled,
}: {
  draft: Draft;
  post: Post | null;
  update: <K extends Field_>(field: K, value: Draft[K]) => void;
  disabled: boolean;
}) {
  const title = (draft.meta_title || draft.title || "Başlık") + " | Psikopedi";
  const description = draft.meta_description || draft.excerpt || "Açıklama yok.";
  const url = `${SITE.replace(/^https?:\/\//, "")} › yazi › ${draft.slug || "…"}`;
  return (
    <details className="card seo" open={!draft.meta_description}>
      <summary>Arama motorları ve sosyal medya</summary>
      <TextInput
        label="Başlık (aramada; boşsa yazının başlığı)"
        maxLength={70}
        counter={{ value: draft.meta_title.length, max: 60 }}
        value={draft.meta_title}
        disabled={disabled}
        onChange={(e) => update("meta_title", e.target.value)}
      />
      <TextArea
        id="f-meta_description"
        label="Açıklama (aramada görünen iki satır)"
        rows={2}
        maxLength={160}
        counter={{ value: draft.meta_description.length, max: 160, min: 70 }}
        value={draft.meta_description}
        disabled={disabled}
        onChange={(e) => update("meta_description", e.target.value)}
      />
      <div className="previews">
        <div className="serp" aria-label="Google sonuç önizlemesi">
          <div className="serp-url">{url}</div>
          <div className="serp-title">{title.length > 60 ? `${title.slice(0, 59)}…` : title}</div>
          <div className="serp-desc">{description.length > 158 ? `${description.slice(0, 157)}…` : description}</div>
        </div>
        <div className="social" aria-label="Sosyal medya kartı önizlemesi">
          {post?.cover?.og ? <img src={post.cover.og} alt="" /> : <div className="social-placeholder">Kapak yoksa kategori görseli</div>}
          <div className="social-text">
            <small>{SITE.replace(/^https?:\/\//, "")}</small>
            <strong>{draft.meta_title || draft.title}</strong>
            <span>{description}</span>
          </div>
        </div>
      </div>
      <TextInput
        label="Kanonik adres (başka sitede ilk yayımlandıysa)"
        placeholder="https://…"
        value={draft.canonical_url}
        disabled={disabled}
        onChange={(e) => update("canonical_url", e.target.value)}
      />
      <label className="check">
        <input type="checkbox" checked={draft.noindex} disabled={disabled} onChange={(e) => update("noindex", e.target.checked)} /> Arama motorları bu yazıyı listelemesin
      </label>
    </details>
  );
}

function ScheduleModal({ initial, onClose, onConfirm }: { initial: string | null; onClose: () => void; onConfirm: (iso: string) => void }) {
  const [value, setValue] = useState(toLocalInput(initial));
  const past = new Date(fromLocalInput(value)).getTime() <= Date.now();
  return (
    <Modal title="Yayını zamanla" onClose={onClose}>
      <Field label="Tarih ve saat (İstanbul)">
        {(id) => <input id={id} type="datetime-local" value={value} onChange={(e) => setValue(e.target.value)} />}
      </Field>
      {past && <p className="error-note">Gelecekte bir zaman seç.</p>}
      <div className="row end">
        <Button onClick={onClose}>Vazgeç</Button>
        <Button variant="primary" disabled={past} onClick={() => onConfirm(fromLocalInput(value))}>
          Zamanla
        </Button>
      </div>
    </Modal>
  );
}

function PreviewModal({ postId, onClose }: { postId: number; onClose: () => void }) {
  const [link, setLink] = useState<{ url: string; expires_at: number } | null>(null);
  const [width, setWidth] = useState<"desktop" | "mobile">("desktop");
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api.post<{ url: string; expires_at: number }>(`/api/v1/admin/posts/${postId}/preview-link`).then(setLink, setError);
  }, [postId]);
  // Inside the panel the preview loads from this origin, whatever PUBLIC_BASE_URL says.
  const frameSrc = link ? link.url.replace(/^https?:\/\/[^/]+/, "") : "";
  return (
    <Modal title="Önizleme" onClose={onClose} wide>
      <ErrorNote error={error} />
      <div className="row between">
        <div className="seg">
          <button type="button" aria-pressed={width === "desktop"} onClick={() => setWidth("desktop")}>Masaüstü</button>
          <button type="button" aria-pressed={width === "mobile"} onClick={() => setWidth("mobile")}>Telefon</button>
        </div>
        {link && (
          <div className="row">
            <small className="muted">Bağlantı {formatDateTime(new Date(link.expires_at * 1000).toISOString())} tarihine kadar açık.</small>
            <Button onClick={() => void navigator.clipboard.writeText(link.url)}>Bağlantıyı kopyala</Button>
          </div>
        )}
      </div>
      {link && <iframe title="Yazının önizlemesi" className={`preview-frame ${width}`} src={frameSrc} />}
    </Modal>
  );
}

function plain(html: string): string {
  const div = document.createElement("div");
  div.innerHTML = html;
  return div.textContent ?? "";
}

function RevisionsModal({
  post,
  canRestore,
  onClose,
  onRestored,
}: {
  post: Post;
  canRestore: boolean;
  onClose: () => void;
  onRestored: (p: Post) => void;
}) {
  const [list, error] = useLoad(() => api.get<Revision[]>(`/api/v1/admin/posts/${post.id}/revisions`), [post.id]);
  const [chosen, setChosen] = useState<RevisionFull | null>(null);
  const { busy, run } = useAction();
  const changes = useMemo(
    () => (chosen ? diffWords(plain(chosen.content_html), plain(post.content_html)) : []),
    [chosen, post.content_html],
  );
  return (
    <Modal title="Sürüm geçmişi" onClose={onClose} wide>
      <ErrorNote error={error} />
      <div className="revisions">
        <ul className="revision-list">
          {list?.map((r) => (
            <li key={r.id}>
              <button
                type="button"
                aria-pressed={chosen?.id === r.id}
                onClick={() => void api.get<RevisionFull>(`/api/v1/admin/posts/${post.id}/revisions/${r.id}`).then(setChosen)}
              >
                {formatDateTime(r.updated_at)}
                <small>{r.editor ?? "Sistem"}</small>
              </button>
            </li>
          ))}
        </ul>
        <div className="revision-view">
          {!chosen && <p className="muted">Bir sürüm seç: o sürümle şimdiki metin arasındaki farklar görünür.</p>}
          {chosen && (
            <>
              <p className="muted">
                <del>Silinen</del> sözcükler o sürümde olup şimdi olmayanlar, <ins>eklenen</ins> sözcükler sonradan gelenler.
              </p>
              {chosen.title !== post.title && (
                <p>
                  Başlık: <del>{chosen.title}</del> <ins>{post.title}</ins>
                </p>
              )}
              <div className="diff">
                {changes.map((part, i) =>
                  part.added ? <ins key={i}>{part.value}</ins> : part.removed ? <del key={i}>{part.value}</del> : <span key={i}>{part.value}</span>,
                )}
              </div>
              {canRestore && (
                <Button
                  variant="primary"
                  busy={busy}
                  onClick={async () => {
                    if (!window.confirm("Bu sürüm geri yüklensin mi? Şimdiki metin de geçmişte kalır.")) return;
                    const restored = await run(
                      () => api.post<Post>(`/api/v1/admin/posts/${post.id}/revisions/${chosen.id}/restore`),
                      "Sürüm geri yüklendi.",
                    );
                    if (restored) onRestored(restored);
                  }}
                >
                  Bu sürümü geri yükle
                </Button>
              )}
            </>
          )}
        </div>
      </div>
    </Modal>
  );
}

function LinkSuggestions({ postId }: { postId: number }) {
  const [items] = useLoad(() => api.get<{ id: number; title: string; url: string }[]>(`/api/v1/admin/posts/${postId}/link-suggestions`), [postId]);
  const toast = useToast();
  if (!items?.length) return null;
  return (
    <section className="card">
      <h2>İlgili yazılara bağlantı ver</h2>
      <p className="muted">Ortak etiketi ya da kategorisi olan yazılar. Bağlantıyı kopyala, metinde bir kelimeyi seçip 🔗 düğmesiyle ekle.</p>
      <ul className="post-mini">
        {items.map((item) => (
          <li key={item.id}>
            <span>{item.title}</span>
            <button
              type="button"
              className="link-btn"
              onClick={() => void navigator.clipboard.writeText(item.url).then(() => toast(`${item.url} kopyalandı.`))}
            >
              Bağlantıyı kopyala
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
