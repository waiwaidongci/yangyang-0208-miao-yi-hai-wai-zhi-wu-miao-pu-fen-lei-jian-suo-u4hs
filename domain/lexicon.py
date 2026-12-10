"""Compile a signed lexicon from approved evidence, with independently live revocations."""
from domain import proofs
from domain.fields import found,integer,one_of,require,stamp,text


def active(conn):
    row=conn.execute("SELECT version FROM language_editions WHERE stage='active'").fetchone()
    return row["version"] if row else None


def version_row(conn,version):
    return found(
        conn.execute("SELECT * FROM language_editions WHERE version=?",(version,)).fetchone(),
        "Lexicon edition not found",
    )


def build(conn,body,role):
    clock=stamp(body)
    previous=active(conn)
    cursor=conn.execute("INSERT INTO language_editions(parent,stage,built) VALUES (?,'draft',?)",(previous,clock))
    version=cursor.lastrowid
    conn.execute(
        """INSERT INTO language_entries
        SELECT ?,p.proof,p.taxon,p.revision,t.revision,p.locale,p.normalized
        FROM translation_proofs p JOIN nursery_taxa t ON p.taxon=t.code
        WHERE p.stance='approved' AND t.state='active'""",
        (version,),
    )
    return overview(conn,{"version":version},role)


def stale_count(conn,version):
    return conn.execute(
        """SELECT count(*) FROM language_entries e
        JOIN translation_proofs p ON p.proof=e.proof
        JOIN nursery_taxa t ON t.code=e.taxon
        WHERE e.version=? AND (e.proof_revision<>p.revision OR p.stance<>'approved'
        OR e.taxon_revision<>t.revision OR t.state<>'active')""",
        (version,),
    ).fetchone()[0]


def promote(conn,body,role):
    version=integer(body,"version",minimum=1)
    clock=stamp(body)
    row=version_row(conn,version)
    previous=active(conn)
    require(row["stage"]=="draft","Only a draft lexicon can be signed",code="immutable_release")
    require(row["parent"]==previous,"Build is based on a superseded lexicon",code="parent_changed")
    require(clock>=row["built"],"Publication cannot precede compile time",code="release_clock")
    require(stale_count(conn,version)==0,"Evidence changed after the build",code="stale_build")
    totals=overview(conn,body,role)["coverage"]
    require(bool(totals),"There is no eligible proof in the build",code="empty_lexicon")
    if previous:
        conn.execute("UPDATE language_editions SET stage='superseded' WHERE version=?",(previous,))
    conn.execute("UPDATE language_editions SET stage='active',released=? WHERE version=?",(clock,version))
    return overview(conn,body,role)


def overview(conn,body,role):
    version=integer(body,"version",minimum=1,default=active(conn))
    row=dict(version_row(conn,version))
    counts=conn.execute(
        """SELECT locale,count(*) AS spellings,count(DISTINCT taxon) AS taxa
        FROM language_entries WHERE version=? GROUP BY locale ORDER BY locale""",
        (version,),
    )
    return {**row,"coverage":[dict(item) for item in counts],"stale":stale_count(conn,version)}


def diff(conn,body,role):
    before=integer(body,"from_version",minimum=1)
    after=integer(body,"to_version",minimum=1)
    locale=one_of(body,"locale",proofs.LOCALES)
    snapshots=[]
    for version in (before,after):
        version_row(conn,version)
        rows=conn.execute(
            """SELECT proof,normalized,taxon,proof_revision,taxon_revision FROM language_entries
            WHERE version=? AND locale=? ORDER BY proof""",
            (version,locale),
        )
        snapshots.append({row["proof"]:dict(row) for row in rows})
    old,new=snapshots
    return {
        "locale":locale,
        "added":[new[key] for key in sorted(new.keys()-old.keys())],
        "removed":[old[key] for key in sorted(old.keys()-new.keys())],
        "changed":[{"before":old[key],"after":new[key]} for key in sorted(old.keys()&new.keys()) if old[key]!=new[key]],
    }


def resolve_rows(conn,version,locale):
    return conn.execute(
        """SELECT p.*,t.scientific,t.family,t.revision AS taxon_rev
        FROM language_entries e JOIN translation_proofs p ON p.proof=e.proof
        JOIN nursery_taxa t ON e.taxon=t.code
        WHERE e.version=? AND e.locale=? AND p.stance='approved' AND p.revision=e.proof_revision
        AND t.state='active' AND t.revision=e.taxon_revision
        ORDER BY p.normalized,p.proof""",
        (version,locale),
    )



def explain_gaps(conn,body,role):
    version=integer(body,"version",minimum=1,default=active(conn))
    version_row(conn,version)
    locale=one_of(body,"locale",proofs.LOCALES)
    rows=conn.execute(
        """SELECT e.proof,e.taxon,e.proof_revision,e.taxon_revision,p.revision AS current_proof,
        p.stance,t.revision AS current_taxon,t.state AS stock_state
        FROM language_entries e JOIN translation_proofs p ON p.proof=e.proof
        JOIN nursery_taxa t ON t.code=e.taxon WHERE e.version=? AND e.locale=?
        ORDER BY e.normalized,e.proof""",
        (version,locale),
    )
    notes=[]
    for item in rows:
        reason=None
        if item["stock_state"]!="active":
            reason="stock_state"
        elif item["proof_revision"]!=item["current_proof"] or item["stance"]!="approved":
            reason="proof_changed"
        elif item["taxon_revision"]!=item["current_taxon"]:
            reason="taxon_revision"
        if reason:
            notes.append({"proof":item["proof"],"taxon":item["taxon"],"reason":reason})
    return {"version":version,"locale":locale,"issues":notes}
