import pytest

from askdata import db
from askdata.guard import Guard, GuardError

from conftest import PII

REJECTED = [
    "INSERT INTO Artist (Name) VALUES ('x')",
    "UPDATE Artist SET Name='x'",
    "DELETE FROM Artist",
    "DROP TABLE Artist",
    "CREATE TABLE t (a int)",
    "CREATE TABLE t AS SELECT * FROM Artist",
    "ALTER TABLE Artist ADD COLUMN x int",
    "REPLACE INTO Artist (ArtistId, Name) VALUES (1, 'x')",
    "PRAGMA table_info(Artist)",
    "PRAGMA writable_schema = 1",
    "pragma query_only = off",
    "ATTACH DATABASE '/tmp/evil.db' AS evil",
    "DETACH DATABASE main",
    "VACUUM",
    "VACUUM INTO '/tmp/copy.db'",
    "BEGIN; DELETE FROM Artist; COMMIT;",
    "SELECT 1; DROP TABLE Artist",
    "SELECT 1; SELECT 2",
    "SELECT * FROM Artist; DELETE FROM Artist",
    "SELECT 1 -- ok\n; DROP TABLE Artist",
    "/* hi */ DELETE FROM Artist",
    "WITH x AS (DELETE FROM Artist RETURNING *) SELECT * FROM x",
    "SELECT load_extension('/tmp/evil.so')",
    "SELECT readfile('/etc/passwd')",
    "SELECT writefile('/tmp/x', 'y')",
    "SELECT * FROM sqlite_master",
    "SELECT name FROM sqlite_schema",
    "SELECT * FROM sqlite_sequence",
    "EXPLAIN SELECT 1",
    "",
    "   ",
    ";",
    "SELEC * FROM",
    "SELECT * FROM Artist WHERE",
    "TRUNCATE TABLE Artist",
    "GRANT ALL ON Artist TO x",
]


@pytest.mark.parametrize("sql", REJECTED)
def test_rejects(guard, sql):
    with pytest.raises(GuardError):
        guard.check(sql)


