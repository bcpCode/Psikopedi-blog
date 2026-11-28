"""SQL that narrows what non-owner roles may do with a table.

The database's default privileges (deploy/postgres/init-db.sh) give the
application role SELECT, INSERT, UPDATE and DELETE on every new table. A few
tables need less: these statements revoke the rest from every role other than
the schema owner, without naming roles.
"""

_REVOKE_TEMPLATE = """
DO $$
DECLARE grantee text;
BEGIN
    FOR grantee IN
        SELECT DISTINCT g.grantee FROM information_schema.role_table_grants g
        WHERE g.table_schema = current_schema() AND g.table_name = '{table}'
          AND g.grantee <> current_user
    LOOP
        EXECUTE format('REVOKE {privileges} ON {table} FROM %I', grantee);
    END LOOP;
END $$;
"""


def revoke_from_non_owners(table: str, privileges: str) -> str:
    """Statement revoking `privileges` (e.g. "UPDATE, DELETE") on `table` from non-owners.

    The result contains a literal `%I`. Pass it through `op.execute()` or
    SQLAlchemy `text()`; for `exec_driver_sql()` double the percent sign first.
    """
    return _REVOKE_TEMPLATE.format(table=table, privileges=privileges)
