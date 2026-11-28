"""Roles and what each one may do. The only place permissions are defined.

The site has no reader accounts: every user is a member of the team.
"""

from enum import StrEnum


class Role(StrEnum):
    AUTHOR = "author"
    EDITOR = "editor"
    ADMIN = "admin"


class UserStatus(StrEnum):
    INVITED = "invited"  # has not set a password yet
    ACTIVE = "active"
    SUSPENDED = "suspended"


class Perm(StrEnum):
    WRITE_OWN_ARTICLES = "articles:write-own"
    WRITE_ANY_ARTICLE = "articles:write-any"  # edit, publish and feature anyone's article
    MODERATE_COMMENTS = "comments:moderate"
    MANAGE_TAXONOMY = "taxonomy:manage"  # categories, tags, static pages
    MANAGE_TEAM = "team:manage"
    MANAGE_SETTINGS = "settings:manage"
    READ_AUDIT_LOG = "audit:read"
    PURGE_POSTS = "articles:purge"  # delete from the trash for good


_AUTHOR = frozenset({Perm.WRITE_OWN_ARTICLES})
_EDITOR = _AUTHOR | {Perm.WRITE_ANY_ARTICLE, Perm.MODERATE_COMMENTS, Perm.MANAGE_TAXONOMY}
_ADMIN = _EDITOR | {Perm.MANAGE_TEAM, Perm.MANAGE_SETTINGS, Perm.READ_AUDIT_LOG, Perm.PURGE_POSTS}

ROLE_PERMISSIONS: dict[Role, frozenset[Perm]] = {
    Role.AUTHOR: _AUTHOR,
    Role.EDITOR: frozenset(_EDITOR),
    Role.ADMIN: frozenset(_ADMIN),
}


def has_permission(role: str, perm: Perm) -> bool:
    return perm in ROLE_PERMISSIONS.get(Role(role), frozenset())
