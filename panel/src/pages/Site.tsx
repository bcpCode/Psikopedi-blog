// Featured posts, categories, tags, static pages and site settings.
import { DndContext, closestCenter, type DragEndEvent } from "@dnd-kit/core";
import { SortableContext, arrayMove, useSortable, verticalListSortingStrategy } from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useEffect, useState } from "react";
import { api } from "../api";
import { Editor, type Doc } from "../editor/Editor";
import { Link, useRouter } from "../router";
import { type Category, type Page, type PostListItem, type TagWithCount } from "../types";
import { Button, Empty, ErrorNote, TextArea, TextInput, useAction, useLoad } from "../ui";

// --- Featured --------------------------------------------------------------

function SortableRow({ post, index, onRemove }: { post: PostListItem; index: number; onRemove: () => void }) {
  const { attributes, listeners, setNodeRef, transform, transition } = useSortable({ id: post.id });
  return (
    <li ref={setNodeRef} style={{ transform: CSS.Transform.toString(transform), transition }} className="sortable">
      <button type="button" className="handle" aria-label={`${post.title} sırasını değiştir`} {...attributes} {...listeners}>
        ⠿
      </button>
      <span className="rank">{index === 0 ? "Büyük" : index + 1}</span>
      <span className="grow">{post.title}</span>
      <button type="button" className="icon-btn" aria-label={`${post.title} öne çıkanlardan çıkar`} onClick={onRemove}>
        ✕
      </button>
    </li>
  );
}

export function Featured() {
  const [list, setList] = useState<PostListItem[] | null>(null);
  const [q, setQ] = useState("");
  const [published] = useLoad(() => api.get<PostListItem[]>("/api/v1/admin/posts", { status: "published", q, limit: 20 }), [q]);
  const { busy, run } = useAction();

  useEffect(() => {
    api.get<PostListItem[]>("/api/v1/admin/featured").then(setList);
  }, []);

  const onDragEnd = (e: DragEndEvent) => {
    if (!list || !e.over || e.active.id === e.over.id) return;
    const from = list.findIndex((p) => p.id === e.active.id);
    const to = list.findIndex((p) => p.id === e.over?.id);
    setList(arrayMove(list, from, to));
  };

  return (
    <div className="page">
      <header className="page-head">
        <h1>Öne çıkanlar</h1>
        <Button variant="primary" busy={busy} onClick={() => list && void run(() => api.put("/api/v1/admin/featured", { post_ids: list.map((p) => p.id) }), "Ana sayfa güncellendi.")}>
          Kaydet
        </Button>
      </header>
      <p className="muted">Ana sayfada ilk yazı büyük, sonraki en fazla dördü küçük gösterilir. Sürükleyerek sırala.</p>
      {list?.length === 0 && <Empty>Henüz öne çıkan yazı yok; aşağıdan ekle.</Empty>}
      {list && (
        <DndContext collisionDetection={closestCenter} onDragEnd={onDragEnd}>
          <SortableContext items={list.map((p) => p.id)} strategy={verticalListSortingStrategy}>
            <ol className="sortable-list">
              {list.map((p, i) => (
                <SortableRow key={p.id} post={p} index={i} onRemove={() => setList(list.filter((x) => x.id !== p.id))} />
              ))}
            </ol>
          </SortableContext>
        </DndContext>
      )}
      <section className="card">
        <h2>Yayındaki yazılardan ekle</h2>
        <input type="search" placeholder="Başlıkta ara" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Yayındaki yazılarda ara" />
        <ul className="post-mini">
          {published
            ?.filter((p) => !list?.some((x) => x.id === p.id))
            .map((p) => (
              <li key={p.id}>
                <span>{p.title}</span>
                <Button disabled={(list?.length ?? 0) >= 5} onClick={() => setList([...(list ?? []), p])}>
                  Ekle
                </Button>
              </li>
            ))}
        </ul>
      </section>
    </div>
  );
}

// --- Categories and tags ---------------------------------------------------

const ILLUSTRATIONS = [
  ["kaygi-ve-stres", "Endişeli bulut"],
  ["kisisel-gelisim", "Filiz"],
  ["iliskiler", "Konuşma balonları"],
  ["uyku-ve-beden", "Uykulu ay"],
  ["farkindalik", "Meditasyon"],
] as const;

