// Editor blocks beyond the basics. Their names and attributes match what the
// server renders (backend/content.py): change both together.
import { mergeAttributes, Node, NodeViewContent, NodeViewWrapper, ReactNodeViewRenderer, type NodeViewProps } from "@tiptap/react";

export const ALIGNS = [
  ["left", "Sola"],
  ["center", "Ortaya"],
  ["right", "Sağa"],
  ["wide", "Geniş"],
] as const;
export const SIZES = [
  ["small", "Küçük"],
  ["medium", "Orta"],
  ["large", "Büyük"],
  ["full", "Tam"],
] as const;
export const CALLOUTS = [
  ["info", "Bilgi"],
  ["warning", "Uyarı"],
  ["exercise", "Alıştırma"],
] as const;

// --- Library image ---------------------------------------------------------

function ImageView({ node, updateAttributes, selected, deleteNode }: NodeViewProps) {
  const a = node.attrs as Record<string, string>;
  return (
    <NodeViewWrapper className={`ed-figure align-${a.align} size-${a.size} ${selected ? "is-selected" : ""}`} data-drag-handle>
      <img src={a.src} alt={a.alt} draggable={false} />
      {!a.alt && <span className="ed-warning">Alt metin yok</span>}
      {selected && (
        <div className="ed-figure-tools" contentEditable={false}>
          <div className="seg">
            {ALIGNS.map(([value, label]) => (
              <button key={value} type="button" aria-pressed={a.align === value} onClick={() => updateAttributes({ align: value })}>
                {label}
              </button>
            ))}
          </div>
          <div className="seg">
            {SIZES.map(([value, label]) => (
              <button key={value} type="button" aria-pressed={a.size === value} onClick={() => updateAttributes({ size: value })}>
                {label}
              </button>
            ))}
          </div>
          <label>
            Alt metin (görmeyenler için)
            <input value={a.alt ?? ""} maxLength={300} onChange={(e) => updateAttributes({ alt: e.target.value })} />
          </label>
          <label>
            Altyazı
            <input value={a.caption ?? ""} maxLength={300} onChange={(e) => updateAttributes({ caption: e.target.value })} />
          </label>
          <label>
            Kaynak / fotoğrafçı
            <input value={a.credit ?? ""} maxLength={200} onChange={(e) => updateAttributes({ credit: e.target.value })} />
          </label>
          <button type="button" className="btn btn-danger" onClick={deleteNode}>
            Görseli kaldır
          </button>
        </div>
      )}
      {(a.caption || a.credit) && !selected && (
        <figcaption>
          {a.caption} {a.credit && <span className="credit">{a.credit}</span>}
        </figcaption>
      )}
    </NodeViewWrapper>
  );
}

export const LibraryImage = Node.create({
  name: "image",
  group: "block",
  atom: true,
  draggable: true,
  selectable: true,
  addAttributes() {
    return {
      mediaId: { default: null },
      src: { default: "" }, // for the editor only; the server uses mediaId
      alt: { default: "" },
      caption: { default: "" },
      credit: { default: "" },
      align: { default: "center" },
      size: { default: "large" },
    };
  },
  // Only images that carry a library id survive paste: images from other sites are dropped.
  parseHTML() {
    return [
      {
        tag: "figure[data-media-id]",
        getAttrs: (el) => {
          const element = el as HTMLElement;
          return {
            mediaId: element.getAttribute("data-media-id"),
            src: element.querySelector("img")?.getAttribute("src") ?? "",
            alt: element.querySelector("img")?.getAttribute("alt") ?? "",
          };
        },
      },
    ];
  },
  renderHTML({ HTMLAttributes }) {
    return ["figure", { "data-media-id": HTMLAttributes.mediaId }, ["img", { src: HTMLAttributes.src, alt: HTMLAttributes.alt }]];
  },
  addNodeView() {
    return ReactNodeViewRenderer(ImageView);
  },
});

// --- Gallery: two or three images side by side ------------------------------

export const Gallery = Node.create({
  name: "gallery",
  group: "block",
  content: "image{2,3}",
  draggable: true,
  parseHTML() {
    return [{ tag: "div.ed-gallery" }];
  },
  renderHTML({ HTMLAttributes }) {
    return ["div", mergeAttributes(HTMLAttributes, { class: "ed-gallery" }), 0];
  },
});

// --- Callout box -------------------------------------------------------------

function CalloutView({ node, updateAttributes }: NodeViewProps) {
  return (
    <NodeViewWrapper className={`ed-callout callout-${node.attrs.variant}`}>
      <select
        contentEditable={false}
        aria-label="Kutu türü"
        value={node.attrs.variant}
        onChange={(e) => updateAttributes({ variant: e.target.value })}
      >
        {CALLOUTS.map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </select>
      <NodeViewContent className="ed-callout-body" />
    </NodeViewWrapper>
  );
}

export const Callout = Node.create({
  name: "callout",
  group: "block",
  content: "block+",
  defining: true,
  addAttributes() {
    return { variant: { default: "info" } };
  },
  parseHTML() {
    return [{ tag: "aside.callout", getAttrs: (el) => ({ variant: (el as HTMLElement).className.match(/callout-(\w+)/)?.[1] ?? "info" }) }];
  },
  renderHTML({ node }) {
    return ["aside", { class: `callout callout-${node.attrs.variant}` }, 0];
  },
  addNodeView() {
    return ReactNodeViewRenderer(CalloutView);
  },
});

// --- Pull quote --------------------------------------------------------------

export const PullQuote = Node.create({
  name: "pullQuote",
  group: "block",
  content: "paragraph+",
  defining: true,
  parseHTML() {
    return [{ tag: "blockquote.pull-quote", priority: 60 }];
  },
  renderHTML() {
    return ["blockquote", { class: "pull-quote" }, 0];
  },
});

// --- YouTube -----------------------------------------------------------------

export function youtubeId(url: string): string | null {
  const match = url.trim().match(/(?:youtu\.be\/|youtube(?:-nocookie)?\.com\/(?:watch\?v=|embed\/|shorts\/))([A-Za-z0-9_-]{11})/);
  if (match) return match[1];
  return /^[A-Za-z0-9_-]{11}$/.test(url.trim()) ? url.trim() : null;
}

function YoutubeView({ node, selected }: NodeViewProps) {
  return (
    <NodeViewWrapper className={`ed-video ${selected ? "is-selected" : ""}`} data-drag-handle>
      ▶ YouTube videosu <code>{node.attrs.videoId}</code>
      <small>Okur tıklayana kadar YouTube'dan hiçbir şey yüklenmez.</small>
    </NodeViewWrapper>
  );
}

export const Youtube = Node.create({
  name: "youtube",
  group: "block",
  atom: true,
  draggable: true,
  addAttributes() {
    return { videoId: { default: "" } };
  },
  parseHTML() {
    return [{ tag: "div.video-embed[data-youtube-id]", getAttrs: (el) => ({ videoId: (el as HTMLElement).dataset.youtubeId }) }];
  },
  renderHTML({ node }) {
    return ["div", { class: "video-embed", "data-youtube-id": node.attrs.videoId }];
  },
  addNodeView() {
    return ReactNodeViewRenderer(YoutubeView);
  },
});
