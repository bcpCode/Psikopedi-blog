// Shapes returned by the backend (backend/schemas.py, post_schemas.py, routers/media.py).

export type Role = "author" | "editor" | "admin";
export type PostStatus = "draft" | "in_review" | "scheduled" | "published" | "archived";

export interface User {
  id: number;
  email: string;
  username: string;
  display_name: string;
  role: Role;
  status: "invited" | "active" | "suspended";
  totp_enabled: boolean;
  created_at: string;
  last_login_at: string | null;
  bio: string;
  website: string;
}

export interface SessionState {
  status: "ok" | "mfa_setup_required";
  user: User;
  csrf_token: string;
}

export interface Tag {
  slug: string;
  name: string;
}

export interface TagWithCount extends Tag {
  id: number;
  count: number;
}

export interface Source {
  citation: string;
  url: string;
}

export interface Image {
  id: string;
  src: string;
  webp_srcset: string;
  width: number;
  height: number;
  alt: string;
  caption: string;
  credit: string;
  og: string | null;
  focal_x: number;
  focal_y: number;
}

export interface Media extends Image {
  original_filename: string;
  bytes: number;
  has_alpha: boolean;
  uploader: string | null;
  created_at: string;
  variants: { name: string; url: string; width: number; height: number; type: string }[];
}

export interface Author {
  id: number | null;
  name: string;
  username: string | null;
  avatar: string | null;
}

export interface Post {
  id: number;
  slug: string;
  title: string;
  excerpt: string;
  status: PostStatus;
  version: number;
  content_json: Record<string, unknown> | null;
  content_html: string;
  toc: { level: number; id: string; text: string }[];
  reading_minutes: number;
  category: string;
  tags: Tag[];
  sources: Source[];
  author: Author;
  cover_media_id: string | null;
  cover: Image | null;
  cover_alt: string;
  is_featured: boolean;
  featured_rank: number | null;
  allow_comments: boolean;
  meta_title: string;
  meta_description: string;
  canonical_url: string;
  noindex: boolean;
  published_at: string | null;
  scheduled_at: string | null;
  content_updated_at: string | null;
  created_at: string;
  updated_at: string;
  deleted_at: string | null;
}

export interface PostListItem {
  id: number;
  slug: string;
  title: string;
  status: PostStatus;
  category: string;
  author: Author;
  is_featured: boolean;
  published_at: string | null;
  scheduled_at: string | null;
  updated_at: string;
  deleted_at: string | null;
}

export interface Category {
  id: number;
  slug: string;
  name: string;
  description: string;
  color: string;
  illustration: string;
  sort_order: number;
  meta_title: string;
  meta_description: string;
  count: number;
}

export interface Check {
  key: string;
  ok: boolean;
  level: "error" | "warning";
  message: string;
  field: string;
}

export interface Revision {
  id: number;
  title: string;
  editor: string | null;
  created_at: string;
  updated_at: string;
}

export interface RevisionFull extends Revision {
  excerpt: string;
  content_json: Record<string, unknown> | null;
  content_html: string;
}

export interface Page {
  slug: string;
  title: string;
  content: string;
  content_json: Record<string, unknown> | null;
  meta_description: string;
  updated_at: string;
}

export interface SessionInfo {
  id: number;
  current: boolean;
  user_agent: string;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
}

export interface AuditEntry {
  id: number;
  created_at: string;
  actor_id: number | null;
  action: string;
  target_type: string | null;
  target_id: number | null;
  details: Record<string, unknown>;
}

export type Usage = {
  posts: { id: number; title: string; status: PostStatus; in_trash: boolean; as_cover: boolean }[];
  pages: { slug: string; title: string }[];
  avatars: { id: number; name: string }[];
};

export const STATUS_LABELS: Record<PostStatus, string> = {
  draft: "Taslak",
  in_review: "İncelemede",
  scheduled: "Zamanlandı",
  published: "Yayında",
  archived: "Arşivde",
};

export const ROLE_LABELS: Record<Role, string> = { author: "Yazar", editor: "Editör", admin: "Yönetici" };

// Mirrors backend/permissions.py, to show only what a role can use. The
// server checks every request anyway.
export const can = {
  moderate: (role: Role) => role === "editor" || role === "admin",
  writeAny: (role: Role) => role === "editor" || role === "admin",
  manageTaxonomy: (role: Role) => role === "editor" || role === "admin",
  manageTeam: (role: Role) => role === "admin",
  manageSettings: (role: Role) => role === "admin",
  readAudit: (role: Role) => role === "admin",
  purge: (role: Role) => role === "admin",
};

export type AdminComment = {
  id: number;
  post_id: number;
  post_title: string;
  post_slug: string;
  parent_id: number | null;
  parent_excerpt: string | null;
  author_name: string;
  body: string;
  status: "pending" | "approved";
  flags: string[];
  is_team: boolean;
  created_at: string;
  approved_at: string | null;
};

export type CommentStats = {
  pending: number;
  flagged: number;
  like_spikes: { post_id: number; title: string; likes_last_hour: number }[];
  spike_threshold: number;
};