function CategoryRow({ category, onSaved }: { category: Category | null; onSaved: () => void }) {
  const [c, setC] = useState<Partial<Category>>(category ?? { name: "", color: "#ffffff", illustration: "kisisel-gelisim", sort_order: 10, description: "" });
  const { busy, run } = useAction();
  const set = (patch: Partial<Category>) => setC({ ...c, ...patch });
  const save = () =>
    run(async () => {
      const body = { name: c.name, description: c.description, color: c.color, illustration: c.illustration, sort_order: Number(c.sort_order), slug: c.slug || undefined };
      if (category) await api.patch(`/api/v1/admin/categories/${category.id}`, body);
      else await api.post("/api/v1/admin/categories", body);
      onSaved();
      if (!category) setC({ name: "", color: "#ffffff", illustration: "kisisel-gelisim", sort_order: 10, description: "" });
    }, "Kategori kaydedildi.");
  return (
    <tr>
      <td>
        <input aria-label="Ad" value={c.name ?? ""} maxLength={60} onChange={(e) => set({ name: e.target.value })} placeholder="Yeni kategori" />
        {category && <small className="muted">/{category.slug} · {category.count} yazı</small>}
      </td>
      <td>
        <input aria-label="Açıklama" value={c.description ?? ""} maxLength={300} onChange={(e) => set({ description: e.target.value })} />
      </td>
      <td>
        <input aria-label="Renk" type="color" value={c.color ?? "#ffffff"} onChange={(e) => set({ color: e.target.value })} />
      </td>
      <td>
        <select aria-label="Çizim" value={c.illustration} onChange={(e) => set({ illustration: e.target.value })}>
          {ILLUSTRATIONS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </td>
      <td>
        <input aria-label="Sıra" type="number" min={0} max={1000} value={c.sort_order ?? 0} onChange={(e) => set({ sort_order: Number(e.target.value) })} />
      </td>
      <td className="row">
        <Button variant={category ? "default" : "primary"} busy={busy} disabled={!c.name} onClick={() => void save()}>
          {category ? "Kaydet" : "Ekle"}
        </Button>
        {category && (
          <Button
            variant="ghost"
            disabled={category.count > 0}
            title={category.count > 0 ? "İçinde yazı olan kategori silinemez" : undefined}
            onClick={() => window.confirm(`${category.name} silinsin mi?`) && void run(() => api.delete(`/api/v1/admin/categories/${category.id}`).then(onSaved), "Silindi.")}
          >
            Sil
          </Button>
        )}
      </td>
    </tr>
  );
}

export function Taxonomy() {
  const [categories, error, reload] = useLoad(() => api.get<Category[]>("/api/v1/admin/categories"));
  const [tags, tagError, reloadTags] = useLoad(() => api.get<TagWithCount[]>("/api/v1/admin/tags"));
  const [newTag, setNewTag] = useState("");
  const { run } = useAction();

  return (
    <div className="page">
      <header className="page-head">
        <h1>Kategoriler ve etiketler</h1>
      </header>
      <section className="card">
        <h2>Kategoriler</h2>
        <ErrorNote error={error} />
        <table className="table">
          <thead>
            <tr>
              <th>Ad</th>
              <th>Açıklama</th>
              <th>Renk</th>
              <th>Çizim</th>
              <th>Sıra</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {categories?.map((c) => <CategoryRow key={`${c.id}-${c.name}-${c.count}`} category={c} onSaved={reload} />)}
            <CategoryRow category={null} onSaved={reload} />
          </tbody>
        </table>
      </section>
      <section className="card">
        <h2>Etiketler</h2>
        <ErrorNote error={tagError} />
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            void run(() => api.post("/api/v1/admin/tags", { name: newTag }).then(() => (setNewTag(""), reloadTags())), "Etiket eklendi.");
          }}
        >
          <input aria-label="Yeni etiket" placeholder="Yeni etiket" value={newTag} maxLength={40} onChange={(e) => setNewTag(e.target.value)} />
          <Button type="submit" disabled={!newTag.trim()}>
            Ekle
          </Button>
        </form>
        <ul className="tag-list">
          {tags?.map((t) => (
            <li key={t.id}>
              <span>
                {t.name} <small>({t.count})</small>
              </span>
              <button
                type="button"
                className="link-btn"
                onClick={() => {
                  const name = window.prompt("Yeni ad:", t.name);
                  if (name && name !== t.name) void run(() => api.patch(`/api/v1/admin/tags/${t.id}`, { name }).then(reloadTags), "Etiket yeniden adlandırıldı.");
                }}
              >
                Yeniden adlandır
              </button>
              <button
                type="button"
                className="link-btn danger"
                onClick={() => window.confirm(`"${t.name}" etiketi ${t.count} yazıdan kaldırılıp silinsin mi?`) && void run(() => api.delete(`/api/v1/admin/tags/${t.id}`).then(reloadTags), "Etiket silindi.")}
              >
                Sil
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

// --- Static pages ----------------------------------------------------------

const SUGGESTED_PAGES = [
  ["hakkinda", "Hakkında"],
  ["iletisim", "İletişim"],
  ["gizlilik", "Gizlilik"],
  ["yorum-kurallari", "Yorum kuralları"],
] as const;

export function Pages() {
  const [pages, error] = useLoad(() => api.get<Page[]>("/api/v1/admin/pages"));
  const { navigate } = useRouter();
  const missing = SUGGESTED_PAGES.filter(([slug]) => !pages?.some((p) => p.slug === slug));
  return (
    <div className="page">
      <header className="page-head">
        <h1>Sabit sayfalar</h1>
      </header>
      <ErrorNote error={error} />
      <ul className="post-mini card">
        {pages?.map((p) => (
          <li key={p.slug}>
            <Link to={`/sayfalar/${p.slug}`}>{p.title}</Link> <small>/{p.slug}</small>
          </li>
        ))}
        {pages?.length === 0 && <Empty>Henüz sayfa yok.</Empty>}
      </ul>
      {missing.length > 0 && (
        <section className="card">
          <h2>Önerilen sayfalar</h2>
          <div className="row">
            {missing.map(([slug, title]) => (
              <Button key={slug} onClick={() => navigate(`/sayfalar/${slug}?baslik=${encodeURIComponent(title)}`)}>
                + {title}
              </Button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

export function PageEditor({ slug }: { slug: string }) {
  const [page, setPage] = useState<Page | null | undefined>(undefined);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [doc, setDoc] = useState<Doc | null>(null);
  const { busy, run } = useAction();

  useEffect(() => {
    api.get<Page[]>("/api/v1/admin/pages").then((all) => {
      const found = all.find((p) => p.slug === slug) ?? null;
      setPage(found);
      setTitle(found?.title ?? new URLSearchParams(window.location.search).get("baslik") ?? "");
      setDescription(found?.meta_description ?? "");
      setDoc(found?.content_json ?? null);
    });
  }, [slug]);

  if (page === undefined) return <p>Yükleniyor…</p>;
  const save = () =>
    run(async () => {
      const body: Record<string, unknown> = { title, meta_description: description };
      if (doc) body.content_json = doc;
      else body.content_html = page?.content ?? "<p></p>";
      setPage(await api.put<Page>(`/api/v1/admin/pages/${slug}`, body));
    }, "Sayfa kaydedildi.");

  return (
    <div className="page narrow">
      <header className="page-head">
        <h1>Sayfa: /{slug}</h1>
        <Button variant="primary" busy={busy} disabled={!title.trim()} onClick={() => void save()}>
          Kaydet
        </Button>
      </header>
      <input className="title-input" aria-label="Başlık" placeholder="Başlık" value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
      <TextArea label="Arama motoru açıklaması" rows={2} maxLength={160} counter={{ value: description.length, max: 160 }} value={description} onChange={(e) => setDescription(e.target.value)} />
      <Editor initial={page?.content_json ?? null} initialHtml={page?.content_json ? undefined : page?.content} onChange={setDoc} />
    </div>
  );
}

// --- Site settings ---------------------------------------------------------

type Settings = {
  identity: { title: string; tagline: string; description: string; contact_email: string | null };
  announcement: { active: boolean; text: string; link: string };
  social: Record<"instagram" | "x" | "youtube" | "linkedin" | "spotify", string>;
  menu: { links: { label: string; url: string }[] };
  comments: { close_after_days: number };
};

export function SiteSettings() {
  const [settings, error, , setSettings] = useLoad(() => api.get<Settings>("/api/v1/admin/settings"));
  const { busy, run } = useAction();
  if (error) return <ErrorNote error={error} />;
  if (!settings) return <p>Yükleniyor…</p>;
  const put = <K extends keyof Settings>(key: K) =>
    run(() => api.put(`/api/v1/admin/settings/${key}`, settings[key] as Record<string, unknown>), "Ayar kaydedildi.");
  const set = <K extends keyof Settings>(key: K, value: Partial<Settings[K]>) => setSettings({ ...settings, [key]: { ...settings[key], ...value } });

  return (
    <div className="page narrow">
      <header className="page-head">
        <h1>Site ayarları</h1>
      </header>
      <section className="card">
        <h2>Kimlik</h2>
        <TextInput label="Site adı" maxLength={60} value={settings.identity.title} onChange={(e) => set("identity", { title: e.target.value })} />
        <TextInput label="Alt başlık" maxLength={120} value={settings.identity.tagline} onChange={(e) => set("identity", { tagline: e.target.value })} />
        <TextArea label="Açıklama (arama motorları için)" maxLength={300} rows={2} value={settings.identity.description} onChange={(e) => set("identity", { description: e.target.value })} />
        <TextInput label="İletişim e-postası" type="email" value={settings.identity.contact_email ?? ""} onChange={(e) => set("identity", { contact_email: e.target.value || null })} />
        <Button busy={busy} onClick={() => void put("identity")}>Kaydet</Button>
      </section>
      <section className="card">
        <h2>Duyuru bandı</h2>
        <label className="check">
          <input type="checkbox" checked={settings.announcement.active} onChange={(e) => set("announcement", { active: e.target.checked })} /> Sitenin üstünde göster
        </label>
        <TextInput label="Metin" maxLength={200} value={settings.announcement.text} onChange={(e) => set("announcement", { text: e.target.value })} />
        <TextInput label="Bağlantı (https://… ya da /yazi/…)" maxLength={300} value={settings.announcement.link} onChange={(e) => set("announcement", { link: e.target.value })} />
        <Button busy={busy} onClick={() => void put("announcement")}>Kaydet</Button>
      </section>
      <section className="card">
        <h2>Yorumlar</h2>
        <TextInput
          label="Şu kadar günden eski yazılarda yeni yoruma kapat (0: hiç kapatma)"
          type="number"
          min={0}
          max={3650}
          value={String(settings.comments.close_after_days)}
          onChange={(e) => set("comments", { close_after_days: Math.max(0, Number(e.target.value) || 0) })}
          hint="Tek bir yazıyı kapatmak için yazının ayarlarındaki “Yorumlara açık” kutusunu kaldır."
        />
        <Button busy={busy} onClick={() => void put("comments")}>Kaydet</Button>
      </section>
      <section className="card">
        <h2>Sosyal hesaplar</h2>
        {(Object.keys(settings.social) as (keyof Settings["social"])[]).map((key) => (
          <TextInput key={key} label={key} placeholder="https://…" value={settings.social[key]} onChange={(e) => set("social", { [key]: e.target.value })} />
        ))}
        <Button busy={busy} onClick={() => void put("social")}>Kaydet</Button>
      </section>
      <section className="card">
        <h2>Menü bağlantıları</h2>
        {settings.menu.links.map((link, i) => (
          <div key={i} className="source-row">
            <input aria-label="Etiket" value={link.label} maxLength={40} onChange={(e) => set("menu", { links: settings.menu.links.map((l, j) => (j === i ? { ...l, label: e.target.value } : l)) })} />
            <input aria-label="Adres" value={link.url} maxLength={300} onChange={(e) => set("menu", { links: settings.menu.links.map((l, j) => (j === i ? { ...l, url: e.target.value } : l)) })} />
            <button type="button" className="icon-btn" aria-label="Bağlantıyı sil" onClick={() => set("menu", { links: settings.menu.links.filter((_, j) => j !== i) })}>
              ✕
            </button>
          </div>
        ))}
        <div className="row">
          {settings.menu.links.length < 10 && <Button onClick={() => set("menu", { links: [...settings.menu.links, { label: "", url: "/" }] })}>+ Bağlantı</Button>}
          <Button busy={busy} onClick={() => void put("menu")}>Kaydet</Button>
        </div>
      </section>
    </div>
  );
}
