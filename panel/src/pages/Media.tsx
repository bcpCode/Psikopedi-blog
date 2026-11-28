// The media library: upload, describe, set the focal point, see where an image is used.
import { useState, type MouseEvent } from "react";
import { api, ApiError } from "../api";
import { UploadZone } from "../editor/MediaPicker";
import { Link } from "../router";
import { useUser } from "../session";
import { formatDate } from "../time";
import { can, STATUS_LABELS, type Media, type Usage } from "../types";
import { Button, Empty, ErrorNote, TextInput, useAction, useLoad } from "../ui";

export function MediaLibrary() {
  const [q, setQ] = useState("");
  const [mine, setMine] = useState(false);
  const [unused, setUnused] = useState(false);
  const [open, setOpen] = useState<Media | null>(null);
  const [items, error, reload, setItems] = useLoad(() => api.get<Media[]>("/api/v1/admin/media", { q, mine, unused, limit: 120 }), [q, mine, unused]);

  return (
    <div className="page">
      <header className="page-head">
        <h1>Medya</h1>
      </header>
      <UploadZone onUploaded={(media) => (reload(), media.length === 1 && setOpen(media[0]))} />
      <div className="filters">
        <input type="search" placeholder="Alt metin, altyazı, dosya adı" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Ara" />
        <label className="check">
          <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Yüklediklerim
        </label>
        <label className="check">
          <input type="checkbox" checked={unused} onChange={(e) => setUnused(e.target.checked)} /> Hiçbir yerde kullanılmayanlar
        </label>
      </div>
      <ErrorNote error={error} />
      {items?.length === 0 && <Empty>Görsel yok.</Empty>}
      <div className={`media-layout ${open ? "has-detail" : ""}`}>
        <ul className="media-grid">
          {items?.map((m) => (
            <li key={m.id}>
              <button type="button" className={`media-tile ${open?.id === m.id ? "is-chosen" : ""}`} onClick={() => setOpen(m)}>
                <img src={m.variants.find((v) => v.name === "480.webp")?.url ?? m.src} alt={m.alt} loading="lazy" />
                {!m.alt && <span className="ed-warning">Alt metin yok</span>}
              </button>
            </li>
          ))}
        </ul>
        {open && (
          <MediaDetail
            key={open.id}
            media={open}
            onClose={() => setOpen(null)}
            onChange={(m) => (setOpen(m), setItems((all) => all?.map((x) => (x.id === m.id ? m : x)) ?? null))}
            onDeleted={() => (setOpen(null), reload())}
          />
        )}
      </div>
    </div>
  );
}

function MediaDetail({
  media,
  onClose,
  onChange,
  onDeleted,
}: {
  media: Media;
  onClose: () => void;
  onChange: (m: Media) => void;
  onDeleted: () => void;
}) {
  const user = useUser();
  const [alt, setAlt] = useState(media.alt);
  const [caption, setCaption] = useState(media.caption);
  const [credit, setCredit] = useState(media.credit);
  const [focal, setFocal] = useState({ x: media.focal_x, y: media.focal_y });
  const [ogVersion, setOgVersion] = useState(0);
  const [usage] = useLoad(() => api.get<Usage>(`/api/v1/admin/media/${media.id}/usage`), [media.id]);
  const { busy, run } = useAction();
  const mayChange = can.writeAny(user.role) || media.uploader === user.display_name;

  const pick = (e: MouseEvent<HTMLImageElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setFocal({ x: +((e.clientX - box.left) / box.width).toFixed(3), y: +((e.clientY - box.top) / box.height).toFixed(3) });
  };

  async function save() {
    const updated = await run(
      () => api.patch<Media>(`/api/v1/admin/media/${media.id}`, { alt, caption, credit, focal_x: focal.x, focal_y: focal.y }),
      "Görsel bilgileri kaydedildi.",
    );
    if (updated) {
      onChange(updated);
      setOgVersion((v) => v + 1);
    }
  }

  async function remove() {
    if (!window.confirm("Görsel ve tüm boyutları kalıcı olarak silinsin mi?")) return;
    try {
      await api.delete(`/api/v1/admin/media/${media.id}`);
      onDeleted();
    } catch (error) {
      window.alert(error instanceof ApiError ? error.message : String(error));
    }
  }

  const used = usage && (usage.posts.length || usage.pages.length || usage.avatars.length);
  return (
    <aside className="card media-detail" aria-label="Görsel ayrıntıları">
      <div className="row between">
        <h2>{media.original_filename || "Görsel"}</h2>
        <button type="button" className="icon-btn" onClick={onClose} aria-label="Kapat">
          ✕
        </button>
      </div>
      <div className="focal">
        <img src={media.variants.find((v) => v.name === "960.webp")?.url ?? media.src} alt={media.alt} onClick={mayChange ? pick : undefined} />
        <span className="focal-dot" style={{ left: `${focal.x * 100}%`, top: `${focal.y * 100}%` }} aria-hidden="true" />
      </div>
      <p className="muted">
        {mayChange ? "Odak noktasını seçmek için görselin önemli kısmına tıkla; sosyal medya kırpımı buna göre yapılır." : ""} {media.width}×{media.height},{" "}
        {Math.round(media.bytes / 1024)} KB, {media.uploader ?? "?"} · {formatDate(media.created_at)}
      </p>
      {media.og && (
        <figure className="og-preview">
          <img src={`${media.og}?v=${ogVersion}`} alt="" />
          <figcaption>Sosyal medya önizlemesi (1200×630)</figcaption>
        </figure>
      )}
      <TextInput label="Alt metin (görmeyenler ve arama motorları için)" maxLength={300} value={alt} disabled={!mayChange} onChange={(e) => setAlt(e.target.value)} />
      <TextInput label="Altyazı" maxLength={300} value={caption} disabled={!mayChange} onChange={(e) => setCaption(e.target.value)} />
      <TextInput label="Kaynak / fotoğrafçı" maxLength={200} value={credit} disabled={!mayChange} onChange={(e) => setCredit(e.target.value)} />
      {mayChange && (
        <Button variant="primary" busy={busy} onClick={() => void save()}>
          Kaydet
        </Button>
      )}
      <h3>Kullanıldığı yerler</h3>
      {!usage && <p>…</p>}
      {usage && !used && <p className="muted">Hiçbir yerde kullanılmıyor.</p>}
      <ul className="usage">
        {usage?.posts.map((p) => (
          <li key={p.id}>
            <Link to={`/yazilar/${p.id}`}>{p.title}</Link> <small>({STATUS_LABELS[p.status]}{p.in_trash ? ", çöpte" : ""}{p.as_cover ? ", kapak" : ""})</small>
          </li>
        ))}
        {usage?.pages.map((p) => (
          <li key={p.slug}>Sayfa: {p.title}</li>
        ))}
        {usage?.avatars.map((a) => (
          <li key={a.id}>Avatar: {a.name}</li>
        ))}
      </ul>
      {mayChange && (
        <Button variant="danger" disabled={!!used} title={used ? "Kullanılan görsel silinemez" : undefined} onClick={() => void remove()}>
          Sil
        </Button>
      )}
    </aside>
  );
}
