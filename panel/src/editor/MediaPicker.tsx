// Choose images from the library, or upload new ones.
import { useState, type DragEvent } from "react";
import { api } from "../api";
import type { Media } from "../types";
import { Button, Empty, ErrorNote, Modal, useLoad, useToast } from "../ui";

export async function uploadMedia(file: File, fields: { alt?: string; caption?: string; credit?: string } = {}): Promise<Media> {
  const form = new FormData();
  form.append("file", file);
  for (const [key, value] of Object.entries(fields)) if (value) form.append(key, value);
  return api.post<Media>("/api/v1/admin/media", form);
}

export function UploadZone({ onUploaded, multiple = true }: { onUploaded: (media: Media[]) => void; multiple?: boolean }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [over, setOver] = useState(false);

  async function upload(files: File[]) {
    if (!files.length) return;
    setBusy(true);
    const done: Media[] = [];
    for (const file of files) {
      try {
        done.push(await uploadMedia(file));
      } catch (error) {
        toast(`${file.name}: ${(error as Error).message}`, "error");
      }
    }
    setBusy(false);
    if (done.length) onUploaded(done);
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    void upload([...e.dataTransfer.files].filter((f) => f.type.startsWith("image/")));
  };

  return (
    <label
      className={`dropzone ${over ? "is-over" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={onDrop}
    >
      <input
        type="file"
        accept="image/jpeg,image/png,image/webp,image/gif"
        multiple={multiple}
        hidden
        onChange={(e) => void upload([...(e.target.files ?? [])])}
      />
      {busy ? "Yükleniyor…" : "Görselleri buraya sürükle ya da tıklayıp seç (JPEG, PNG, WebP, GIF; en fazla 10 MB)"}
    </label>
  );
}

export function MediaPicker({
  onPick,
  onClose,
  multiple = false,
  min = 1,
  max = 1,
}: {
  onPick: (media: Media[]) => void;
  onClose: () => void;
  multiple?: boolean;
  min?: number;
  max?: number;
}) {
  const [q, setQ] = useState("");
  const [chosen, setChosen] = useState<Media[]>([]);
  const [items, error, reload] = useLoad(() => api.get<Media[]>("/api/v1/admin/media", { q, limit: 60 }), [q]);

  function toggle(media: Media) {
    if (!multiple) return onPick([media]);
    setChosen((all) => (all.some((m) => m.id === media.id) ? all.filter((m) => m.id !== media.id) : all.length < max ? [...all, media] : all));
  }

  return (
    <Modal title={multiple ? `Görsel seç (${min}–${max})` : "Görsel seç"} onClose={onClose} wide>
      <UploadZone
        multiple={multiple}
        onUploaded={(media) => {
          if (!multiple && media[0]) onPick([media[0]]);
          else {
            reload();
            setChosen((all) => [...all, ...media].slice(0, max));
          }
        }}
      />
      <input className="search" type="search" placeholder="Alt metinde, altyazıda ya da dosya adında ara" value={q} onChange={(e) => setQ(e.target.value)} />
      <ErrorNote error={error} />
      {items && items.length === 0 && <Empty>Kütüphanede görsel yok.</Empty>}
      <ul className="media-grid">
        {items?.map((m) => {
          const index = chosen.findIndex((c) => c.id === m.id);
          return (
            <li key={m.id}>
              <button type="button" className={`media-tile ${index >= 0 ? "is-chosen" : ""}`} onClick={() => toggle(m)}>
                <img src={m.variants.find((v) => v.name === "480.webp")?.url ?? m.src} alt={m.alt} loading="lazy" />
                {index >= 0 && <span className="pick-number">{index + 1}</span>}
                {!m.alt && <span className="ed-warning">Alt metin yok</span>}
              </button>
            </li>
          );
        })}
      </ul>
      {multiple && (
        <div className="row end">
          <Button variant="primary" disabled={chosen.length < min} onClick={() => onPick(chosen)}>
            Seçilenleri ekle ({chosen.length})
          </Button>
        </div>
      )}
    </Modal>
  );
}
