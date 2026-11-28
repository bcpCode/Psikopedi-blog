// The panel: sign-in gate, navigation and routes.
import { useState, type ReactNode } from "react";
import { AcceptInvite, ForgotPassword, Login, ResetPassword, SetupTwoFactor } from "./pages/auth";
import { Comments } from "./pages/Comments";
import { MediaLibrary } from "./pages/Media";
import { created, PostEditor } from "./pages/PostEditor";
import { Dashboard, PostList } from "./pages/Posts";
import { Featured, PageEditor, Pages, SiteSettings, Taxonomy } from "./pages/Site";
import { Account, Audit, Team } from "./pages/Team";
import { Link, match, useRouter } from "./router";
import { useSession, useUser } from "./session";
import { can, ROLE_LABELS } from "./types";

// Pages anyone can open without a session (links from e-mails).
const PUBLIC: Record<string, () => ReactNode> = {
  "/davet": () => <AcceptInvite />,
  "/sifremi-unuttum": () => <ForgotPassword />,
  "/sifre-sifirla": () => <ResetPassword />,
};

export function App() {
  const { state, loading } = useSession();
  const { path } = useRouter();

  if (PUBLIC[path] && (!state || path === "/davet")) return <>{PUBLIC[path]()}</>;
  if (loading) return <p className="loading">Yükleniyor…</p>;
  if (!state) return <Login />;
  if (state.status === "mfa_setup_required") return <SetupTwoFactor />;
  return <Shell />;
}

function Shell() {
  const user = useUser();
  const { signOut } = useSession();
  const { path } = useRouter();
  const [menu, setMenu] = useState(false);

  const nav: [string, string, boolean][] = [
    ["/", "Pano", true],
    ["/yazilar", "Yazılar", true],
    ["/medya", "Medya", true],
    ["/yorumlar", "Yorumlar", can.moderate(user.role)],
    ["/one-cikanlar", "Öne çıkanlar", can.writeAny(user.role)],
    ["/kategoriler", "Kategori ve etiket", can.manageTaxonomy(user.role)],
    ["/sayfalar", "Sabit sayfalar", can.manageTaxonomy(user.role)],
    ["/ekip", "Ekip", can.manageTeam(user.role)],
    ["/denetim", "Denetim kaydı", can.readAudit(user.role)],
    ["/ayarlar", "Site ayarları", can.manageSettings(user.role)],
  ];

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        İçeriğe geç
      </a>
      <header className="topbar">
        <button type="button" className="menu-btn" aria-expanded={menu} aria-controls="nav" onClick={() => setMenu(!menu)}>
          ☰ Menü
        </button>
        <Link to="/" className="brand">
          <span className="brand-heart" aria-hidden="true">♥</span> Psiko<span>pedi</span> <small>panel</small>
        </Link>
        <div className="topbar-user">
          <a href="/" target="_blank" rel="noopener">
            Siteyi aç ↗
          </a>
          <Link to="/hesabim">
            {user.display_name} <small>({ROLE_LABELS[user.role]})</small>
          </Link>
          <button type="button" className="link-btn" onClick={() => void signOut()}>
            Çıkış
          </button>
        </div>
      </header>
      <nav id="nav" className={`sidenav ${menu ? "open" : ""}`} aria-label="Panel menüsü" onClick={() => setMenu(false)}>
        <Link to="/yazilar/yeni" className="btn btn-primary">
          + Yeni yazı
        </Link>
        {nav.filter(([, , show]) => show).map(([to, label]) => (
          <Link key={to} to={to}>
            {label}
          </Link>
        ))}
      </nav>
      <main id="main" className="content">
        <Routes path={path} />
      </main>
    </div>
  );
}

function Routes({ path }: { path: string }) {
  const user = useUser();
  const forbidden = <p className="error-note">Bu sayfa için yetkin yok.</p>;
  let params: Record<string, string> | null;
  if (path === "/") return <Dashboard />;
  if (path === "/yazilar") return <PostList />;
  if (path === "/yazilar/yeni") return <PostEditor key="new" id={null} />;
  if ((params = match("/yazilar/:id", path))) {
    const id = Number(params.id);
    return <PostEditor key={id === created.id ? "new" : params.id} id={id} />;
  }
  if (path === "/medya") return <MediaLibrary />;
  if (path === "/yorumlar") return can.moderate(user.role) ? <Comments /> : forbidden;
  if (path === "/hesabim") return <Account />;
  if (path === "/one-cikanlar") return can.writeAny(user.role) ? <Featured /> : forbidden;
  if (path === "/kategoriler") return can.manageTaxonomy(user.role) ? <Taxonomy /> : forbidden;
  if (path === "/sayfalar") return can.manageTaxonomy(user.role) ? <Pages /> : forbidden;
  if ((params = match("/sayfalar/:slug", path))) return can.manageTaxonomy(user.role) ? <PageEditor key={params.slug} slug={params.slug} /> : forbidden;
  if (path === "/ekip") return can.manageTeam(user.role) ? <Team /> : forbidden;
  if (path === "/denetim") return can.readAudit(user.role) ? <Audit /> : forbidden;
  if (path === "/ayarlar") return can.manageSettings(user.role) ? <SiteSettings /> : forbidden;
  return <p className="empty">Böyle bir sayfa yok.</p>;
}
