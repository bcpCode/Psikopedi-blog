"""Data steps of migration 0003 (content model), kept apart from its DDL."""

import datetime as dt
import json

import sqlalchemy as sa
from alembic import op

from backend.categories import FALLBACK_CATEGORY, insert_default_categories
from backend.content import render_html

# Turkey has used UTC+3 all year since 2016; old article dates become 09:00 local.
ISTANBUL = dt.timezone(dt.timedelta(hours=3))


def create_search_functions() -> None:
    # unaccent() is only STABLE (its dictionary could change), so it cannot be
    # used in a generated column or an expression index; this wrapper pins the
    # dictionary and is declared IMMUTABLE, the usual workaround.
    op.execute(
        """
        CREATE FUNCTION immutable_unaccent(text) RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, $1) $$
        """
    )
    # Every word of the query as a prefix of a Turkish stem, so "ilişkiler"
    # finds "İlişkisi" and "kaygılar" finds "Kaygı".
    op.execute(
        r"""
        CREATE FUNCTION search_query(q text) RETURNS tsquery
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        AS $$
            SELECT to_tsquery('turkish'::regconfig, regexp_replace(
                plainto_tsquery('turkish'::regconfig, immutable_unaccent(q))::text,
                '''([^'']+)''', '''\1'':*', 'g'))
        $$
        """
    )


def drop_search_functions() -> None:
    op.execute("DROP FUNCTION IF EXISTS search_query(text)")
    op.execute("DROP FUNCTION IF EXISTS immutable_unaccent(text)")


def insert_categories() -> None:
    insert_default_categories(op.get_bind())


def copy_articles_to_posts() -> None:
    conn = op.get_bind()
    categories: dict[str, int] = {slug: id_ for slug, id_ in conn.execute(sa.text("SELECT slug, id FROM categories"))}
    rows = conn.execute(
        sa.text(
            "SELECT id, slug, title, author_id, date, summary, content, image_url, category, created_at, updated_at "
            "FROM articles ORDER BY id"
        )
    ).mappings()
    for row in rows:
        rendered = render_html(row["content"])
        published = dt.datetime.combine(row["date"], dt.time(9), tzinfo=ISTANBUL)
        values = {
            "id": row["id"],
            "slug": row["slug"],
            "title": row["title"],
            "excerpt": row["summary"],
            "html": rendered.html,
            "text": rendered.text,
            "minutes": rendered.reading_minutes,
            "author_id": row["author_id"],
            "category_id": categories.get(row["category"], categories[FALLBACK_CATEGORY]),
            # http:// images would be mixed content on an https site.
            "cover": row["image_url"] if row["image_url"].startswith(("https://", "/")) else "",
            "published": published,
            "created": row["created_at"],
            "updated": row["updated_at"],
        }
        conn.execute(
            sa.text(
                "INSERT INTO posts (id, slug, title, excerpt, content_html, content_text, toc, reading_minutes, "
                "status, author_id, category_id, cover_image_url, published_at, content_updated_at, created_at, "
                "updated_at) VALUES (:id, :slug, :title, :excerpt, :html, :text, CAST(:toc AS jsonb), :minutes, "
                "'published', :author_id, :category_id, :cover, :published, :updated, :created, :updated)"
            ),
            {**values, "toc": json.dumps(rendered.toc, ensure_ascii=False)},
        )
        conn.execute(
            sa.text(
                "INSERT INTO post_revisions (post_id, title, excerpt, content_html, created_at, updated_at) "
                "VALUES (:id, :title, :excerpt, :html, :updated, :updated)"
            ),
            values,
        )
    # Explicit ids bypass the identity sequence.
    conn.execute(
        sa.text(
            "SELECT setval(pg_get_serial_sequence('posts', 'id'), GREATEST((SELECT COALESCE(MAX(id), 0) FROM posts), 1), "
            "(SELECT COUNT(*) > 0 FROM posts))"
        )
    )


def copy_posts_to_articles() -> None:
    op.execute(
        """
        INSERT INTO articles (id, slug, title, author, author_id, date, summary, content, image_url, category,
                              created_at, updated_at)
        OVERRIDING SYSTEM VALUE
        SELECT p.id, p.slug, p.title, COALESCE(u.display_name, 'Psikopedi'), p.author_id,
               COALESCE(p.published_at, p.created_at)::date, p.excerpt, p.content_html, p.cover_image_url,
               c.slug, p.created_at, p.updated_at
        FROM posts p JOIN categories c ON c.id = p.category_id LEFT JOIN users u ON u.id = p.author_id
        WHERE p.deleted_at IS NULL
        """
    )
    op.execute(
        "SELECT setval(pg_get_serial_sequence('articles', 'id'), "
        "GREATEST((SELECT COALESCE(MAX(id), 0) FROM articles), 1), (SELECT COUNT(*) > 0 FROM articles))"
    )
