// The article editor: Tiptap with the blocks the site supports.
import { Table, TableCell, TableHeader, TableRow } from "@tiptap/extension-table";
import { Placeholder } from "@tiptap/extensions";
import { EditorContent, useEditor, type Editor as TiptapEditor, type JSONContent } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { useEffect, useRef, useState } from "react";
import type { Media } from "../types";
import { useToast } from "../ui";
import { Callout, Gallery, LibraryImage, PullQuote, Youtube, youtubeId } from "./extensions";
import { MediaPicker, uploadMedia } from "./MediaPicker";
import "./tiptap-base.css";

export type Doc = JSONContent;

function imageNode(media: Media) {
  return {
    type: "image",
    attrs: { mediaId: media.id, src: media.src, alt: media.alt, caption: "", credit: "", align: "center", size: "large" },
  };
}

const SAFE_LINK = /^(https?:\/\/|mailto:|\/(?!\/)|#)/i;

// Declared outside the editor: a component defined during render would be a new
// type on every keystroke, and React would replace the button mid-click.
function T({ label, title, active, onClick, disabled }: { label: string; title: string; active?: boolean; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      aria-pressed={active}
      disabled={disabled}
      // Keep the text selection: the editor must not lose focus before the command runs.
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
    >
      {label}
    </button>
  );
}

export function Editor({
  initial,
  initialHtml,
  onChange,
  editable = true,
}: {
  initial: Doc | null;
  initialHtml?: string;
  onChange: (doc: Doc) => void;
  editable?: boolean;
}) {
  const toast = useToast();
  const [picker, setPicker] = useState<null | "image" | "gallery">(null);
  const changeRef = useRef(onChange);
  changeRef.current = onChange;
  const editorRef = useRef<TiptapEditor | null>(null);

  // Images dropped or pasted as files go to the library first.
  async function insertFiles(files: File[], pos?: number) {
    const images = files.filter((f) => f.type.startsWith("image/"));
    for (const file of images) {
      try {
        const media = await uploadMedia(file);
        const chain = editorRef.current?.chain().focus();
        if (pos !== undefined) chain?.insertContentAt(pos, imageNode(media)).run();
        else chain?.insertContent(imageNode(media)).run();
        toast(`${file.name} kütüphaneye eklendi; alt metnini yazmayı unutma.`);
      } catch (error) {
        toast(`${file.name}: ${(error as Error).message}`, "error");
      }
    }
    return images.length > 0;
  }

  const editor = useEditor({
    editable,
    injectCSS: false, // tiptap-base.css instead: the CSP refuses injected <style> elements
    shouldRerenderOnTransaction: true,
    extensions: [
      StarterKit.configure({
        heading: { levels: [2, 3, 4] },
        link: {
          openOnClick: false,
          autolink: true,
          defaultProtocol: "https",
          isAllowedUri: (url) => SAFE_LINK.test(url),
        },
      }),
      Table.configure({ resizable: false }),
      TableRow,
      TableHeader,
      TableCell,
      Placeholder.configure({ placeholder: "Yazmaya başla… (görsel eklemek için sürükleyip bırakabilirsin)" }),
      LibraryImage,
      Gallery,
      Callout,
      PullQuote,
      Youtube,
    ],
    content: initial ?? initialHtml ?? "",
    onUpdate: ({ editor }) => changeRef.current(editor.getJSON()),
    editorProps: {
      attributes: { class: "prose", "aria-label": "Yazının metni" },
      handleDrop: (view, event) => {
        const files = [...(event.dataTransfer?.files ?? [])];
        if (!files.length) return false;
        const pos = view.posAtCoords({ left: event.clientX, top: event.clientY })?.pos;
        void insertFiles(files, pos);
        return true;
      },
      handlePaste: (_view, event) => {
        const files = [...(event.clipboardData?.files ?? [])];
        if (!files.length) return false;
        void insertFiles(files);
        return true;
      },
    },
  });
  editorRef.current = editor;

  useEffect(() => {
    // false: changing editability is not an edit, and must not mark the post unsaved.
    editor?.setEditable(editable, false);
  }, [editor, editable]);

  if (!editor) return null;

  const link = () => {
    const previous = editor.getAttributes("link").href as string | undefined;
    const url = window.prompt("Bağlantı adresi (https://… ya da site içi /yazi/…). Kaldırmak için boş bırak:", previous ?? "https://");
    if (url === null) return;
    if (!url.trim()) return editor.chain().focus().unsetLink().run();
    if (!SAFE_LINK.test(url.trim())) return toast("Bağlantı https://, mailto: ya da / ile başlamalı.", "error");
    editor.chain().focus().extendMarkRange("link").setLink({ href: url.trim() }).run();
  };

  const youtube = () => {
    const url = window.prompt("YouTube video adresi:");
    if (!url) return;
    const id = youtubeId(url);
    if (!id) return toast("Bu bir YouTube video adresine benzemiyor.", "error");
    editor.chain().focus().insertContent({ type: "youtube", attrs: { videoId: id } }).run();
  };

  const inTable = editor.isActive("table");
  const block = editor.isActive("heading", { level: 2 })
    ? "h2"
    : editor.isActive("heading", { level: 3 })
      ? "h3"
      : editor.isActive("heading", { level: 4 })
        ? "h4"
        : "p";

  return (
    <div className="editor">
      {editable && (
        <div className="toolbar" role="toolbar" aria-label="Biçimlendirme">
          <select
            aria-label="Paragraf türü"
            value={block}
            onChange={(e) => {
              const v = e.target.value;
              if (v === "p") editor.chain().focus().setParagraph().run();
              else editor.chain().focus().toggleHeading({ level: Number(v.slice(1)) as 2 | 3 | 4 }).run();
            }}
          >
            <option value="p">Paragraf</option>
            <option value="h2">Ara başlık</option>
            <option value="h3">Alt başlık</option>
            <option value="h4">Küçük başlık</option>
          </select>
          <span className="sep" />
          <T label="K" title="Kalın (Ctrl+B)" active={editor.isActive("bold")} onClick={() => editor.chain().focus().toggleBold().run()} />
          <T label="İ" title="İtalik (Ctrl+I)" active={editor.isActive("italic")} onClick={() => editor.chain().focus().toggleItalic().run()} />
          <T label="A̲" title="Altı çizili (Ctrl+U)" active={editor.isActive("underline")} onClick={() => editor.chain().focus().toggleUnderline().run()} />
          <T label="S̶" title="Üstü çizili" active={editor.isActive("strike")} onClick={() => editor.chain().focus().toggleStrike().run()} />
          <T label="🔗" title="Bağlantı" active={editor.isActive("link")} onClick={link} />
          <span className="sep" />
          <T label="• Liste" title="Madde listesi" active={editor.isActive("bulletList")} onClick={() => editor.chain().focus().toggleBulletList().run()} />
          <T label="1. Liste" title="Numaralı liste" active={editor.isActive("orderedList")} onClick={() => editor.chain().focus().toggleOrderedList().run()} />
          <T label="❝" title="Alıntı" active={editor.isActive("blockquote")} onClick={() => editor.chain().focus().toggleBlockquote().run()} />
          <T
            label="❝❝"
            title="Öne çıkan alıntı"
            active={editor.isActive("pullQuote")}
            onClick={() =>
              editor.isActive("pullQuote") ? editor.chain().focus().lift("pullQuote").run() : editor.chain().focus().wrapIn("pullQuote").run()
            }
          />
          <T label="☐ Kutu" title="Bilgi / uyarı / alıştırma kutusu" active={editor.isActive("callout")} onClick={() => editor.chain().focus().wrapIn("callout").run()} />
          <T label="―" title="Ayraç" onClick={() => editor.chain().focus().setHorizontalRule().run()} />
          <span className="sep" />
          <T label="🖼 Görsel" title="Kütüphaneden görsel" onClick={() => setPicker("image")} />
          <T label="🖼🖼 Galeri" title="2–3 görsellik galeri" onClick={() => setPicker("gallery")} />
          <T label="▶ Video" title="YouTube videosu" onClick={youtube} />
          <T label="▦ Tablo" title="Tablo ekle" onClick={() => editor.chain().focus().insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run()} />
          {inTable && (
            <>
              <T label="+Satır" title="Satır ekle" onClick={() => editor.chain().focus().addRowAfter().run()} />
              <T label="+Sütun" title="Sütun ekle" onClick={() => editor.chain().focus().addColumnAfter().run()} />
              <T label="−Satır" title="Satırı sil" onClick={() => editor.chain().focus().deleteRow().run()} />
              <T label="−Sütun" title="Sütunu sil" onClick={() => editor.chain().focus().deleteColumn().run()} />
              <T label="✕Tablo" title="Tabloyu sil" onClick={() => editor.chain().focus().deleteTable().run()} />
            </>
          )}
          <span className="sep" />
          <T label="↶" title="Geri al (Ctrl+Z)" disabled={!editor.can().undo()} onClick={() => editor.chain().focus().undo().run()} />
          <T label="↷" title="Yinele (Ctrl+Shift+Z)" disabled={!editor.can().redo()} onClick={() => editor.chain().focus().redo().run()} />
        </div>
      )}
      <EditorContent editor={editor} />
      {picker && (
        <MediaPicker
          multiple={picker === "gallery"}
          min={picker === "gallery" ? 2 : 1}
          max={picker === "gallery" ? 3 : 1}
          onClose={() => setPicker(null)}
          onPick={(media) => {
            setPicker(null);
            if (picker === "gallery") {
              editor.chain().focus().insertContent({ type: "gallery", content: media.map(imageNode) }).run();
            } else if (media[0]) {
              editor.chain().focus().insertContent(imageNode(media[0])).run();
            }
          }}
        />
      )}
    </div>
  );
}