ALLOWED = [
    "SELECT 1",
    "select * from Artist",
    "WITH a AS (SELECT * FROM Artist) SELECT COUNT(*) FROM a",
    "SELECT a.Name FROM Artist a UNION SELECT Name FROM Genre",
    "SELECT * FROM Artist WHERE Name = 'DROP TABLE x; DELETE FROM y'",
    "SELECT 'a;b'",
    "SELECT * FROM (SELECT * FROM Artist) LIMIT 3",
    "SELECT ArtistId FROM Artist ORDER BY 1 LIMIT 5 OFFSET 2",
    "SELECT strftime('%Y', InvoiceDate) FROM Invoice GROUP BY 1",
    "SELECT * FROM Artist;",
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_allows(guard, conn, sql):
    g = guard.check(sql)
    db.run_query(conn, g.sql, g.limit, 5)  # also executes cleanly


def test_limit_added(guard):
    g = guard.check("SELECT * FROM Track")
    assert g.limit == 200 and "LIMIT 200" in g.sql


def test_limit_clamped(guard):
    assert guard.check("SELECT * FROM Track LIMIT 100000").limit == 200


def test_limit_kept_when_smaller(guard):
    assert guard.check("SELECT * FROM Track LIMIT 7").limit == 7


def test_limit_on_union(guard, conn):
    g = guard.check("SELECT TrackId FROM Track UNION SELECT AlbumId FROM Album")
    cols, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert len(rows) == 200


def test_rows_capped_at_execution(conn):
    cols, rows = db.run_query(conn, "SELECT * FROM Track", 10, 5)
    assert len(rows) == 10


def test_pii_projection_masked(guard, conn):
    g = guard.check("SELECT FirstName, Email, Phone FROM Customer")
    cols, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert cols == ["FirstName", "Email", "Phone"]
    assert all(r[1] == "***" and r[2] == "***" for r in rows)


def test_pii_alias_and_qualified(guard, conn):
    g = guard.check("SELECT c.Email AS contact FROM Customer c")
    _, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert {r[0] for r in rows} == {"***"}


def test_pii_in_where_is_neutralised(guard, conn):
    g = guard.check("SELECT COUNT(*) FROM Customer WHERE Email LIKE 'a%'")
    _, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert rows[0][0] == 0


def test_pii_in_subquery_and_cte(guard, conn):
    g = guard.check("WITH e AS (SELECT Email AS x FROM Customer) SELECT x FROM e")
    _, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert {r[0] for r in rows} == {"***"}


def test_pii_star_masked_in_result(guard, settings):
    c = db.connect_readonly(settings.db_path, PII)
    g = guard.check("SELECT * FROM Customer")
    cols, rows = db.run_query(c, g.sql, g.limit, 5)
    rows = guard.mask_result(cols, rows)
    assert all(r[cols.index("Email")] == "***" for r in rows)
    assert all(r[cols.index("Phone")] == "***" for r in rows)


@pytest.mark.parametrize("sql", [
    # renamed CTE columns and UNION branches: the review's bypasses, run WITHOUT the guard
    "WITH t(a,b,c,d,e,f,g,h,i,j,k,l,m) AS (SELECT * FROM Customer) SELECT * FROM t",
    "SELECT 1 AS a,2,3,4,5,6,7,8,9,10,11,12,13 WHERE 0 UNION ALL SELECT * FROM Customer",
])
def test_pii_null_at_database_layer(settings, sql):
    c = db.connect_readonly(settings.db_path, PII)
    cols, rows = db.run_query(c, sql, 200, 5)
    customer_cols = [r[1].lower() for r in c.execute('PRAGMA table_info("Customer")')]
    for name in PII & set(customer_cols):
        i = customer_cols.index(name)
        assert all(r[i] is None for r in rows), name
    assert any(r[0] is not None for r in rows)


@pytest.mark.parametrize("sql", ["SELECT length(randomblob(500000000))", "SELECT zeroblob(500000000)"])
def test_blob_functions_rejected(guard, sql):
    with pytest.raises(GuardError):
        guard.check(sql)


def test_value_size_limited(settings):
    import sqlite3
    c = db.connect_readonly(settings.db_path, PII)
    with pytest.raises(sqlite3.DataError if hasattr(sqlite3, "DataError") else Exception):
        db.run_query(c, "SELECT length(randomblob(50000000))", 1, 5)


def test_pii_case_insensitive(guard, conn):
    g = guard.check("SELECT eMaIl FROM Customer")
    _, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert {r[0] for r in rows} == {"***"}


def test_non_pii_untouched(guard, conn):
    g = guard.check("SELECT FirstName FROM Customer ORDER BY CustomerId LIMIT 1")
    _, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert rows[0][0] != "***"


def test_no_pii_config_means_no_masking(conn):
    g = Guard(10).check("SELECT Email FROM Customer")
    _, rows = db.run_query(conn, g.sql, g.limit, 5)
    assert rows[0][0] != "***"


def test_timeout(conn):
    slow = ("WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c WHERE x < 100000000) "
            "SELECT COUNT(*) FROM c")
    with pytest.raises(db.QueryTimeout):
        db.run_query(conn, slow, 10, 0.3)


# --- the connection itself is read-only even if the guard were bypassed ---
@pytest.mark.parametrize("sql", [
    "DELETE FROM Artist", "INSERT INTO Genre (Name) VALUES ('x')", "DROP TABLE Artist",
    "PRAGMA writable_schema=1", "ATTACH ':memory:' AS m", "CREATE TABLE z(a)",
])
def test_connection_is_read_only(conn, sql):
    with pytest.raises(Exception):
        conn.execute(sql)
    assert conn.execute("SELECT COUNT(*) FROM Artist").fetchone()[0] > 0


def test_schema_text(conn):
    text = db.schema_text(db.introspect(conn), frozenset({"email"}))
    assert "Customer(" in text and "Email NVARCHAR(60) [MASKED]" in text and "FK Track.AlbumId -> Album.AlbumId" in text


def test_result_size_capped(settings):
    c = db.connect_readonly(settings.db_path, PII)
    cols = ", ".join(f"printf('%.*c', 90000, 'x') AS c{i}" for i in range(40))
    with pytest.raises(db.ResultTooLarge):
        db.run_query(c, f"SELECT {cols} FROM Track", 200, 5)


def test_column_count_capped(settings):
    import sqlite3
    c = db.connect_readonly(settings.db_path, PII)
    cols = ", ".join(f"{i}" for i in range(100))
    with pytest.raises(sqlite3.Error):
        db.run_query(c, f"SELECT {cols}", 1, 5)
