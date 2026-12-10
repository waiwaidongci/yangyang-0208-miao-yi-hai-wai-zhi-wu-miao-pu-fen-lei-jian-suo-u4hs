"""A buyer's identification sheet is usable only while its nursery evidence is current."""
from domain import lexicon,proofs,taxa
from domain.fields import found,integer,one_of,require,stamp,text


def load(conn,code):
    return found(
        conn.execute("SELECT * FROM identification_sheets WHERE sheet=?",(code,)).fetchone(),
        "Identification sheet not found",
    )


def begin(conn,body,role):
    key=text(body,"sheet")
    target=one_of(body,"target",proofs.LOCALES)
    edition=lexicon.active(conn)
    require(edition is not None,"There is no approved translation release",code="no_lexicon")
    clock=stamp(body)
    conn.execute("INSERT INTO identification_sheets VALUES (?,?,?,?,'draft',NULL)",(key,target,edition,clock))
    return view(conn,body,role)


def attach(conn,body,role):
    sheet=load(conn,text(body,"sheet"))
    require(sheet["stage"]=="draft","Sheet is already sealed",code="sealed_sheet")
    require(sheet["edition"]==lexicon.active(conn),"Open a new sheet for the current vocabulary",code="edition_changed")
    code=text(body,"taxon")
    taxon=taxa.load(conn,code)
    require(taxon["state"]=="active","Taxon is not orderable",code="taxon_hold")
    key=text(body,"proof")
    target=next((row for row in lexicon.resolve_rows(conn,sheet["edition"],sheet["target"])
                 if row["proof"]==key and row["taxon"]==code),None)
    require(target is not None,"Proof does not support this taxon and target language",code="unverified_translation")
    units=integer(body,"units",minimum=1,maximum=10_000)
    conn.execute(
        """INSERT INTO sheet_specimens VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(sheet,taxon) DO UPDATE SET units=excluded.units,
        target_proof=excluded.target_proof,proof_revision=excluded.proof_revision,
        taxon_revision=excluded.taxon_revision,accepted_name=excluded.accepted_name,display=excluded.display""",
        (sheet["sheet"],code,key,target["revision"],taxon["revision"],taxon["scientific"],target["display"],units),
    )
    return view(conn,body,role)


def health(conn,sheet,row):
    current=taxa.load(conn,row["taxon"])
    if current["state"]!="active":
        return "taxon_hold"
    if sheet["edition"]!=lexicon.active(conn):
        return "edition_changed"
    proof=proofs.load(conn,row["target_proof"])
    if proof["stance"]!="approved" or proof["revision"]!=row["proof_revision"]:
        return "translation_changed"
    if current["revision"]!=row["taxon_revision"]:
        return "taxon_changed"
    return "current"


def view(conn,body,role):
    sheet=load(conn,text(body,"sheet"))
    rows=conn.execute("SELECT * FROM sheet_specimens WHERE sheet=? ORDER BY taxon",(sheet["sheet"],))
    lines=[]
    for row in rows:
        status=health(conn,sheet,row)
        lines.append({
            "taxon":row["taxon"],
            "name":row["accepted_name"] if status=="current" else None,
            "translation":row["display"] if status=="current" else None,
            "units":row["units"],
            "status":status,
        })
    return {**dict(sheet),"lines":lines,"all_current":bool(lines) and all(item["status"]=="current" for item in lines)}


def seal(conn,body,role):
    report=view(conn,body,role)
    clock=stamp(body)
    require(report["stage"]=="draft","Sheet is not a draft",code="sealed_sheet")
    require(report["all_current"],"Representations need a current documented check",code="incomplete_sheet")
    require(clock>=report["opened"],"Signature precedes creation",code="signature_clock")
    conn.execute("UPDATE identification_sheets SET stage='signed',sealed=? WHERE sheet=?",(clock,report["sheet"]))
    return view(conn,body,role)


def drop(conn,body,role):
    sheet=load(conn,text(body,"sheet"))
    require(sheet["stage"]=="draft","Signed lists cannot be edited",code="sealed_sheet")
    conn.execute("DELETE FROM sheet_specimens WHERE sheet=? AND taxon=?",(sheet["sheet"],text(body,"taxon")))
    return view(conn,body,role)


def abandon_expired(conn):
    now=stamp({})
    conn.execute("UPDATE identification_sheets SET stage='cancelled' WHERE stage='draft' AND opened<?",(now-7*86400,))



def rebase(conn,body,role):
    sheet=load(conn,text(body,"sheet"))
    require(sheet["stage"]=="draft","Only an unsigned worksheet can be refreshed",code="sealed_sheet")
    edition=lexicon.active(conn)
    require(edition is not None,"There is no signed release",code="no_lexicon")
    available={
        (item["taxon"],item["proof"]):item for item in lexicon.resolve_rows(conn,edition,sheet["target"])
    }
    items=conn.execute(
        "SELECT * FROM sheet_specimens WHERE sheet=? ORDER BY taxon",
        (sheet["sheet"],),
    ).fetchall()
    replacements=[]
    for line in items:
        candidate=available.get((line["taxon"],line["target_proof"]))
        require(candidate is not None,"At least one line requires a replacement proof",code="unverified_translation")
        replacements.append((
            candidate["revision"],candidate["taxon_rev"],candidate["scientific"],candidate["display"],
            sheet["sheet"],line["taxon"],
        ))
    conn.executemany(
        """UPDATE sheet_specimens SET proof_revision=?,taxon_revision=?,accepted_name=?,display=?
        WHERE sheet=? AND taxon=?""",
        replacements,
    )
    conn.execute("UPDATE identification_sheets SET edition=? WHERE sheet=?",(edition,sheet["sheet"]))
    return view(conn,body,role)
